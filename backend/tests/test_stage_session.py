# Copyright (c) 2026 anyplan75. All rights reserved.
"""합주 세션의 규칙 시험: 리더 넘기기, 재생 신호, 자리 되찾기."""

from __future__ import annotations

import pytest

from app.stage.session import HOST, Command, Loop, Report, SessionError, StageSession, Transport

SONG = "a" * 32
OTHER = "b" * 32


class FakeClock:
    def __init__(self) -> None:
        self.time = 100.0

    def __call__(self) -> float:
        return self.time


@pytest.fixture
def clock() -> FakeClock:
    return FakeClock()


@pytest.fixture
def session(clock: FakeClock) -> StageSession:
    return StageSession(clock)


def report(position: float, at: float, playing: bool = True, **more: object) -> Report:
    values = {"song_id": SONG, "ready": True, **more}
    return Report(playing=playing, position=position, at=at, **values)


def test_token_is_checked(session: StageSession, clock: FakeClock) -> None:
    assert session.accepts(session.token)
    for wrong in ("", session.token[:-1], session.token + "a", "한글", None, 7):
        assert not session.accepts(wrong)
    assert StageSession(clock).token != session.token


def test_position_follows_the_clock_and_the_loop() -> None:
    transport = Transport(song_id=SONG, playing=True, position=10, at=100)
    assert transport.position_at(99) == 10
    assert transport.position_at(103.5) == 13.5
    looping = transport.model_copy(update={"loop": Loop(start=8, end=12)})
    assert looping.position_at(101) == 11
    assert looping.position_at(107) == pytest.approx(9)


def test_only_the_leader_commands(session: StageSession) -> None:
    session.report(report(0, 100, playing=False))
    member = session.join("k" * 32, "guitar").id
    with pytest.raises(SessionError):
        session.command(member, Command(action="seek", position=5))
    session.request_lead(member)
    assert session.leader == HOST
    session.answer_request(member, allowed=True)
    assert (
        session.command(member, Command(action="seek", position=5, jump="Chorus")).jump == "Chorus"
    )
    session.reclaim_lead()
    with pytest.raises(SessionError):
        session.command(member, Command(action="play"))


def test_refused_or_cancelled_requests_change_nothing(session: StageSession) -> None:
    first, second = session.join("1" * 32, "bass").id, session.join("2" * 32, "bass").id
    session.request_lead(first)
    session.request_lead(first)
    session.request_lead(second)
    assert session.requests == [first, second]
    session.answer_request(first, allowed=False)
    session.cancel_request(second)
    assert (session.leader, session.requests) == (HOST, [])
    with pytest.raises(SessionError):
        session.answer_request(second, allowed=True)


def test_play_waits_for_the_sound(session: StageSession) -> None:
    session.report(report(0, 100, playing=False, ready=False))
    leader = session.join("1" * 32, "piano").id
    session.request_lead(leader)
    session.answer_request(leader, allowed=True)
    with pytest.raises(SessionError):
        session.command(leader, Command(action="play"))
    session.report(report(0, 100, playing=False))
    assert session.command(leader, Command(action="play")).playing
    changed = session.command(leader, Command(action="song", song_id=OTHER))
    assert (changed.song_id, changed.playing, changed.position, changed.ready) == (
        OTHER,
        False,
        0,
        False,
    )


def test_late_report_does_not_undo_a_newer_command(session: StageSession) -> None:
    session.report(report(0, 100))
    leader = session.join("1" * 32, "piano").id
    session.request_lead(leader)
    session.answer_request(leader, allowed=True)
    first = session.command(leader, Command(action="seek", position=30)).number
    second = session.command(leader, Command(action="seek", position=60)).number
    assert session.report(report(30, 100.06, answers=first)) is None
    assert session.transport.position == 60
    assert session.report(report(60, 100.06, answers=second)) is not None


def test_seek_outside_the_loop_ends_it(session: StageSession) -> None:
    session.report(report(9, 100, loop=Loop(start=8, end=12)))
    leader = session.join("1" * 32, "piano").id
    session.request_lead(leader)
    session.answer_request(leader, allowed=True)
    assert session.command(leader, Command(action="seek", position=10)).loop is not None
    assert session.command(leader, Command(action="seek", position=30)).loop is None


def test_closed_host_page_stops_everyone_in_place(session: StageSession, clock: FakeClock) -> None:
    session.report(report(20, 100))
    clock.time = 103
    stopped = session.host_left()
    assert (stopped.playing, stopped.position, stopped.ready) == (False, 23, False)


def test_returning_device_keeps_its_seat(session: StageSession) -> None:
    first = session.join("1" * 32, "guitar")
    session.request_lead(first.id)
    session.answer_request(first.id, allowed=True)
    session.leave(first.id)
    assert not session.members[first.id].connected
    again = session.join("1" * 32, "bass")
    assert (again.id, again.part, again.connected, session.leader) == (
        first.id,
        "bass",
        True,
        first.id,
    )
    assert session.join("2" * 32, "bass").id != first.id


def test_absent_members_make_room(session: StageSession) -> None:
    for number in range(40):
        session.join(f"{number:032}", "bass")
    with pytest.raises(SessionError):
        session.join("x" * 32, "bass")
    session.leave(3)
    assert session.join("x" * 32, "bass").id == 41
    assert 3 not in session.members
