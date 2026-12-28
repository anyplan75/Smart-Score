# Copyright (c) 2026 anyplan75. All rights reserved.
"""시험용 스마트 큐 허브와, 곡 소식을 받아 박의 시각을 계산하는 시험용 제품.

지금의 스마트 큐 허브(smartq/server)와 똑같이 답합니다. relays가 참이면 규격 문서에서 요청한
곡 소식 전달까지 합니다.
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

import pytest
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import ClientConnection, connect
from websockets.sync.server import Server, ServerConnection, serve

SONG_MESSAGES = ("SONG_MAP", "SONG_STATE")


class CueHub:
    def __init__(self, relays: bool = True) -> None:
        self.relays = relays
        # 허브 컴퓨터의 시계가 스코어 컴퓨터보다 앞선 정도(초)
        self.ahead = 3600.0
        self.answers = True
        self.port = 0
        self.heard: list[dict] = []
        self.parts: dict[str, str] = {}
        self._kept: dict[str, dict] = {}
        self._keeper: ServerConnection | None = None
        self._clients: dict[ServerConnection, str] = {}
        self._server: Server | None = None
        self._lock = threading.Lock()

    @property
    def address(self) -> str:
        return f"127.0.0.1:{self.port}"

    def now_ms(self) -> int:
        return int((time.time() + self.ahead) * 1000)

    def start(self) -> None:
        self._server = serve(self._serve, "127.0.0.1", self.port, compression=None)
        self.port = self._server.socket.getsockname()[1]
        threading.Thread(target=self._server.serve_forever, daemon=True).start()

    def stop(self) -> None:
        assert self._server
        self._server.shutdown()
        with self._lock:
            clients = list(self._clients)
        for client in clients:
            client.close_socket()

    def of(self, kind: str) -> list[dict]:
        return [message for message in list(self.heard) if message["type"] == kind]

    def broadcast(self, message: dict) -> None:
        text = json.dumps(message, ensure_ascii=False)
        with self._lock:
            clients = list(self._clients)
        for client in clients:
            try:
                client.send(text)
            except ConnectionClosed:
                pass

    def _serve(self, socket: ServerConnection) -> None:
        try:
            for text in socket:
                self._receive(socket, json.loads(text))
        except ConnectionClosed:
            pass
        finally:
            with self._lock:
                self._clients.pop(socket, None)
            if socket is self._keeper:
                self._kept.clear()

    def _receive(self, socket: ServerConnection, message: dict) -> None:
        assert isinstance(message["msgId"], str) and message["msgId"]
        assert isinstance(message["sentAt"], int | float)
        self.heard.append(message)
        kind = message["type"]
        if not self.answers:
            return
        if kind == "REGISTER":
            with self._lock:
                self._clients[socket] = message["clientId"]
            self.parts[message["clientId"]] = message["part"]
            self._answer_time(socket, message["clientId"], message["sentAt"])
            for kept in self._kept.values():
                socket.send(json.dumps(kept))
        elif kind == "TIME_SYNC_REQ":
            self._answer_time(socket, message["clientId"], message["clientTimeMs"])
        elif kind in SONG_MESSAGES and self.relays:
            self._keeper, self._kept[kind] = socket, message
            self.broadcast(message)
        elif kind not in ("HEARTBEAT", "ACK"):
            self._send(socket, type="ERROR", code="UNSUPPORTED", message=f"모르는 종류: {kind}")

    def _answer_time(self, socket: ServerConnection, client_id: str, asked: float) -> None:
        now = self.now_ms()
        self._send(
            socket, type="TIME_SYNC_RES", clientId=client_id, hubTimeMs=now,
            clientTimeMs=asked, clockOffsetMs=now - asked,
        )  # fmt: skip

    def _send(self, socket: ServerConnection, **message: object) -> None:
        socket.send(json.dumps({"msgId": "hub_1", "sentAt": self.now_ms(), **message}))


class Product:
    """규격대로 만든 받는 쪽. 박의 허브 시각을 스스로 계산합니다."""

    def __init__(self, socket: ClientConnection) -> None:
        self._socket = socket
        self.map: dict | None = None
        self.state: dict | None = None

    def wait(self, matches: Callable[[dict], bool], timeout: float = 5) -> dict:
        """맞는 SONG_STATE가 올 때까지 읽습니다."""
        deadline = time.monotonic() + timeout
        while (left := deadline - time.monotonic()) > 0:
            try:
                message = json.loads(self._socket.recv(timeout=left))
            except TimeoutError:
                break
            if message["type"] == "SONG_MAP":
                self.map = message
            elif message["type"] == "SONG_STATE":
                assert self.map and self.map["songId"] == message["songId"]
                assert self.map["mapVersion"] == message["mapVersion"]
                self.state = message
                if matches(message):
                    return message
        pytest.fail("기다리던 곡 상태가 오지 않았습니다.")

    def hub_ms_of(self, song_sec: float) -> float:
        """곡의 그 위치가 울리는 허브 시각"""
        assert self.state
        return self.state["hubTimeMs"] + (song_sec - self.state["positionSec"]) * 1000


@contextmanager
def product(hub: CueHub) -> Iterator[Product]:
    with connect(f"ws://{hub.address}/ws", compression=None) as socket:
        socket.send(
            json.dumps(
                {
                    "type": "REGISTER", "msgId": "reg_1", "sentAt": time.time() * 1000,
                    "clientId": "light-1", "part": "LIGHTING", "name": "시험 조명",
                }
            )
        )  # fmt: skip
        yield Product(socket)
