# Copyright (c) 2026 anyplan75. All rights reserved.
"""ScoreForge AI 서버: 음원 업로드, 곡 조회, 스템과 악보 내려받기, 실시간 진행률."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path, PurePosixPath
from typing import Annotated, Literal

from fastapi import (
    Body,
    FastAPI,
    HTTPException,
    Query,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.concurrency import run_in_threadpool
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse
from pydantic import ValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.requests import ClientDisconnect

from .audio_check import InvalidAudio, format_from_name, inspect_audio
from .config import Settings
from .edits import InvalidEdit, apply_edits, check_edits, original_of
from .jobs import (
    CommandBuilder,
    JobQueue,
    TranscriptionCommand,
    transcription_command,
    worker_command,
)
from .licenses import catalog
from .models import ModelPrep
from .progress import ProgressHub
from .runtime import CHOICES, MODE_NAMES, RuntimeStore, probe, recommend, resolve
from .schema import (
    UNFINISHED_TRANSCRIPTION,
    AudioSource,
    Edits,
    Project,
    ProjectSummary,
    StemId,
)
from .score_view import ScoreView, TuningName, view_score
from .smart_cue.link import CueLink
from .smart_cue.options import HubChoice, HubOptionsStore
from .smartcue.bridge import SmartCue, Trigger, TriggerError
from .sound.library import SoundLibrary
from .sound.synth import SoundUnavailable
from .sound.voice import WORDS
from .stage.server import StageServer, StageUnavailable
from .stage.setlist import Setlist
from .storage import ProjectNotFound, ProjectStore
from .web_files import attach_web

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
    prepare_models: bool = True,
) -> FastAPI:
    settings = settings or Settings()
    store = ProjectStore(settings.projects_dir)
    hub = ProgressHub()
    runtime = RuntimeStore(settings.data_dir)
    models = ModelPrep(settings.model_dir)

    def current_mode() -> str:
        return resolve(runtime.load(), probe())

    jobs = JobQueue(store, hub, settings, command, transcribe, current_mode)
    sounds = SoundLibrary(settings)
    cue = CueLink(HubOptionsStore(settings.data_dir), store.load)
    stage = StageServer(settings, store, sounds, cue)
    smartcue = SmartCue(store, settings.smartcue_osc_port)
    stage.hub.cue_status = lambda: smartcue.status.model_dump()
    smartcue.on_status = stage.hub.announce
    smartcue.current = lambda: stage.hub.current_song

    def switch(song_id: str | None, section: str | None) -> str:
        from .stage.hub import SwitchError

        try:
            return stage.hub.switch(song_id, section)
        except SwitchError as error:
            raise TriggerError(str(error)) from error

    smartcue.switch = switch

    def stem_path(project: Project, stem_id: StemId) -> Path:
        stem = next((stem for stem in project.stems if stem.id == stem_id), None)
        if stem is None:
            raise HTTPException(404, "스템을 찾을 수 없습니다.")
        path = store.folder(project.id) / stem.path
        if not path.is_file():
            raise HTTPException(404, "스템 파일이 없습니다.")
        return path

    async def watch_scores() -> None:
        """음표를 다시 찾으면 합주 중인 팀원 화면의 악보도 새로 받게 합니다."""
        with hub.listen() as updates:
            while True:
                summary = await updates.get()
                if summary.transcription.status == "completed":
                    stage.hub.song_changed(summary.id)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        store.remove_incomplete()
        stage.hub.bind_loop()
        await jobs.start()
        watcher = asyncio.create_task(watch_scores())
        cue.start()
        smartcue.start()
        if prepare_models:
            models.start()
        yield
        watcher.cancel()
        smartcue.stop()
        await cue.stop()
        await stage.close()
        await jobs.stop()
        sounds.close()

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
        allow_methods=["GET", "POST", "PUT"],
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

    @app.exception_handler(SoundUnavailable)
    async def sound_unavailable(_: Request, error: SoundUnavailable) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=503)

    @app.exception_handler(StageUnavailable)
    async def stage_unavailable(_: Request, error: StageUnavailable) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=503)

    @app.get("/api/runtime")
    def runtime_status() -> dict[str, object]:
        hardware = probe()
        choice = runtime.load()
        mode = resolve(choice, hardware)
        device = "cpu" if mode == "compat" else (hardware.gpu or "cpu")
        return {
            "choice": choice,
            "mode": mode,
            "mode_name": MODE_NAMES[mode],
            "recommended": recommend(hardware),
            "device": device,
            "gpu": hardware.gpu,
            "cores": hardware.cores,
            "ram_gb": round(hardware.ram_bytes / 1024**3, 1),
            "models": models.snapshot(),
        }

    @app.put("/api/runtime")
    def save_runtime(body: Annotated[dict[str, object], Body()]) -> dict[str, object]:
        choice = body.get("choice")
        if choice not in CHOICES:
            raise HTTPException(422, "처리 모드는 자동, 고속 정밀, 일반 호환 중 하나여야 합니다.")
        runtime.save(choice)  # type: ignore[arg-type]
        return runtime_status()

    @app.post("/api/runtime/models")
    def retry_models() -> dict[str, object]:
        models.start()
        return models.snapshot()

    @app.get("/api/licenses")
    def licenses() -> dict[str, object]:
        return catalog()

    @app.get("/api/projects")
    def list_projects() -> list[ProjectSummary]:
        return [ProjectSummary.from_project(project) for project in store.list()]

    @app.get("/api/projects/{project_id}")
    def get_project(project_id: str) -> Project:
        return store.load(project_id)

    @app.get("/api/projects/{project_id}/stems/{stem_id}")
    def get_stem(
        project_id: str,
        stem_id: StemId,
        transpose: Annotated[int, Query(ge=-6, le=6)] = 0,
    ) -> FileResponse:
        """분리한 원곡 소리. 드럼은 키를 바꿔도 음높이를 옮기지 않습니다."""
        path = stem_path(store.load(project_id), stem_id)
        if transpose and stem_id != "drums":
            path = sounds.shifted_stem(store.folder(project_id), path, stem_id, transpose)
        return _sound(path)

    @app.get("/api/projects/{project_id}/midi-sound/{stem_id}")
    def get_midi_sound(project_id: str, stem_id: StemId) -> FileResponse:
        """원곡과 같은 길이로 연주한 미디 소리."""
        project = store.load(project_id)
        reference = stem_path(project, stem_id)
        return _sound(sounds.midi_sound(store.folder(project_id), project, stem_id, reference))

    @app.get("/api/voice/{word}")
    def get_voice(word: str, speed: Literal["normal", "fast"] = "normal") -> FileResponse:
        if word not in WORDS:
            raise HTTPException(404, "읽을 수 없는 낱말입니다.")
        return _sound(sounds.voice.clip(word, speed))

    @app.get("/api/projects/{project_id}/score")
    def get_score(
        project_id: str,
        stem: Annotated[list[StemId], Query(min_length=1)],
        capo: Annotated[int, Query(ge=0, le=7)] = 0,
        tuning: TuningName = "standard",
    ) -> ScoreView:
        return view_score(store.load(project_id), stem, capo, tuning)

    @app.put("/api/projects/{project_id}/edits")
    def save_edits(project_id: str, edits: Edits) -> Project:
        def change(project: Project) -> None:
            if project.analysis is None:
                raise HTTPException(409, "음원 분석이 끝난 뒤에 고칠 수 있습니다.")
            if edits.revision != project.edits.revision:
                raise HTTPException(409, "다른 창에서 고친 내용이 있습니다. 곡을 다시 열어 주세요.")
            original = original_of(project)
            try:
                check_edits(original, edits)
            except InvalidEdit as error:
                raise HTTPException(422, str(error)) from None
            apply_edits(
                project, original, edits.model_copy(update={"revision": edits.revision + 1})
            )

        project = store.update(project_id, change)
        stage.hub.song_changed(project_id)
        return project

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
    async def start_transcription(
        project_id: str, task: Literal["notes", "files"] = "notes"
    ) -> Project:
        """notes는 음표부터 다시 찾고, files는 고친 내용으로 파일만 다시 만듭니다."""
        project = store.load(project_id)
        if project.processing.status != "completed":
            raise HTTPException(409, "음원 분리와 분석이 끝난 뒤에 만들 수 있습니다.")
        if project.transcription.status in UNFINISHED_TRANSCRIPTION:
            raise HTTPException(409, "이미 만들고 있습니다.")
        if task == "files" and not project.performances:
            raise HTTPException(409, "음표를 먼저 찾아야 합니다.")
        return jobs.enqueue_transcription(project_id, task)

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

    @app.post("/api/stage/open", status_code=204)
    async def open_stage(secure: bool = False) -> None:
        """합주 세션을 엽니다. 이때부터 닫을 때까지만 같은 네트워크에서 들어올 수 있습니다."""
        await stage.open(secure)

    @app.post("/api/stage/close", status_code=204)
    async def close_stage() -> None:
        await stage.close()

    @app.put("/api/setlist")
    async def save_setlist(setlist: Setlist) -> Setlist:
        return await stage.hub.save_setlist(setlist)

    @app.put("/api/smart-cue", status_code=204)
    async def choose_cue_hub(choice: Annotated[dict[str, object], Body()]) -> None:
        """스마트 큐 허브의 주소를 정하고 연결하거나 끊습니다."""
        try:
            await cue.configure(HubChoice.model_validate(choice))
        except ValidationError:
            raise HTTPException(422, "허브 주소를 확인해 주세요. 예: 192.168.0.10:43600") from None

    @app.put("/api/projects/{project_id}/cue")
    async def save_cue(project_id: str, body: Annotated[dict[str, object], Body()]) -> Project:
        """곡의 큐 아이디를 바꿉니다. 비우면 지웁니다."""
        raw = body.get("cue_id")
        cue_id = raw.strip() if isinstance(raw, str) and raw.strip() else None
        try:
            project = await run_in_threadpool(stage.hub._setlists.set_cue, project_id, cue_id)
        except ProjectNotFound:
            raise
        except ValueError as error:
            raise HTTPException(422, str(error)) from None
        stage.hub.song_changed(project_id)
        await stage.hub._read_songs()
        stage.hub.announce()
        return project

    @app.post("/api/smartcue/trigger")
    async def smartcue_trigger(body: Annotated[dict[str, object], Body()]) -> dict[str, object]:
        """스마트큐의 곡 전환 신호. action은 load_song, next_song, jump_section입니다."""
        try:
            request = Trigger.model_validate(body)
        except ValidationError:
            raise HTTPException(422, "신호의 모양이 올바르지 않습니다.") from None
        try:
            return await smartcue.trigger(request, "HTTP")
        except TriggerError as error:
            raise HTTPException(409, str(error)) from None

    @app.get("/api/smartcue")
    def smartcue_status() -> dict[str, object]:
        return smartcue.status.model_dump()

    @app.websocket("/ws/smartcue")
    async def smartcue_socket(socket: WebSocket) -> None:
        """스마트큐와 상태를 주고받습니다. 신호는 HTTP와 같은 모양입니다."""
        origin = socket.headers.get("origin")
        if origin is not None and origin not in settings.allowed_origins:
            await socket.close(code=1008)
            return
        await socket.accept()
        smartcue.socket_changed(1)
        await socket.send_text(
            json.dumps({"type": "status", **smartcue.status.model_dump()}, ensure_ascii=False)
        )
        try:
            while True:
                text = await socket.receive_text()
                try:
                    request = Trigger.model_validate_json(text[:500])
                    result = await smartcue.trigger(request, "웹소켓")
                    await socket.send_text(
                        json.dumps({"type": "result", **result}, ensure_ascii=False)
                    )
                except TriggerError as error:
                    await socket.send_text(
                        json.dumps({"type": "error", "message": str(error)}, ensure_ascii=False)
                    )
                except (ValidationError, ValueError):
                    await socket.send_text(
                        json.dumps(
                            {"type": "error", "message": "신호의 모양이 올바르지 않습니다."},
                            ensure_ascii=False,
                        )
                    )
        except WebSocketDisconnect:
            pass
        finally:
            smartcue.socket_changed(-1)

    @app.websocket("/ws/stage")
    async def stage_socket(socket: WebSocket, take_over: bool = False) -> None:
        if socket.headers.get("origin") not in settings.allowed_origins:
            await socket.close(code=1008)
            return
        await stage.hub.serve_host(socket, take_over)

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

    if settings.web_dir is not None:
        attach_web(app, settings.web_dir)

    return app


def _sound(path: Path) -> FileResponse:
    # 같은 주소라도 음표를 고치면 소리가 바뀌므로 브라우저가 옛 소리를 다시 쓰지 않게 합니다.
    return FileResponse(path, media_type="audio/wav", headers={"Cache-Control": "no-cache"})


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
