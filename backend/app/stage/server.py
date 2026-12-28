# Copyright (c) 2026 anyplan75. All rights reserved.
"""합주 세션을 여는 동안에만 같은 네트워크에 팀원용 서버를 켭니다. 닫으면 그 문도 닫힙니다."""

from __future__ import annotations

import asyncio
import contextlib
import errno
import logging
import socket
from collections.abc import Iterator
from pathlib import Path

import httpx
import uvicorn
from fastapi import FastAPI

from ..config import Settings
from ..smart_cue.link import CueLink
from ..sound.library import SoundLibrary
from ..storage import ProjectStore
from .certificate import Certificates, prepare_certificates
from .hub import StageHub
from .network import lan_address
from .setlist import SetlistStore
from .web import create_member_app

logger = logging.getLogger("scoreforge.stage")

_START_TIMEOUT_SEC = 10
# 팀원의 Wi-Fi가 끊긴 것을 이 시간의 두 배 안에 알아챕니다.
_PING_SEC = 4


class StageUnavailable(Exception):
    """세션을 열지 못한 이유"""


class _QuietServer(uvicorn.Server):
    """종료 신호(Ctrl+C)는 본 서버가 받아야 하므로 가로채지 않습니다."""

    @contextlib.contextmanager
    def capture_signals(self) -> Iterator[None]:
        yield


class StageServer:
    def __init__(
        self, settings: Settings, store: ProjectStore, sounds: SoundLibrary, cue: CueLink
    ) -> None:
        self._settings = settings
        self._store = store
        self._sounds = sounds
        self.hub = StageHub(store, SetlistStore(store, settings.data_dir), cue)
        self._lock = asyncio.Lock()
        self._running: list[tuple[_QuietServer, asyncio.Task[None]]] = []
        self._pages: httpx.AsyncClient | None = None

    async def open(self, secure: bool) -> None:
        async with self._lock:
            if self.hub.session:
                return
            address = self._settings.stage_host or lan_address()
            if address is None:
                raise StageUnavailable("Wi-Fi나 유선 네트워크에 연결한 뒤 다시 열어 주세요.")
            port = self._settings.stage_port
            origins = [f"http://{address}:{port}"]
            doors = [_listen(address, port)]
            certificates: Certificates | None = None
            try:
                if secure:
                    folder = self._settings.secret_dir / "https"
                    certificates = await asyncio.to_thread(prepare_certificates, folder, address)
                    origins.append(f"https://{address}:{port + 1}")
                    doors.append(_listen(address, port + 1))
                await self._start(address, tuple(origins), doors, certificates)
            except BaseException:
                for door in doors:
                    door.close()
                await self._stop()
                raise
            session = await self.hub.begin()
            # 비밀 값은 # 뒤에 둡니다. 브라우저가 서버로 보내지 않아 기록에 남지 않습니다.
            self.hub.show_host(
                {"addresses": [f"{origin}/team#{session.token}" for origin in origins]}
            )
            logger.info("합주 세션을 열었습니다: %s", ", ".join(origins))

    async def close(self) -> None:
        async with self._lock:
            if self.hub.session is None:
                return
            # uvicorn은 다음 점검 때에야 문을 닫으므로, 새 접속은 여기서 먼저 막습니다.
            for server, _ in self._running:
                for door in server.servers:
                    door.close()
            self.hub.show_host({})
            self.hub.end()
            await self._stop()
            logger.info("합주 세션을 닫았습니다.")

    async def _start(
        self,
        address: str,
        origins: tuple[str, ...],
        doors: list[socket.socket],
        certificates: Certificates | None,
    ) -> None:
        self._pages = httpx.AsyncClient(base_url=self._settings.web_url, timeout=10)
        app = create_member_app(
            self.hub,
            self._store,
            self._sounds,
            self._pages,
            address,
            origins,
            certificates.authority if certificates else None,
        )
        for index, door in enumerate(doors):
            await self._serve(app, door, certificates if index == 1 else None)

    async def _serve(
        self, app: FastAPI, door: socket.socket, certificates: Certificates | None
    ) -> None:
        secrets: dict[str, Path] = {}
        if certificates:
            secrets = {
                "ssl_certfile": certificates.server,
                "ssl_keyfile": certificates.server_key,
            }
        server = _QuietServer(
            uvicorn.Config(
                app,
                lifespan="off",
                log_level="warning",
                access_log=False,
                server_header=False,
                ws_ping_interval=_PING_SEC,
                ws_ping_timeout=_PING_SEC,
                ws_max_size=8192,
                timeout_graceful_shutdown=2,
                **secrets,
            )
        )
        task = asyncio.create_task(server.serve(sockets=[door]))
        self._running.append((server, task))
        async with asyncio.timeout(_START_TIMEOUT_SEC):
            while not server.started:
                if task.done():
                    raise StageUnavailable("팀원용 서버를 켜지 못했습니다.")
                await asyncio.sleep(0.01)

    async def _stop(self) -> None:
        for server, _ in self._running:
            server.should_exit = True
        await asyncio.gather(*(task for _, task in self._running), return_exceptions=True)
        self._running.clear()
        if self._pages:
            await self._pages.aclose()
            self._pages = None


def _listen(address: str, port: int) -> socket.socket:
    door = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    door.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    try:
        door.bind((address, port))
    except OSError as error:
        door.close()
        if error.errno == errno.EADDRINUSE:
            raise StageUnavailable(
                f"다른 프로그램이 {port}번을 쓰고 있습니다. 그 프로그램을 끄거나 "
                "SCOREFORGE_STAGE_PORT로 다른 번호를 정해 주세요."
            ) from None
        raise StageUnavailable("네트워크 주소가 바뀌었습니다. 연결을 확인해 주세요.") from None
    door.setblocking(False)
    return door
