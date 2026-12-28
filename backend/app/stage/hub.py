# Copyright (c) 2026 anyplan75. All rights reserved.
"""합주 세션에 붙은 리더 PC와 팀원 화면 사이에서 소식을 주고받습니다."""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Callable, Coroutine
from typing import Annotated, Literal

from fastapi import WebSocket, WebSocketDisconnect
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field, TypeAdapter, ValidationError

from ..schema import Project
from ..smart_cue.link import CueLink
from ..storage import ProjectNotFound, ProjectStore
from . import clock
from .session import (
    HOST,
    Command,
    Message,
    Part,
    Report,
    SessionError,
    StageSession,
    Transport,
)
from .setlist import Setlist, SetlistStore
from .songs import SongCard, card_of

logger = logging.getLogger("scoreforge.stage")

# 이만큼 밀린 화면은 끊습니다. 다시 붙으면 처음부터 지금 상태를 받습니다.
_MAX_PENDING = 200
_JOIN_TIMEOUT_SEC = 5
_MAX_MESSAGE = 4000

CLOSED_BAD_TOKEN = 4401
CLOSED_REPLACED = 4409
CLOSED_SESSION_ENDED = 4410
CLOSED_TOO_SLOW = 4408


class Join(Message):
    type: Literal["join"]
    token: str = Field(max_length=200)
    # 기기마다 만들어 두는 값. 끊겼다 돌아왔을 때 같은 기기인지 알아봅니다.
    key: str = Field(min_length=16, max_length=64)
    part: Part


class Ping(Message):
    type: Literal["ping"]
    id: int


class CommandMessage(Command):
    type: Literal["command"]


class ReportMessage(Report):
    type: Literal["report"]


class PartMessage(Message):
    type: Literal["part"]
    part: Part


class PracticeMessage(Message):
    type: Literal["practice"]
    on: bool


class LeadMessage(Message):
    """want가 참이면 리더를 맡겠다고 묻고, 거짓이면 물러나거나 물은 것을 거둡니다."""

    type: Literal["lead"]
    want: bool


class AnswerMessage(Message):
    type: Literal["answer"]
    member: int
    allowed: bool


class ReclaimMessage(Message):
    type: Literal["reclaim"]


MemberMessage = Annotated[
    Ping | CommandMessage | PartMessage | PracticeMessage | LeadMessage, Field(discriminator="type")
]
HostMessage = Annotated[
    Ping | ReportMessage | AnswerMessage | ReclaimMessage, Field(discriminator="type")
]
_JOIN = TypeAdapter(Join)
_MEMBER_MESSAGES = TypeAdapter(MemberMessage)
_HOST_MESSAGES = TypeAdapter(HostMessage)


class Connection:
    """보내기를 기다리느라 다른 화면이 늦어지지 않게 화면마다 줄을 따로 세웁니다."""

    def __init__(self, socket: WebSocket) -> None:
        self.socket = socket
        self._pending: asyncio.Queue[str | int] = asyncio.Queue()
        self._closing = False

    def send(self, text: str) -> None:
        if self._closing:
            return
        if self._pending.qsize() >= _MAX_PENDING:
            self.close(CLOSED_TOO_SLOW)
            return
        self._pending.put_nowait(text)

    def close(self, code: int) -> None:
        if not self._closing:
            self._closing = True
            self._pending.put_nowait(code)

    async def deliver(self) -> None:
        try:
            while True:
                item = await self._pending.get()
                if isinstance(item, int):
                    await self.socket.close(code=item)
                    return
                await self.socket.send_text(item)
        except (WebSocketDisconnect, RuntimeError):
            # 보내는 도중 끊긴 경우이며, 받는 쪽에서 정리합니다.
            pass


class StageHub:
    def __init__(self, store: ProjectStore, setlists: SetlistStore, cue: CueLink) -> None:
        setlists.migrate()
        self._store = store
        self._setlists = setlists
        self._cue = cue
        cue.on_status = self.announce
        self.session: StageSession | None = None
        self.setlist = setlists.load()
        self.songs: dict[str, SongCard] = {}
        self._host: Connection | None = None
        self._members: dict[int, Connection] = {}
        self._host_state: dict[str, object] = {}
        # 스마트큐의 상태. 리더 PC 화면에만 보냅니다.
        self.cue_status: Callable[[], dict[str, object]] | None = None
        # 지금 리더 PC가 연 곡
        self.current_song: str | None = None
        self._loop: asyncio.AbstractEventLoop | None = None
        self._tasks: set[asyncio.Task[None]] = set()

    # 세션

    async def begin(self) -> StageSession:
        self.session = StageSession(clock.now)
        await self._read_songs()
        return self.session

    def end(self) -> None:
        self.session = None
        for connection in self._members.values():
            connection.close(CLOSED_SESSION_ENDED)
        self._members.clear()
        self.announce()

    def show_host(self, state: dict[str, object]) -> None:
        """리더 PC에만 보이는 정보(입장 주소 등)를 바꿉니다."""
        self._host_state = state
        self.announce()

    def allows(self, song_id: str) -> bool:
        """팀원은 셋리스트에 있거나 지금 연주하는 곡만 볼 수 있습니다."""
        return song_id in self.songs

    # 곡

    async def save_setlist(self, setlist: Setlist) -> Setlist:
        self.setlist = await run_in_threadpool(self._setlists.save, setlist)
        # 곡 파일에 적은 순서를 다시 읽습니다.
        await self._read_songs()
        self.announce()
        return self.setlist

    def song_changed(self, song_id: str) -> None:
        """다른 스레드에서 불러도 됩니다."""
        if self._loop:
            self._loop.call_soon_threadsafe(self._renew_song, song_id)

    def bind_loop(self) -> None:
        self._loop = asyncio.get_running_loop()

    def _renew_song(self, song_id: str) -> None:
        self._cue.song_changed(song_id)
        if self.session and song_id in self.songs:
            self._start(self._refresh_song)

    async def _refresh_song(self) -> None:
        await self._read_songs()
        self.announce()

    async def _read_songs(self) -> None:
        wanted = dict.fromkeys(self.setlist.songs)
        if self.session and self.session.transport.song_id:
            wanted[self.session.transport.song_id] = None
        self.songs = await run_in_threadpool(self._read_cards, list(wanted))

    def _read_cards(self, song_ids: list[str]) -> dict[str, SongCard]:
        cards: dict[str, SongCard] = {}
        for song_id in song_ids:
            try:
                project = self._store.load(song_id)
            except (ProjectNotFound, ValueError):
                continue
            if project.analysis is not None:
                cards[song_id] = card_of(project)
        return cards

    # 접속

    async def serve_host(self, socket: WebSocket, take_over: bool) -> None:
        """리더 PC의 화면. 소리는 한 창에서만 나와야 하므로 세션 중에 연 다른 창은 받지 않습니다."""
        await socket.accept()
        if self._host and self.session and not take_over:
            await _close_quietly(socket, CLOSED_REPLACED)
            return
        connection = Connection(socket)
        if self._host:
            self._host.close(CLOSED_REPLACED)
        self._host = connection

        def leave() -> None:
            if self._host is not connection:
                return
            self._host = None
            self._cue.silence()
            if self.session:
                self.session.host_left()
                self._send_transport()

        await self._read_songs()
        connection.send(self._snapshot(HOST))
        await self._converse(connection, _HOST_MESSAGES, self._on_host_message, leave)

    async def serve_member(self, socket: WebSocket) -> None:
        await socket.accept()
        session = self.session
        try:
            async with asyncio.timeout(_JOIN_TIMEOUT_SEC):
                hello = _JOIN.validate_json((await socket.receive_text())[:_MAX_MESSAGE])
        except (TimeoutError, ValidationError, WebSocketDisconnect):
            hello = None
        if session is None or hello is None or not session.accepts(hello.token):
            await _close_quietly(socket, CLOSED_BAD_TOKEN)
            return
        connection = Connection(socket)
        try:
            member_id = session.join(hello.key, hello.part).id
        except SessionError as error:
            await socket.send_text(_error(str(error)))
            await _close_quietly(socket, CLOSED_TOO_SLOW)
            return
        if old := self._members.get(member_id):
            old.close(CLOSED_REPLACED)
        self._members[member_id] = connection

        def leave() -> None:
            if self._members.get(member_id) is not connection:
                return
            del self._members[member_id]
            session.leave(member_id)
            self.announce()

        async def receive(message: BaseModel) -> None:
            await self._on_member_message(session, member_id, message)

        self.announce()
        await self._converse(connection, _MEMBER_MESSAGES, receive, leave)

    async def _converse(
        self,
        connection: Connection,
        messages: TypeAdapter,
        receive: Callable[[BaseModel], Coroutine[None, None, None]],
        leave: Callable[[], None],
    ) -> None:
        sender = asyncio.create_task(connection.deliver())
        try:
            while True:
                text = await connection.socket.receive_text()
                moment = clock.now()
                try:
                    message = messages.validate_json(text[:_MAX_MESSAGE])
                    if isinstance(message, Ping):
                        connection.send(
                            json.dumps({"type": "pong", "id": message.id, "at": moment})
                        )
                    else:
                        await receive(message)
                except ValidationError:
                    connection.send(_error("알 수 없는 요청입니다."))
                except SessionError as error:
                    connection.send(_error(str(error)))
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            sender.cancel()
            leave()

    async def _on_host_message(self, message: BaseModel) -> None:
        session = self.session
        if isinstance(message, ReportMessage):
            # 스마트 큐는 합주 세션이 없어도 소리를 따라갑니다.
            self._cue.follow(Transport(**message.model_dump(exclude={"type", "answers"})))
            self.current_song = message.song_id
        if session is None:
            return
        if isinstance(message, ReportMessage):
            before = session.transport.song_id
            changed = session.report(Report(**message.model_dump(exclude={"type"})))
            if changed is None:
                return
            if changed.song_id != before:
                await self._read_songs()
                self.announce()
            self._send_transport()
            return
        if isinstance(message, AnswerMessage):
            session.answer_request(message.member, message.allowed)
        elif isinstance(message, ReclaimMessage):
            session.reclaim_lead()
        self.announce()

    async def _on_member_message(
        self, session: StageSession, member_id: int, message: BaseModel
    ) -> None:
        if session is not self.session:
            return
        if isinstance(message, CommandMessage):
            command = Command(**message.model_dump(exclude={"type"}))
            if self._host is None:
                raise SessionError("리더 PC의 화면이 닫혀 있습니다.")
            if command.action == "song" and command.song_id not in self.songs:
                raise SessionError("셋리스트에 없는 곡입니다.")
            session.command(member_id, command)
            self._send_transport()
            self._host.send(
                json.dumps(
                    {
                        "type": "command",
                        "number": session.transport.number,
                        **command.model_dump(),
                    }
                )
            )
            return
        if isinstance(message, PartMessage):
            session.set_part(member_id, message.part)
        elif isinstance(message, PracticeMessage):
            session.set_practicing(member_id, message.on)
        elif isinstance(message, LeadMessage):
            if message.want:
                session.request_lead(member_id)
            else:
                session.cancel_request(member_id)
                session.release_lead(member_id)
        self.announce()

    # 보내기

    def announce(self) -> None:
        """누가 있고 어떤 곡을 연주하는지. 재생 신호와 달리 드물게 바뀝니다."""
        if self._host:
            self._host.send(self._snapshot(HOST))
        for member_id, connection in self._members.items():
            connection.send(self._snapshot(member_id))

    def _send_transport(self) -> None:
        if self.session is None:
            return
        text = json.dumps(
            {"type": "transport", "transport": self.session.transport.model_dump()},
            ensure_ascii=False,
        )
        for connection in self._members.values():
            connection.send(text)

    def _snapshot(self, viewer: int) -> str:
        session = self.session
        body: dict[str, object] = {
            "type": "session",
            "open": session is not None,
            "setlist": self.setlist.songs,
            "songs": {song_id: card.model_dump() for song_id, card in self.songs.items()},
        }
        if viewer == HOST:
            body |= {**self._host_state, "cue": self._cue.status.model_dump()}
            if self.cue_status:
                body["smartcue"] = self.cue_status()
        if session is not None:
            body |= {
                "you": viewer,
                "leader": session.leader,
                "host_connected": self._host is not None,
                "transport": session.transport.model_dump(),
                "members": [
                    item.model_dump()
                    for item in session.members.values()
                    if viewer == HOST or item.id == viewer
                ],
                "requests": [item for item in session.requests if viewer == HOST or item == viewer],
            }
        return json.dumps(body, ensure_ascii=False)

    def switch(self, song_id: str | None, section: str | None) -> str:
        """스마트큐가 곡이나 구간을 바꿉니다. 바꾼 곡의 제목을 돌려줍니다.

        리더 PC의 화면이 실제로 소리를 바꾸고, 팀원 화면은 합주 신호로 따라갑니다.
        세션이 없으면 리더 PC의 화면만 바뀝니다.
        """
        if self._host is None:
            raise SwitchError("리더 PC의 화면이 닫혀 있습니다.")
        if song_id is not None:
            try:
                project = self._store.load(song_id)
            except (ProjectNotFound, ValueError) as error:
                raise SwitchError("곡을 찾을 수 없습니다.") from error
            if project.analysis is None:
                raise SwitchError(f"‘{project.title}’은 아직 분석이 끝나지 않았습니다.")
            command = Command(action="song", song_id=song_id)
            title = project.title
        else:
            song_id = self.current_song
            if song_id is None or section is None:
                raise SwitchError("지금 열린 곡이 없습니다.")
            try:
                project = self._store.load(song_id)
            except (ProjectNotFound, ValueError) as error:
                raise SwitchError("곡을 찾을 수 없습니다.") from error
            found = _section(project, section)
            if found is None:
                raise SwitchError(f"‘{project.title}’에 {section} 구간이 없습니다.")
            name, position = found
            command = Command(action="seek", position=position, jump=name)
            title = project.title
        session = self.session
        number = 0
        if session is not None:
            # 팀원 화면이 리더 PC의 대답을 기다리지 않게, 명령을 먼저 적용합니다.
            try:
                session.command(HOST, command)
            except SessionError as error:
                raise SwitchError(str(error)) from error
            number = session.transport.number
            if command.action == "song":
                self._start(self._read_and_announce)
            self._send_transport()
        self._host.send(
            json.dumps(
                {"type": "command", "number": number, **command.model_dump()},
                ensure_ascii=False,
            )
        )
        return title

    async def _read_and_announce(self) -> None:
        await self._read_songs()
        self.announce()

    def _start(self, work: Callable[[], Coroutine[None, None, None]]) -> None:
        task = asyncio.create_task(work())
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)


class SwitchError(ValueError):
    """곡을 바꾸지 못한 이유"""


def _section(project: Project, wanted: str) -> tuple[str, float] | None:
    """구간 이름으로 화면과 같은 이름과 시작 시각을 찾습니다. 없으면 None입니다.

    화면은 Verse를 V1, V2로, 되풀이되는 다른 구간은 Chorus 1, Chorus 2로 보여 줍니다.
    원래 이름(Chorus)을 보내면 지금 위치 다음의 같은 이름을 찾고, 없으면 첫 번째를 씁니다.
    """
    markers = project.song_form
    counts: dict[str, int] = {}
    for marker in markers:
        counts[marker.label] = counts.get(marker.label, 0) + 1
    seen: dict[str, int] = {}
    named: list[tuple[str, str, float]] = []
    for marker in markers:
        order = seen.get(marker.label, 0) + 1
        seen[marker.label] = order
        if marker.label == "Verse":
            name = f"V{order}"
        elif counts[marker.label] == 1:
            name = marker.label
        else:
            name = f"{marker.label} {order}"
        named.append((name, marker.label, marker.time_sec))
    for name, _, time in named:
        if name == wanted:
            return name, time
    same = [(name, time) for name, label, time in named if label == wanted]
    return same[0] if same else None


def _error(message: str) -> str:
    return json.dumps({"type": "error", "message": message}, ensure_ascii=False)


async def _close_quietly(socket: WebSocket, code: int) -> None:
    try:
        await socket.close(code=code)
    except RuntimeError:
        pass
