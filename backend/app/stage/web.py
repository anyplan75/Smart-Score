# Copyright (c) 2026 anyplan75. All rights reserved.
"""팀원에게만 여는 웹 서버. 악보 보기와 동기화에 필요한 것만 있고, 고치거나 지우는 길은 없습니다.

업로드, 수정, 내보내기는 127.0.0.1의 다른 서버(app/main.py)에만 있습니다.
"""

from __future__ import annotations

import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Annotated

import httpx
from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response, WebSocket
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse, StreamingResponse
from starlette.background import BackgroundTask
from starlette.exceptions import HTTPException as StarletteHTTPException

from ..schema import Project, StemId
from ..score_view import ScoreView, TuningName, view_score
from ..sound.library import SoundLibrary
from ..sound.synth import SoundUnavailable
from ..storage import ProjectNotFound, ProjectStore
from .hub import CLOSED_BAD_TOKEN, StageHub
from .songs import StageSong, stage_song

# 받아 온 웹 화면의 주소를 httpx가 로그에 남기지 않게 합니다.
logging.getLogger("httpx").setLevel(logging.WARNING)

_PAGES = {"/team", "/team/", "/team.webmanifest", "/sw.js", "/icon.svg", "/favicon.ico"}
_FOLDERS = ("/_next/static/", "/alphatab/")
_PASSED_ON = {
    "content-type",
    "content-encoding",
    "content-length",
    "cache-control",
    "etag",
    "last-modified",
    "vary",
}
_ASKED = {"accept", "accept-encoding", "if-none-match", "if-modified-since"}
_SAFETY_HEADERS = {
    "Referrer-Policy": "no-referrer",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
}


def create_member_app(
    hub: StageHub,
    store: ProjectStore,
    sounds: SoundLibrary,
    pages: httpx.AsyncClient,
    address: str,
    origins: tuple[str, ...],
    authority: Path | None,
) -> FastAPI:
    app = FastAPI(title="ScoreForge AI 합주", docs_url=None, redoc_url=None, openapi_url=None)

    def check_token(x_stage_token: Annotated[str, Header()] = "") -> None:
        if hub.session is None or not hub.session.accepts(x_stage_token):
            raise HTTPException(401, "끝난 세션입니다. 리더의 QR 코드를 다시 찍어 주세요.")

    def shared_project(song_id: str) -> Project:
        if not hub.allows(song_id):
            raise HTTPException(404, "이 세션에 없는 곡입니다.")
        return store.load(song_id)

    allowed = Depends(check_token)

    @app.middleware("http")
    async def protect(
        request: Request, call_next: Callable[[Request], Awaitable[Response]]
    ) -> Response:
        if request.method not in ("GET", "HEAD"):
            return JSONResponse({"detail": "팀원은 볼 수만 있습니다."}, status_code=405)
        origin = request.headers.get("origin")
        if origin is not None and origin not in origins:
            return JSONResponse(
                {"detail": "허용되지 않은 주소에서 온 요청입니다."}, status_code=403
            )
        response = await call_next(request)
        response.headers.update(_SAFETY_HEADERS)
        return response

    app.add_middleware(TrustedHostMiddleware, allowed_hosts=[address])

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, error: StarletteHTTPException) -> JSONResponse:
        known = isinstance(error, HTTPException)
        return JSONResponse(
            {"detail": error.detail if known else "찾을 수 없습니다."},
            status_code=error.status_code,
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, __: RequestValidationError) -> JSONResponse:
        return JSONResponse({"detail": "요청 값이 올바르지 않습니다."}, status_code=422)

    @app.exception_handler(ProjectNotFound)
    async def project_not_found(_: Request, __: ProjectNotFound) -> JSONResponse:
        return JSONResponse({"detail": "곡을 찾을 수 없습니다."}, status_code=404)

    @app.exception_handler(SoundUnavailable)
    async def sound_unavailable(_: Request, error: SoundUnavailable) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, status_code=503)

    @app.get("/stage/songs/{song_id}", dependencies=[allowed])
    def get_song(song_id: str) -> StageSong:
        song = stage_song(shared_project(song_id))
        if song is None:
            raise HTTPException(409, "음원 분석이 끝난 뒤에 볼 수 있습니다.")
        return song

    @app.get("/stage/songs/{song_id}/score", dependencies=[allowed])
    def get_score(
        song_id: str,
        stem: Annotated[list[StemId], Query(min_length=1, max_length=6)],
        capo: Annotated[int, Query(ge=0, le=7)] = 0,
        tuning: TuningName = "standard",
    ) -> ScoreView:
        return view_score(shared_project(song_id), stem, capo, tuning)

    @app.get("/stage/songs/{song_id}/sound", dependencies=[allowed])
    def get_sound(song_id: str) -> FileResponse:
        project = shared_project(song_id)
        path = sounds.practice_mix(store.folder(project.id), project)
        return FileResponse(path, media_type="audio/flac", headers={"Cache-Control": "no-cache"})

    @app.get("/stage/ca.crt")
    def get_authority() -> FileResponse:
        """이 컴퓨터의 HTTPS를 믿게 하는 공개 인증서. 비밀 값이 아닙니다."""
        if authority is None:
            raise HTTPException(404, "HTTPS를 켜지 않은 세션입니다.")
        return FileResponse(
            authority,
            media_type="application/x-x509-ca-cert",
            filename="ScoreForge.crt",
        )

    @app.websocket("/stage/ws")
    async def member_socket(socket: WebSocket) -> None:
        if socket.headers.get("origin") not in origins:
            await socket.close(code=CLOSED_BAD_TOKEN)
            return
        await hub.serve_member(socket)

    @app.get("/{path:path}")
    async def get_page(request: Request, path: str) -> Response:
        """팀원 화면만 웹 서버에서 받아 넘깁니다. 관리 화면은 여기서 열리지 않습니다."""
        target = "/" + path
        if ".." in target or not (target in _PAGES or target.startswith(_FOLDERS)):
            raise HTTPException(404, "찾을 수 없습니다.")
        headers = {name: value for name, value in request.headers.items() if name in _ASKED}
        # 적지 않으면 httpx가 압축을 청해, 압축을 모르는 브라우저에도 압축본이 갑니다.
        headers.setdefault("accept-encoding", "identity")
        try:
            answer = await pages.send(
                pages.build_request("GET", target, headers=headers), stream=True
            )
        except httpx.HTTPError:
            return PlainTextResponse("화면을 준비하는 서버가 꺼져 있습니다.", status_code=502)
        return StreamingResponse(
            answer.aiter_raw(),
            status_code=answer.status_code,
            headers={name: value for name, value in answer.headers.items() if name in _PASSED_ON},
            background=BackgroundTask(answer.aclose),
        )

    return app
