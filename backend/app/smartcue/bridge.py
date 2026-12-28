# Copyright (c) 2026 anyplan75. All rights reserved.
"""스마트큐 신호를 곡 전환으로 바꿉니다.

세 길(웹소켓, HTTP, OSC)이 모두 여기를 지납니다. 곡을 실제로 바꾸는 일은 리더 PC의 화면이
하고, 팀원 화면은 합주 신호로 따라갑니다. 받은 신호는 최근 기록에 남깁니다.
"""

from __future__ import annotations

import asyncio
import logging
from collections import deque
from collections.abc import Callable
from datetime import datetime
from typing import Literal

from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from ..schema import Project
from ..storage import ProjectNotFound, ProjectStore
from .osc import OscListener

logger = logging.getLogger("scoreforge.smartcue")

Source = Literal["웹소켓", "HTTP", "OSC"]
_LOG_LIMIT = 40
# 구간 이름은 화면의 구간 단추와 같은 이름(Chorus, V1, Chorus 2)이거나 원래 이름입니다.
_SECTION = r"^[^\x00-\x1f]{1,40}$"


class TriggerError(ValueError):
    """화면에 그대로 보여 줄 한국어 이유"""


class Trigger(BaseModel):
    action: Literal["load_song", "next_song", "jump_section"]
    cue_id: str | None = Field(default=None, max_length=32)
    section: str | None = Field(default=None, pattern=_SECTION)


class LogLine(BaseModel):
    at: str
    source: Source
    text: str
    ok: bool


class CueStatus(BaseModel):
    """리더 화면의 상태등과 기록창이 읽는 값"""

    osc_port: int
    # OSC를 받고 있으면 참. 번호가 0이면 꺼 둔 것입니다.
    osc_on: bool
    osc_error: str | None = None
    sockets: int = 0
    log: list[LogLine] = Field(default_factory=list)


class SmartCue:
    def __init__(self, store: ProjectStore, osc_port: int) -> None:
        self._store = store
        self._osc = OscListener(osc_port, self._from_osc)
        self._log: deque[LogLine] = deque(maxlen=_LOG_LIMIT)
        self._sockets = 0
        # 리더 PC에 곡 전환을 맡기는 곳. 서버가 켜질 때 연결합니다.
        self.switch: Callable[[str | None, str | None], str] | None = None
        self.on_status: Callable[[], None] | None = None
        # 지금 리더 PC가 연 곡을 알려 주는 곳
        self.current: Callable[[], str | None] | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        # 리더 PC가 마지막으로 알린 곡

    @property
    def status(self) -> CueStatus:
        return CueStatus(
            osc_port=self._osc.port,
            osc_on=self._osc.running,
            osc_error=self._osc.error,
            sockets=self._sockets,
            log=list(self._log),
        )

    def start(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._osc.start()

    def stop(self) -> None:
        self._osc.stop()

    def socket_changed(self, delta: int) -> None:
        self._sockets = max(0, self._sockets + delta)
        self._announce()

    async def trigger(self, request: Trigger, source: Source) -> dict[str, object]:
        """신호를 실행하고 결과를 돌려줍니다. 실패하면 TriggerError를 냅니다."""
        try:
            song_id, section = await run_in_threadpool(self._resolve, request)
            if self.switch is None:
                raise TriggerError("서버가 아직 준비되지 않았습니다.")
            title = self.switch(song_id, section)
        except TriggerError as error:
            self._remember(source, str(error), ok=False)
            raise
        text = f"{title} · {section}" if section else title
        self._remember(source, text, ok=True)
        return {"ok": True, "song_id": song_id, "section": section, "title": title}

    def _resolve(self, request: Trigger) -> tuple[str | None, str | None]:
        if request.action == "jump_section":
            if not request.section:
                raise TriggerError("옮길 구간 이름이 없습니다.")
            return None, request.section
        if request.action == "load_song":
            if not request.cue_id:
                raise TriggerError("곡의 큐 아이디가 없습니다.")
            found = self._song_of(request.cue_id)
            if found is None:
                raise TriggerError(f"큐 아이디 {request.cue_id}인 곡이 없습니다.")
            return found, None
        # next_song: 지금 곡 다음의 셋리스트 곡. 지금 곡이 셋리스트에 없으면 첫 곡입니다.
        order = sorted(
            (p for p in self._store.list() if p.setlist_order is not None),
            key=lambda p: p.setlist_order or 0,
        )
        if not order:
            raise TriggerError("셋리스트가 비어 있습니다.")
        current = self.current() if self.current else None
        index = next((i for i, p in enumerate(order) if p.id == current), -1)
        following = order[index + 1] if index + 1 < len(order) else None
        if index >= 0 and following is None:
            raise TriggerError("셋리스트의 마지막 곡입니다.")
        chosen = following or order[0]
        if chosen.analysis is None:
            raise TriggerError(f"‘{chosen.title}’은 아직 분석이 끝나지 않았습니다.")
        return chosen.id, None

    def _song_of(self, cue_id: str) -> str | None:
        for project in self._store.list():
            if project.cue_id == cue_id:
                if project.analysis is None:
                    raise TriggerError(f"‘{project.title}’은 아직 분석이 끝나지 않았습니다.")
                return project.id
        return None

    def project(self, song_id: str) -> Project:
        try:
            return self._store.load(song_id)
        except (ProjectNotFound, ValueError) as error:
            raise TriggerError("곡을 찾을 수 없습니다.") from error

    def _from_osc(self, address: str, args: list[object]) -> None:
        """OSC 스레드에서 불립니다. 실행은 서버의 고리로 넘깁니다."""
        request = _osc_request(address, args)
        loop = self._loop
        if request is None or loop is None or loop.is_closed():
            return
        asyncio.run_coroutine_threadsafe(self._osc_trigger(request), loop)

    async def _osc_trigger(self, request: Trigger) -> None:
        try:
            await self.trigger(request, "OSC")
        except TriggerError:
            # 이유는 기록에 남겼습니다.
            pass

    def _remember(self, source: Source, text: str, ok: bool) -> None:
        self._log.appendleft(
            LogLine(at=datetime.now().strftime("%H:%M:%S"), source=source, text=text, ok=ok)
        )
        logger.info("스마트큐 %s: %s", source, text)
        self._announce()

    def _announce(self) -> None:
        if self.on_status:
            self.on_status()


def _osc_request(address: str, args: list[object]) -> Trigger | None:
    """OSC 주소를 신호로 바꿉니다. 모르는 주소는 버립니다."""
    if address == "/scoreforge/song/next":
        return Trigger(action="next_song")
    if address.startswith("/scoreforge/cue/"):
        cue = address.removeprefix("/scoreforge/cue/")
        return Trigger(action="load_song", cue_id=cue) if cue else None
    if address.startswith("/scoreforge/section/"):
        name = address.removeprefix("/scoreforge/section/")
        if not name and args and isinstance(args[0], str):
            name = args[0]
        return Trigger(action="jump_section", section=name) if name else None
    return None
