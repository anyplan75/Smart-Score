# Copyright (c) 2026 anyplan75. All rights reserved.
"""스마트큐의 OSC 신호를 UDP로 받습니다. python-osc를 씁니다."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable

from pythonosc.dispatcher import Dispatcher
from pythonosc.osc_server import ThreadingOSCUDPServer

logger = logging.getLogger("scoreforge.smartcue")


class OscListener:
    def __init__(self, port: int, receive: Callable[[str, list[object]], None]) -> None:
        self.port = port
        self._receive = receive
        self._server: ThreadingOSCUDPServer | None = None
        self._thread: threading.Thread | None = None
        self.error: str | None = None

    @property
    def running(self) -> bool:
        return self._server is not None

    def start(self) -> None:
        if self.port == 0 or self._server is not None:
            return
        dispatcher = Dispatcher()
        dispatcher.set_default_handler(self._handle)
        try:
            # 이 컴퓨터에서만 받습니다. 다른 기기의 스마트큐는 아직 열지 않습니다.
            self._server = ThreadingOSCUDPServer(("127.0.0.1", self.port), dispatcher)
        except OSError:
            self.error = (
                f"OSC {self.port}번을 열지 못했습니다. 다른 프로그램이 쓰고 있으면 "
                "SCOREFORGE_SMARTCUE_OSC_PORT로 다른 번호를 정해 주세요."
            )
            logger.warning("%s", self.error)
            return
        self.error = None
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        logger.info("스마트큐 OSC를 받습니다: 127.0.0.1:%d", self.port)

    def stop(self) -> None:
        server, self._server = self._server, None
        if server is None:
            return
        server.shutdown()
        server.server_close()
        if self._thread:
            self._thread.join(timeout=2)
            self._thread = None

    def _handle(self, address: str, *args: object) -> None:
        self._receive(address, list(args))
