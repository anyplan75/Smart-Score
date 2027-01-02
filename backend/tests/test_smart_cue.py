# Copyright (c) 2026 anyplan75. All rights reserved.
"""스마트 큐 연결 시험: 같은 박의 시각이 맞는지, 허브가 없거나 끊겨도 스코어가 멈추지 않는지."""

from __future__ import annotations

import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from cue_hub import CueHub, product
from fastapi.testclient import TestClient
from test_server import ORIGIN, make_audio, running, upload, wait_until_finished

from app.schema import Project
from app.smart_cue import link
from app.smart_cue.clock import HubClock
from app.smart_cue.messages import SongMap
from app.stage import clock
from app.stage.session import Loop, Transport

HOST_SOCKET = "ws://127.0.0.1:43000/ws/stage"
# 시각을 맞출 때 남는 오차. 허브가 천분의 일 초 단위로 답하므로 그만큼은 생깁니다.
CLOSE_MS = 4


class Score:
    """소리가 나는 리더 PC의 화면"""

    def __init__(self, client: TestClient, socket, song_id: str) -> None:
        self.client = client
        self.socket = socket
        self.song_id = song_id
        self.cue: dict = {}

    def report(self, **change: object) -> float:
        """소리의 위치를 알리고, 곡의 0초가 울린 세션 시각을 돌려줍니다."""
        body = {
            "type": "report", "song_id": self.song_id, "playing": True, "position": 0.0,
            "at": clock.now(), "ready": True, **change,
        }  # fmt: skip
        self.socket.send_json(body)
        return body["at"] - body["position"]

    def connect(self, address: str, enabled: bool = True):
        return self.client.put("/api/smart-cue", json={"enabled": enabled, "address": address})

    def set_bpm(self, bpm: float) -> None:
        project = self.client.get(f"/api/projects/{self.song_id}").json()
        edits = {**project["edits"], "bpm": bpm, "first_beat_sec": 0.25}
        saved = self.client.put(f"/api/projects/{self.song_id}/edits", json=edits)
        assert saved.status_code == 200, saved.text

    def until(self, **expected: object) -> None:
        """리더 PC의 화면에 보이는 연결 상태를 기다립니다."""
        while not self.cue or any(self.cue[key] != value for key, value in expected.items()):
            message = self.socket.receive_json()
            self.cue = message.get("cue", self.cue)


@pytest.fixture
def hub() -> Iterator[CueHub]:
    hub = CueHub()
    hub.start()
    yield hub
    hub.stop()


@contextmanager
def playing(tmp_path: Path) -> Iterator[Score]:
    with running(tmp_path) as client:
        song_id = upload(client, "노래.wav", make_audio(tmp_path, "wav")).json()["id"]
        wait_until_finished(client, song_id, "transcription")
        with client.websocket_connect(HOST_SOCKET, headers={"origin": ORIGIN}) as socket:
            score = Score(client, socket, song_id)
            score.set_bpm(100)
            yield score


@pytest.fixture
def score(tmp_path: Path) -> Iterator[Score]:
    with playing(tmp_path) as score:
        yield score


def hub_ms(hub: CueHub, moment: float) -> float:
    """세션 시각을 허브가 실제로 보는 시각으로 바꿉니다."""
    return (moment - clock.now() + time.time() + hub.ahead) * 1000


def test_clock_uses_the_quickest_answer_and_follows_a_jump() -> None:
    hub = HubClock()
    assert not hub.ready
    # 돌아오는 길만 느린 답은 그 절반만큼 틀립니다.
    hub.add(10.0, 1_000_010_002.0, 10.1)
    assert hub.offset == pytest.approx(1_000_000 - 0.0475, abs=1e-6)
    hub.add(11.0, 1_000_011_001.0, 11.002)
    assert hub.hub_ms(20.0) == pytest.approx(1_000_020_000.5, abs=0.01)
    hub.add(12.0, 1_000_012_050.0, 12.1)
    assert hub.hub_ms(20.0) == pytest.approx(1_000_020_000.5, abs=0.01)
    hub.add(13.0, 1_000_018_001.0, 13.002)
    assert hub.hub_ms(20.0) == pytest.approx(1_000_025_000.5, abs=0.01)


def test_state_tells_bar_beat_tempo_and_meter(score: Score) -> None:
    body = score.client.get(f"/api/projects/{score.song_id}").json()
    body["beats"] = [
        {"time_sec": 1 + index * 0.5, "position": index % 4 + 1} for index in range(8)
    ] + [{"time_sec": 5 + index * 0.25, "position": index % 3 + 1} for index in range(6)]
    body["meters"] = [
        {"time_sec": 1, "numerator": 4, "denominator": 4},
        {"time_sec": 5, "numerator": 3, "denominator": 4},
    ]
    body["tempo_map"] = [{"time_sec": 1, "bpm": 120}, {"time_sec": 5, "bpm": 240}]
    song = SongMap(Project.model_validate(body))

    def at(position: float, **change: object) -> dict:
        transport = Transport(song_id=score.song_id, position=position, at=100.0, **change)
        return song.state(transport, 100.0)[0]

    assert [at(0.5)[key] for key in ("bar", "beat", "bpm")] == [0, None, body["analysis"]["bpm"]]
    assert [at(1)[key] for key in ("bar", "beat", "bpm")] == [1, 1, 120]
    assert [at(3.4)[key] for key in ("bar", "beat")] == [2, 1]
    later = at(5.8)
    assert [later[key] for key in ("bar", "beat", "bpm")] == [4, 1, 240]
    assert later["meter"] == {"numerator": 3, "denominator": 4}

    moving = Transport(playing=True, position=2.0, at=100.0, loop=Loop(start=1.0, end=3.0))
    assert song.state(moving, 101.5)[0]["positionSec"] == 1.5
    # 소리가 아직 시작하지 않았으면 시작할 때를 기준으로 알립니다.
    state, moment = song.state(moving, 99.95)
    assert (state["positionSec"], moment) == (2.0, 100.0)


def test_products_know_when_every_beat_sounds(score: Score, hub: CueHub) -> None:
    with product(hub) as light:
        assert score.connect(hub.address).status_code == 204
        score.until(state="connected")
        assert hub.parts[hub.of("REGISTER")[-1]["clientId"]] == "SCORE"

        # 합주 세션을 열지 않아도 알립니다.
        zero = score.report(position=1.0, at=clock.now() + 0.06)
        light.wait(lambda state: state["playing"])
        assert [beat["timeSec"] for beat in light.map["beats"][:3]] == [0.25, 0.85, 1.45]
        for beat in light.map["beats"]:
            expected = hub_ms(hub, zero + beat["timeSec"])
            assert light.hub_ms_of(beat["timeSec"]) == pytest.approx(expected, abs=CLOSE_MS)
        score.until(relaying=True)

        zero = score.report(position=4.0, loop={"start": 3.0, "end": 5.0})
        state = light.wait(lambda state: state["loop"])
        assert state["loop"] == {"startSec": 3.0, "endSec": 5.0}
        assert light.hub_ms_of(4.5) == pytest.approx(hub_ms(hub, zero + 4.5), abs=CLOSE_MS)

        score.report(playing=False, position=2.25)
        assert light.wait(lambda state: not state["playing"])["positionSec"] == 2.25

        # 늦게 들어온 제품도 허브가 가지고 있던 소식으로 바로 맞춥니다.
        with product(hub) as late:
            assert late.wait(lambda _: True, timeout=1)["positionSec"] == 2.25


def test_playing_state_is_repeated_and_stops_when_the_page_closes(
    score: Score, hub: CueHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link, "_REPEAT_SEC", 0.2)
    with product(hub) as light:
        score.connect(hub.address)
        zero = score.report()
        first = light.wait(lambda state: state["playing"])
        later = light.wait(lambda state: state["positionSec"] > first["positionSec"] + 0.3)
        assert later["hubTimeMs"] > first["hubTimeMs"]
        assert light.hub_ms_of(5.0) == pytest.approx(hub_ms(hub, zero + 5.0), abs=CLOSE_MS)
        score.socket.close()
        assert light.wait(lambda state: not state["playing"])["positionSec"] > 0.3


def test_edited_beats_arrive_before_the_next_state(score: Score, hub: CueHub) -> None:
    with product(hub) as light:
        score.connect(hub.address)
        score.report()
        before = light.wait(lambda state: state["playing"])
        assert (before["bpm"], len(light.map["beats"])) == (100, 10)
        score.set_bpm(150)
        after = light.wait(lambda state: state["mapVersion"] > before["mapVersion"])
        assert (after["bpm"], len(light.map["beats"])) == (150, 15)


def test_score_goes_on_without_the_hub_and_catches_up(score: Score, hub: CueHub) -> None:
    score.connect(hub.address)
    zero = score.report()
    score.until(relaying=True)
    hub.stop()
    score.until(state="lost", relaying=None)

    # 허브가 없는 동안에도 합주 세션과 재생 신호는 그대로입니다.
    assert score.client.get(f"/api/projects/{score.song_id}").status_code == 200
    zero = score.report(position=3.0)
    score.socket.send_json({"type": "ping", "id": 7})
    while (answer := score.socket.receive_json())["type"] != "pong":
        pass
    assert answer["id"] == 7

    hub.start()
    score.until(relaying=True)
    with product(hub) as light:
        light.wait(lambda state: state["playing"])
        assert light.hub_ms_of(5.0) == pytest.approx(hub_ms(hub, zero + 5.0), abs=CLOSE_MS)


def test_hub_clock_jump_is_corrected(score: Score, hub: CueHub) -> None:
    with product(hub) as light:
        score.connect(hub.address)
        zero = score.report()
        old = light.wait(lambda state: state["playing"])
        hub.ahead -= 30
        light.wait(lambda state: state["hubTimeMs"] < old["hubTimeMs"])
        assert light.hub_ms_of(5.0) == pytest.approx(hub_ms(hub, zero + 5.0), abs=CLOSE_MS)


def test_todays_hub_refuses_songs_and_is_not_asked_again(
    score: Score, hub: CueHub, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link, "_REPEAT_SEC", 0.05)
    hub.relays = False
    score.connect(hub.address)
    score.report()
    score.until(state="connected", relaying=False)
    count = len(hub.of("SONG_STATE"))
    score.report(position=2.0)
    time.sleep(0.3)
    assert len(hub.of("SONG_STATE")) == count


def test_go_and_panic_are_acknowledged_without_touching_playback(score: Score, hub: CueHub) -> None:
    score.connect(hub.address)
    score.report()
    score.until(relaying=True)
    for message, cue_id in (
        ({"type": "GO", "msgId": "go_1", "cue": {"id": "cue_1", "part": "ALL"}}, "cue_1"),
        ({"type": "PANIC", "msgId": "pan_1"}, "__panic__"),
    ):
        hub.broadcast({"sentAt": hub.now_ms(), **message})
        deadline = time.monotonic() + 0.5
        while not (found := [m for m in hub.of("ACK") if m["refMsgId"] == message["msgId"]]):
            assert time.monotonic() < deadline, "0.5초 안에 받았다고 답해야 합니다."
            time.sleep(0.01)
        assert found[0]["cueId"] == cue_id and found[0]["ok"] is True
    assert hub.of("SONG_STATE")[-1]["playing"]


@pytest.mark.parametrize("silent", [True, False])
def test_silent_or_missing_hub_is_reported_as_lost(
    score: Score, hub: CueHub, silent: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(link, "_SILENCE_SEC", 0.3)
    hub.answers = False
    score.connect(hub.address if silent else "127.0.0.1:1")
    score.until(state="lost")


def test_leaving_the_hub_stops_the_products_but_not_the_score(score: Score, hub: CueHub) -> None:
    with product(hub) as light:
        score.connect(hub.address)
        score.report()
        light.wait(lambda state: state["playing"])
        score.connect(hub.address, enabled=False)
        light.wait(lambda state: not state["playing"])
        score.until(state="off", enabled=False)
        # 다시 이으면 그동안에도 이어진 소리의 위치를 알립니다.
        score.connect(hub.address)
        assert light.wait(lambda state: state["playing"])["positionSec"] > 0


def test_address_is_checked_and_remembered(tmp_path: Path, hub: CueHub) -> None:
    with playing(tmp_path) as score:
        for address in ("", "ws://a", "a b", "a/ws", "a:0", "a:70000", "@evil"):
            assert "허브 주소" in score.connect(address).json()["detail"], address
        assert not hub.heard
        score.connect("localhost", enabled=False)
        score.until(address="localhost:43600")
        score.connect(hub.address)
        score.until(state="connected")
    with running(tmp_path):
        deadline = time.monotonic() + 5
        while len(hub.of("REGISTER")) < 2 and time.monotonic() < deadline:
            time.sleep(0.02)
    first, second = hub.of("REGISTER")
    assert first["clientId"] == second["clientId"]
