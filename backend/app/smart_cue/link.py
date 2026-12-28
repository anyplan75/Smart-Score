# Copyright (c) 2026 anyplan75. All rights reserved.
"""스마트 큐 허브와의 연결. 끊기면 혼자 다시 붙고, 그동안에도 스코어의 재생에는 손대지 않습니다."""

from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel
from websockets.asyncio.client import ClientConnection, connect
from websockets.exceptions import WebSocketException

from ..schema import Project
from ..stage import clock
from ..stage.session import Transport
from ..storage import ProjectNotFound
from .clock import HubClock
from .messages import Message, SongMap
from .options import HubChoice, HubOptions, HubOptionsStore

logger = logging.getLogger("scoreforge.smart_cue")

# 허브가 아직 모르는 파트이지만 등록은 됩니다. ALL로 붙으면 허브의 모든 연결 표시등이 켜집니다.
_PART = "SCORE"
_OPEN_TIMEOUT_SEC = 3
_RETRY_SEC = 1
_PING_SEC = 1
# 연결되자마자 시계를 맞추기 위해 빠르게 여러 번 묻습니다.
_FIRST_PINGS = 8
_FIRST_PING_SEC = 0.06
_HEARTBEAT_SEC = 2
# 1초마다 묻는 시각의 답이 이만큼 없으면 끊긴 것으로 봅니다.
_SILENCE_SEC = 4
# 바뀐 것이 없어도 다시 보내, 늦게 들어온 제품도 맞고 BPM과 마디가 새로워지게 합니다.
_REPEAT_SEC = 2
# 허브 시각을 이보다 잘못 알고 있었으면 바로 다시 보냅니다.
_CLOCK_SHIFT_SEC = 0.003
_MAX_MESSAGE = 8 * 1024 * 1024

# 연결이 끊긴 것과 허브가 알 수 없는 답을 보낸 것
_LINK_ERRORS = (OSError, WebSocketException, ValueError, LookupError, TypeError, AttributeError)

LinkState = Literal["off", "connecting", "connected", "lost"]


class HubStatus(BaseModel):
    enabled: bool
    address: str
    state: LinkState
    # 허브가 곡 소식을 다른 제품에 넘겨주는지. 아직 모르면 None입니다.
    relaying: bool | None


class CueLink:
    def __init__(
        self,
        store: HubOptionsStore,
        load_song: Callable[[str], Project],
        on_status: Callable[[], None] = lambda: None,
    ) -> None:
        self._store = store
        self._load_song = load_song
        self.on_status = on_status
        self._options = store.load()
        self._state: LinkState = "off"
        self._relaying: bool | None = None
        self._task: asyncio.Task[None] | None = None
        self._transport: Transport | None = None
        self._choosing = asyncio.Lock()
        self._socket: ClientConnection | None = None
        self._map: SongMap | None = None
        self._map_sent = False
        # 곡을 고칠 때마다 늘어납니다. 표를 읽는 사이에 또 고쳤는지 알아봅니다.
        self._edition = 0
        self._changed = asyncio.Event()
        self._clock = HubClock()
        self._asked: dict[float, float] = {}
        self._used_offset: float | None = None

    @property
    def status(self) -> HubStatus:
        return HubStatus(
            enabled=self._options.enabled,
            address=self._options.address,
            state=self._state,
            relaying=self._relaying,
        )

    def start(self) -> None:
        if self._options.enabled and self._task is None:
            self._enter("connecting")
            self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        """허브에서 물러납니다. 따라오던 제품이 혼자 계속 가지 않게 멈춤을 알리고 끊습니다."""
        task, self._task = self._task, None
        if task is None:
            return
        if self._socket and self._transport:
            try:
                async with asyncio.timeout(1):
                    await self._tell_state(self._socket, _stopped(self._transport))
            except (OSError, WebSocketException):
                pass
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        self._enter("off")

    async def configure(self, choice: HubChoice) -> None:
        options = HubOptions.model_validate({**dict(self._options), **dict(choice)})
        # 단추를 잇달아 눌러도 연결이 겹치지 않게 하나씩 바꿉니다.
        async with self._choosing:
            await asyncio.to_thread(self._store.save, options)
            await self.stop()
            self._options = options
            self.start()
        self.on_status()

    # 스코어에서 일어난 일

    def follow(self, transport: Transport) -> None:
        """소리가 실제로 움직인 결과"""
        self._transport = transport
        self._changed.set()

    def silence(self) -> None:
        """소리가 나오던 화면이 닫혔습니다."""
        if self._transport:
            self.follow(_stopped(self._transport))

    def song_changed(self, song_id: str) -> None:
        """박자나 구간을 고쳤습니다."""
        self._edition += 1
        if self._transport and self._transport.song_id == song_id:
            self._map = None
            self._changed.set()

    # 연결

    async def _run(self) -> None:
        while True:
            try:
                await self._talk()
            except _LINK_ERRORS as error:
                # 허브에서 무슨 일이 생겨도 스코어는 멈추지 않고, 기록은 처음 끊길 때만 남깁니다.
                if self._state != "lost":
                    logger.warning("스마트 큐 허브와 연결되지 않았습니다: %s", _reason(error))
            self._enter("lost")
            await asyncio.sleep(_RETRY_SEC)

    async def _talk(self) -> None:
        async with connect(
            f"ws://{self._options.address}/ws",
            open_timeout=_OPEN_TIMEOUT_SEC,
            close_timeout=1,
            ping_interval=None,
            compression=None,
            proxy=None,
            max_size=_MAX_MESSAGE,
        ) as socket:
            self._clock = HubClock()
            self._asked.clear()
            self._map_sent = False
            self._socket = socket
            await self._send(
                socket,
                {
                    "type": "REGISTER",
                    "clientId": self._options.client_id,
                    "part": _PART,
                    "name": "스마트 스코어",
                },
            )
            helpers = [
                asyncio.create_task(self._ask_time(socket)),
                asyncio.create_task(self._beat_heart(socket)),
                asyncio.create_task(self._tell_song(socket)),
            ]
            listening = asyncio.create_task(self._listen(socket))
            try:
                done, _ = await asyncio.wait(
                    [*helpers, listening], return_when=asyncio.FIRST_COMPLETED
                )
                for task in done:
                    task.result()
            finally:
                self._socket = None
                for task in (*helpers, listening):
                    task.cancel()
                await asyncio.gather(*helpers, listening, return_exceptions=True)

    async def _listen(self, socket: ClientConnection) -> None:
        while True:
            async with asyncio.timeout(_SILENCE_SEC):
                text = await socket.recv()
            received = clock.now()
            message = json.loads(text)
            kind = message.get("type")
            if kind == "TIME_SYNC_RES":
                self._learn_time(message, received)
            elif kind == "GO" or kind == "PANIC":
                await self._acknowledge(socket, message)
            elif kind == "ERROR" and message.get("code") == "UNSUPPORTED":
                self._learn_relay(False)
            elif kind == "SONG_STATE" and message.get("clientId") == self._options.client_id:
                self._learn_relay(True)

    def _learn_time(self, message: Message, received: float) -> None:
        # 등록할 때 묻지 않아도 오는 답은 언제 물었는지 몰라 쓰지 않습니다.
        sent = self._asked.pop(message["clientTimeMs"], None)
        if sent is None:
            return
        self._clock.add(sent, message["hubTimeMs"], received)
        self._enter("connected")
        used = self._used_offset
        if used is None or abs(self._clock.offset - used) > _CLOCK_SHIFT_SEC:
            self._changed.set()

    async def _acknowledge(self, socket: ClientConnection, message: Message) -> None:
        """받았다고 알리지 않으면 허브가 경고를 띄웁니다. 스코어의 재생은 바꾸지 않습니다."""
        cue_id = message["cue"]["id"] if message["type"] == "GO" else "__panic__"
        await self._send(
            socket, {"type": "ACK", "refMsgId": message["msgId"], "cueId": cue_id, "ok": True}
        )

    async def _ask_time(self, socket: ClientConnection) -> None:
        count = 0
        while True:
            mark = time.time() * 1000
            self._asked[mark] = clock.now()
            await self._send(socket, {"type": "TIME_SYNC_REQ", "clientTimeMs": mark})
            count += 1
            await asyncio.sleep(_FIRST_PING_SEC if count < _FIRST_PINGS else _PING_SEC)

    async def _beat_heart(self, socket: ClientConnection) -> None:
        while True:
            await asyncio.sleep(_HEARTBEAT_SEC)
            await self._send(socket, {"type": "HEARTBEAT"})

    async def _tell_song(self, socket: ClientConnection) -> None:
        self._used_offset = None
        while True:
            try:
                async with asyncio.timeout(_REPEAT_SEC):
                    await self._changed.wait()
            except TimeoutError:
                pass
            self._changed.clear()
            song_id = self._transport and self._transport.song_id
            if song_id and (self._map is None or self._map.song_id != song_id):
                await self._read_map(song_id)
            # 표를 읽는 사이에 소리가 움직였을 수 있으므로 가장 새로운 상태를 보냅니다.
            if self._transport:
                await self._tell_state(socket, self._transport)

    async def _tell_state(self, socket: ClientConnection, transport: Transport) -> None:
        song = self._map
        if song is None or song.song_id != transport.song_id:
            return
        if not self._clock.ready or self._relaying is False:
            return
        if not self._map_sent:
            await self._send(socket, song.message())
            self._map_sent = True
        state, at = song.state(transport, clock.now())
        self._used_offset = self._clock.offset
        await self._send(socket, {**state, "hubTimeMs": round(self._clock.hub_ms(at), 1)})

    async def _read_map(self, song_id: str) -> None:
        edition = self._edition
        self._map = None
        try:
            song = SongMap(await asyncio.to_thread(self._load_song, song_id))
        except (ProjectNotFound, ValueError, OSError):
            return
        if edition == self._edition:
            self._map = song
            self._map_sent = False

    async def _send(self, socket: ClientConnection, message: Message) -> None:
        kind = str(message["type"])
        envelope = {
            "msgId": f"{kind.lower()}_{secrets.token_hex(6)}",
            "sentAt": round(time.time() * 1000),
            "clientId": self._options.client_id,
        }
        await socket.send(json.dumps({**message, **envelope}, ensure_ascii=False))

    def _enter(self, state: LinkState) -> None:
        if state == self._state:
            return
        self._state = state
        if state != "connected":
            self._relaying = None
        self.on_status()

    def _learn_relay(self, relaying: bool) -> None:
        if relaying != self._relaying:
            self._relaying = relaying
            self.on_status()


def _stopped(transport: Transport) -> Transport:
    moment = clock.now()
    position = transport.position_at(moment)
    return transport.model_copy(update={"playing": False, "position": position, "at": moment})


def _reason(error: Exception) -> str:
    if isinstance(error, TimeoutError):
        return "답이 없습니다."
    return str(error) or type(error).__name__
