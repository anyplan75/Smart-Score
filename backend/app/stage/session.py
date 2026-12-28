# Copyright (c) 2026 anyplan75. All rights reserved.
"""합주 세션 하나의 상태와 규칙. 누가 리더인지, 지금 어디를 연주하는지를 정합니다.

소리는 리더 PC에서만 나옵니다. 재생, 이동, 곡 바꾸기는 지금 리더의 신호만 받고, 리더 PC는 소리가
실제로 시작한 때를 다시 알려 줍니다(report). 전달만 하는 일은 server.py가 맡습니다.
"""

from __future__ import annotations

import secrets
from collections.abc import Callable
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..schema import StemId

Part = StemId | Literal["all"]
# 리더 PC의 번호. 팀원은 1부터입니다.
HOST = 0
_MAX_MEMBERS = 40


class Message(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Loop(Message):
    start: float = Field(ge=0)
    end: float = Field(gt=0)


class Transport(Message):
    """세션 시계가 at일 때 곡의 position이 울립니다. 멈춰 있으면 position에 서 있습니다."""

    song_id: str | None = None
    playing: bool = False
    position: float = Field(default=0.0, ge=0)
    at: float = 0.0
    loop: Loop | None = None
    # 구간 버튼으로 옮겼을 때 팀원 화면에 잠깐 보여 줄 구간 이름
    jump: str | None = Field(default=None, max_length=40)
    # 리더 PC가 이 곡의 소리를 다 불러왔는지
    ready: bool = False
    # 바뀔 때마다 1씩 늘어납니다.
    number: int = 0

    def position_at(self, moment: float) -> float:
        if not self.playing:
            return self.position
        position = self.position + max(0.0, moment - self.at)
        if self.loop and position >= self.loop.end:
            length = self.loop.end - self.loop.start
            position = self.loop.start + (position - self.loop.start) % length
        return position


class Command(Message):
    """리더가 누른 것. 리더가 다른 기기에 있으면 리더 PC가 이대로 소리를 움직입니다."""

    action: Literal["play", "pause", "seek", "song"]
    position: float | None = Field(default=None, ge=0)
    song_id: str | None = None
    jump: str | None = Field(default=None, max_length=40)


class Report(Message):
    """리더 PC의 소리가 실제로 움직인 결과"""

    song_id: str
    playing: bool
    position: float = Field(ge=0)
    at: float
    loop: Loop | None = None
    jump: str | None = Field(default=None, max_length=40)
    ready: bool
    # 리더 PC가 마지막으로 따른 명령의 번호(Transport.number)
    answers: int = 0


class Member(BaseModel):
    id: int
    part: Part
    connected: bool = True
    practicing: bool = False


class SessionError(ValueError):
    """화면에 그대로 보여 줄 한국어 이유"""


class StageSession:
    def __init__(self, now: Callable[[], float]) -> None:
        self._now = now
        self.token = secrets.token_urlsafe(16)
        self.transport = Transport(at=now())
        self.leader = HOST
        self.members: dict[int, Member] = {}
        self.requests: list[int] = []
        self._keys: dict[str, int] = {}
        self._last_command = 0

    def accepts(self, token: object) -> bool:
        return isinstance(token, str) and secrets.compare_digest(
            token.encode(), self.token.encode()
        )

    # 팀원

    def join(self, key: str, part: Part) -> Member:
        """key는 기기마다 다른 비밀 값이라, 끊겼다 돌아온 기기가 자기 자리를 되찾습니다."""
        member = self.members.get(self._keys.get(key, -1))
        if member is None:
            if len(self.members) >= _MAX_MEMBERS:
                self._forget_absent()
            if len(self.members) >= _MAX_MEMBERS:
                raise SessionError("더 들어올 수 없습니다. 접속한 기기가 너무 많습니다.")
            member = Member(id=max(self.members, default=HOST) + 1, part=part)
            self.members[member.id] = member
            self._keys[key] = member.id
        member.part = part
        member.connected = True
        return member

    def leave(self, member_id: int) -> None:
        member = self.members.get(member_id)
        if member is None:
            return
        member.connected = False
        self._drop_request(member_id)

    def set_part(self, member_id: int, part: Part) -> None:
        self.members[member_id].part = part

    def set_practicing(self, member_id: int, practicing: bool) -> None:
        self.members[member_id].practicing = practicing

    # 리더

    def request_lead(self, member_id: int) -> None:
        if member_id != self.leader and member_id not in self.requests:
            self.requests.append(member_id)

    def cancel_request(self, member_id: int) -> None:
        self._drop_request(member_id)

    def answer_request(self, member_id: int, allowed: bool) -> None:
        """리더 PC에서만 부릅니다."""
        if member_id not in self.requests:
            raise SessionError("이미 처리했거나 나간 팀원입니다.")
        self._drop_request(member_id)
        if allowed:
            self.leader = member_id

    def release_lead(self, member_id: int) -> None:
        if self.leader == member_id:
            self.leader = HOST

    def reclaim_lead(self) -> None:
        self.leader = HOST

    # 재생

    def command(self, sender: int, command: Command) -> Transport:
        """리더의 명령을 바로 적용합니다. 리더 PC의 대답을 기다리지 않아 팀원 화면이 빨리 바뀝니다."""
        if sender != self.leader:
            raise SessionError("리더만 할 수 있습니다.")
        moment = self._now()
        current = self.transport
        change: dict[str, object] = {"position": current.position_at(moment), "jump": None}
        if command.position is not None:
            change["position"] = command.position
        if command.action == "seek":
            if command.position is None:
                raise SessionError("옮길 위치가 없습니다.")
            change["jump"] = command.jump
            if current.loop and not (current.loop.start <= command.position < current.loop.end):
                change["loop"] = None
        elif command.action == "song":
            if command.song_id is None:
                raise SessionError("바꿀 곡이 없습니다.")
            change |= {
                "song_id": command.song_id,
                "playing": False,
                "position": 0.0,
                "loop": None,
                "ready": False,
            }
        else:
            if command.action == "play" and not current.ready:
                raise SessionError("리더 PC에서 곡의 소리를 준비하고 있습니다.")
            change["playing"] = command.action == "play"
        self._last_command = self._set(at=moment, **change).number
        return self.transport

    def report(self, report: Report) -> Transport | None:
        """소리가 실제로 시작한 때에 맞춥니다. 더 새 명령이 가는 중이면 옛 위치이므로 버립니다."""
        if report.answers < self._last_command:
            return None
        return self._set(**report.model_dump(exclude={"answers"}))

    def host_left(self) -> Transport:
        """소리가 나오던 화면이 닫히면 팀원 화면도 그 자리에 멈춥니다."""
        moment = self._now()
        return self._set(
            playing=False,
            position=self.transport.position_at(moment),
            at=moment,
            jump=None,
            ready=False,
        )

    def _set(self, **change: object) -> Transport:
        values = {**dict(self.transport), **change, "number": self.transport.number + 1}
        self.transport = Transport.model_validate(values)
        return self.transport

    def _drop_request(self, member_id: int) -> None:
        if member_id in self.requests:
            self.requests.remove(member_id)

    def _forget_absent(self) -> None:
        for member_id in [item.id for item in self.members.values() if not item.connected]:
            if member_id == self.leader:
                continue
            del self.members[member_id]
        self._keys = {key: item for key, item in self._keys.items() if item in self.members}
