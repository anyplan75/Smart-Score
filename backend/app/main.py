# Copyright (c) 2026 anyplan75. All rights reserved.
"""ScoreForge AI 서버: 음원 업로드, 곡 조회, 스템과 악보 내려받기, 실시간 진행률."""

from __future__ import annotations

import asyncio
import logging
import shutil
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

from .audio_check import InvalidAudio, format_from_name, inspect_audio
from .config import Settings
from .jobs import (
    CommandBuilder,
    JobQueue,
    TranscriptionCommand,
    transcription_command,
    worker_command,
)
from .progress import ProgressHub
from .schema import (
    UNFINISHED_TRANSCRIPTION,
    AudioSource,
    Project,
    ProjectSummary,
    StemId,
)
from .storage import ProjectNotFound, ProjectStore

logger = logging.getLogger("scoreforge.server")

# 스템 6개(44.1kHz, 스테레오, 16비트)의 1초 크기
_STEM_BYTES_PER_SEC = 44_100 * 2 * 2 * 6
_FREE_SPACE_MARGIN = 500 * 1024 * 1024

_FILE_TYPES = {
    ".mid": "audio/midi",
    ".gp5": "application/x-guitar-pro",
    ".musicxml": "application/vnd.recordare.musicxml+xml",
    ".pdf": "application/pdf",
}

_HTTP_MESSAGES = {404: "찾을 수 없습니다.", 405: "지원하지 않는 요청입니다."}


def create_app(
    settings: Settings | None = None,
    command: CommandBuilder = worker_command,
    transcribe: TranscriptionCommand = transcription_command,
) -> FastAPI:
    settings = settings or Settings()
    store = ProjectStore(settings.projects_dir)
    hub = ProgressHub()
    jobs = JobQueue(store, hub, settings, command, transcribe)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        store.remove_incomplete()
        await jobs.start()
        yield
        await jobs.stop()

    app = FastAPI(title="ScoreForge AI", lifespan=lifespan)

    @app.middleware("http")
    async def block_other_sites(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        # 사용자가 열어 둔 다른 웹사이트가 이 컴퓨터의 서버로 요청을 보내지 못하게 합니다.
        origin = request.headers.get("origin")
        if origin is not None and origin not in settings.allowed_origins:
            return JSONResponse(
                {"detail": "허용되지 않은 주소에서 온 요청입니다."}, status_code=403
            )
        return await call_next(request)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.allowed_origins),
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )
    app.add_middleware(
        TrustedHostMiddleware, allowed_hosts=["127.0.0.1", "localhost", settings.host]
    )

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, error: StarletteHTTPException) -> JSONResponse:
        detail = error.detail
        if not isinstance(error, HTTPException):
            detail = _HTTP_MESSAGES.get(error.status_code, "요청을 처리하지 못했습니다.")
        return JSONResponse({"detail": detail}, status_code=error.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "요청 값이 올바르지 않습니다."}, status_code=422)

    @app.exception_handler(ProjectNotFound)
    async def project_not_found(_: Request, __: ProjectNotFound) -> JSONResponse:
        return JSONResponse({"detail": "곡을 찾을 수 없습니다."}, status_code=404)

    @app.get("/api/projects")
    def list_projects() -> list[ProjectSummary]:
        return [ProjectSummary.from_project(project) for project in store.list()]

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str) -> Project:
        return store.load(project_id)

    @app.get("/api/projects/{project_id}/stems/{stem_id}")
    def get_stem(project_id: str, stem_id: StemId) -> FileResponse:
        project = store.load(project_id)
        stem = next((stem for stem in project.stems if stem.id == stem_id), None)
        if stem is None:
            raise HTTPException(404, "스템을 찾을 수 없습니다.")
        path = store.folder(project_id) / stem.path
        if not path.is_file():
            raise HTTPException(404, "스템 파일이 없습니다.")
        return FileResponse(path, media_type="audio/wav")

    @app.get("/api/projects/{project_id}/files/{file_id}")
    def get_file(project_id: str, file_id: str) -> FileResponse:
        project = store.load(project_id)
        file = next((item for item in [*project.midi, *project.scores] if item.id == file_id), None)
        if file is None:
            raise HTTPException(404, "파일을 찾을 수 없습니다.")
        if file.path is None:
            raise HTTPException(404, file.reason or "만들지 못한 파일입니다.")
        path = store.folder(project_id) / file.path
        if not path.is_file():
            raise HTTPException(404, "파일이 없습니다. 미디와 악보를 다시 만들어 주세요.")
        return FileResponse(
            path,
            media_type=_FILE_TYPES[path.suffix],
            filename=f"{project.title} - {file.name}{path.suffix}",
        )

    @app.post("/api/projects/{project_id}/transcription", status_code=202)
    async def start_transcription(project_id: str) -> Project:
        project = store.load(project_id)
        if project.processing.status != "completed":
            raise HTTPException(409, "음원 분리와 분석이 끝난 뒤에 만들 수 있습니다.")
        if project.transcription.status in UNFINISHED_TRANSCRIPTION:
            raise HTTPException(409, "이미 만들고 있습니다.")
        jobs.enqueue_transcription(project)
        return project

    @app.post("/api/projects", status_code=201)
    async def upload_project(request: Request, filename: str) -> Project:
        """음원 파일 내용을 요청 본문으로 그대로 받습니다.

        받는 도중에 크기를 검사할 수 있어, 제한을 넘는 파일이 디스크를 채우지 못합니다.
        """
        original_name = PurePosixPath(filename.replace("\\", "/")).name[:200]
        try:
            audio_format = format_from_name(original_name)
        except InvalidAudio as error:
            raise HTTPException(415, str(error)) from None

        project_id = store.new_id()
        folder = store.folder(project_id)
        relative_path = f"source/original.{audio_format}"
        source = folder / relative_path
        source.parent.mkdir(parents=True)
        try:
            size = await _receive(request, source, settings)
            info = await run_in_threadpool(
                inspect_audio, source, audio_format, settings.max_duration_sec
            )
            needed = int(info.duration_sec * _STEM_BYTES_PER_SEC) + _FREE_SPACE_MARGIN
            if shutil.disk_usage(folder).free < needed:
                raise HTTPException(
                    507, "저장 공간이 부족합니다. 디스크를 정리한 뒤 다시 올려 주세요."
                )
            project = Project(
                id=project_id,
                title=PurePosixPath(original_name).stem,
                audio=AudioSource(
                    path=relative_path,
                    original_name=original_name,
                    format=info.format,
                    duration_sec=info.duration_sec,
                    sample_rate=info.sample_rate,
                    channels=info.channels,
                    size_bytes=size,
                ),
            )
            store.save(project)
        except InvalidAudio as error:
            store.remove(project_id)
            raise HTTPException(415, str(error)) from None
        except ClientDisconnect:
            store.remove(project_id)
            logger.info("업로드가 중간에 끊겼습니다: %s", original_name)
            raise HTTPException(400, "업로드가 중간에 끊겼습니다.") from None
        except BaseException:
            store.remove(project_id)
            raise
        jobs.enqueue(project)
        return project

    @app.websocket("/ws/progress")
    async def progress_socket(socket: WebSocket) -> None:
        if socket.headers.get("origin") not in settings.allowed_origins:
            await socket.close(code=1008)
            return
        await socket.accept()
        with hub.listen() as updates:
            # 접속이 끊긴 사이에 바뀐 상태를 놓치지 않게 현재 상태부터 보냅니다.
            for project in store.list():
                await socket.send_text(ProjectSummary.from_project(project).model_dump_json())
            sender = asyncio.create_task(_send_updates(socket, updates))
            try:
                while True:
                    await socket.receive_text()
            except WebSocketDisconnect:
                pass
            finally:
                sender.cancel()

    return app


async def _receive(request: Request, destination: Path, settings: Settings) -> int:
    too_large = HTTPException(
        413, f"파일이 너무 큽니다. {settings.max_upload_mb}MB까지 올릴 수 있습니다."
    )
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > settings.max_upload_bytes:
        raise too_large
    size = 0
    with destination.open("wb") as file:
        async for chunk in request.stream():
            size += len(chunk)
            if size > settings.max_upload_bytes:
                raise too_large
            file.write(chunk)
    return size


async def _send_updates(socket: WebSocket, updates: asyncio.Queue[ProjectSummary]) -> None:
    try:
        while True:
            summary = await updates.get()
            await socket.send_text(summary.model_dump_json())
    except (WebSocketDisconnect, RuntimeError):
        # 보내는 도중 접속이 끊긴 경우이며, 받는 쪽에서 정리합니다.
        pass
