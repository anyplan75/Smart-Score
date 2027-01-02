# Copyright (c) 2026 anyplan75. All rights reserved.
"""팀원용 서버 시험: 세션을 연 동안에만 열리고, 볼 수만 있고, 재생 신호가 모두에게 가는지."""

from __future__ import annotations

import json
import logging
import ssl
import subprocess
import threading
from collections.abc import Iterator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
from test_server import ORIGIN, make_audio, running, upload, wait_until_finished
from websockets.exceptions import ConnectionClosed
from websockets.sync.client import ClientConnection, connect

from app.stage.certificate import prepare_certificates
from app.stage.network import is_lan

HOST_SOCKET = "ws://127.0.0.1:43000/ws/stage"


def free_port() -> int:
    """HTTPS가 바로 다음 번호를 쓰므로 두 번호가 모두 비어 있는 곳을 찾습니다."""
    import socket

    while True:
        with socket.socket() as first, socket.socket() as second:
            first.bind(("127.0.0.1", 0))
            port = first.getsockname()[1]
            try:
                second.bind(("127.0.0.1", port + 1))
            except (OSError, OverflowError):
                continue
            return port


class FakePages(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        body = f"화면 {self.path}".encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("X-Internal", "1")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: object) -> None:
        pass


class Stage:
    """리더 PC의 화면과 팀원의 접속을 함께 흉내 냅니다."""

    def __init__(self, client: TestClient, port: int, song_id: str) -> None:
        self.client = client
        self.port = port
        self.song_id = song_id
        self.url = f"http://127.0.0.1:{port}"

    @contextmanager
    def member(
        self, token: str, key: str = "1" * 32, part: str = "guitar"
    ) -> Iterator[ClientConnection]:
        with connect(f"ws://127.0.0.1:{self.port}/stage/ws", origin=self.url) as socket:
            socket.send(json.dumps({"type": "join", "token": token, "key": key, "part": part}))
            yield socket


@pytest.fixture
def stage(tmp_path: Path) -> Iterator[Stage]:
    pages = ThreadingHTTPServer(("127.0.0.1", 0), FakePages)
    threading.Thread(target=pages.serve_forever, daemon=True).start()
    port = free_port()
    options = {
        "stage_host": "127.0.0.1",
        "stage_port": port,
        "web_url": f"http://127.0.0.1:{pages.server_port}",
        "secret_dir": tmp_path / "secrets",
    }
    with running(tmp_path, **options) as client:
        song_id = upload(client, "노래.wav", make_audio(tmp_path, "wav")).json()["id"]
        wait_until_finished(client, song_id, "transcription")
        yield Stage(client, port, song_id)
    pages.shutdown()


@contextmanager
def host_page(stage: Stage) -> Iterator[object]:
    with stage.client.websocket_connect(HOST_SOCKET, headers={"origin": ORIGIN}) as socket:
        assert socket.receive_json()["type"] == "session"
        yield socket


def until(receive, kind: str, matches=lambda _: True) -> dict:
    for _ in range(30):
        message = receive()
        if message["type"] == kind and matches(message):
            return message
    pytest.fail(f"{kind} 소식이 오지 않았습니다.")


def hear(socket: ClientConnection):
    return lambda: json.loads(socket.recv(timeout=5))


def open_session(stage: Stage, host, secure: bool = False) -> str:
    response = stage.client.post("/api/stage/open", params={"secure": secure})
    assert response.status_code == 204
    state = until(host.receive_json, "session", lambda item: item.get("addresses"))
    address = state["addresses"][0]
    assert address.startswith(f"{stage.url}/team#")
    return address.split("#")[1]


def report(stage: Stage, **change: object) -> dict:
    return {
        "type": "report", "song_id": stage.song_id, "playing": False, "position": 0,
        "at": 0, "ready": True, **change,
    }  # fmt: skip


def test_door_is_open_only_during_a_session(stage: Stage) -> None:
    with pytest.raises(httpx.ConnectError):
        httpx.get(f"{stage.url}/team")
    with host_page(stage) as host:
        token = open_session(stage, host)
        assert httpx.get(f"{stage.url}/team").text == "화면 /team"
        with stage.member(token) as member:
            until(hear(member), "session")
            assert stage.client.post("/api/stage/close").status_code == 204
            with pytest.raises(ConnectionClosed) as closed:
                while True:
                    member.recv(timeout=5)
        until(host.receive_json, "session", lambda item: not item["open"])
        assert closed.value.rcvd.code == 4410
        with pytest.raises(httpx.ConnectError):
            httpx.get(f"{stage.url}/team")
        # 다시 열면 앞의 주소로는 들어올 수 없습니다.
        assert open_session(stage, host) != token
        with stage.member(token) as old, pytest.raises(ConnectionClosed) as refused:
            old.recv(timeout=5)
        assert refused.value.rcvd.code == 4401


def test_members_can_only_look(stage: Stage) -> None:
    with host_page(stage) as host:
        token = open_session(stage, host)
        host.send_json(report(stage))
        until(host.receive_json, "session", lambda item: stage.song_id in item["songs"])
        song = f"/stage/songs/{stage.song_id}"
        with httpx.Client(base_url=stage.url, headers={"X-Stage-Token": token}) as member:
            body = member.get(song).json()
            assert body["beats"] and body["parts"]
            assert not {"stems", "edits", "original", "audio"} & set(body)
            assert member.get(f"{song}/score", params={"stem": "guitar"}).json()["bars"]
            assert member.get(f"{song}/sound").content[:4] == b"fLaC"

            project = f"/api/projects/{stage.song_id}"
            for path in (
                "/api/projects", project, f"{project}/stems/vocals", f"{project}/files/score-pdf",
                "/api/voice/one", "/", "/docs", "/openapi.json", "/team/../", "/_next/image",
                "/%5fnext/data/x.json",
            ):  # fmt: skip
                assert member.get(path).status_code == 404, path
            for method in ("POST", "PUT", "PATCH", "DELETE"):
                for path in ("/api/projects", f"{project}/edits", "/api/stage/close", song):
                    assert member.request(method, path).status_code == 405, (method, path)
            assert member.get("/stage/songs/" + "0" * 32).status_code == 404

        for headers in ({}, {"X-Stage-Token": token[:-1]}):
            assert httpx.get(stage.url + song, headers=headers).status_code == 401
        page = httpx.get(f"{stage.url}/team")
        assert page.headers["referrer-policy"] == "no-referrer"
        assert "x-internal" not in page.headers
        strange = {"Host": f"evil.example:{stage.port}"}
        assert httpx.get(f"{stage.url}/team", headers=strange).status_code == 400
        assert (
            httpx.get(stage.url + song, headers={"X-Stage-Token": token, "Origin": "http://evil"})
        ).status_code == 403


def test_leader_signals_reach_every_member(stage: Stage) -> None:
    with host_page(stage) as host:
        token = open_session(stage, host)
        host.send_json(report(stage))
        with stage.member(token) as guitar, stage.member(token, "2" * 32, "bass") as bass:
            you = until(hear(guitar), "session")["you"]
            until(hear(bass), "session")

            host.send_json(report(stage, playing=True, position=2.0, at=123.5, jump="Chorus"))
            for member in (guitar, bass):
                heard = until(hear(member), "transport", lambda item: item["transport"]["playing"])
                assert heard["transport"]["position"] == 2.0
                assert heard["transport"]["jump"] == "Chorus"

            guitar.send(json.dumps({"type": "command", "action": "pause"}))
            assert "리더" in until(hear(guitar), "error")["message"]

            guitar.send(json.dumps({"type": "lead", "want": True}))
            until(host.receive_json, "session", lambda item: item.get("requests") == [you])
            host.send_json({"type": "answer", "member": you, "allowed": True})
            until(hear(guitar), "session", lambda item: item["leader"] == you)
            guitar.send(json.dumps({"type": "command", "action": "seek", "position": 4.0}))
            order = until(host.receive_json, "command")
            assert (order["action"], order["position"]) == ("seek", 4.0)
            until(hear(bass), "transport", lambda item: item["transport"]["position"] == 4.0)

            bass.send(json.dumps({"type": "practice", "on": True}))
            until(
                host.receive_json,
                "session",
                lambda item: any(member["practicing"] for member in item["members"]),
            )

        # 끊긴 기기가 같은 값으로 돌아오면 자리와 지금 위치를 바로 받습니다.
        with stage.member(token) as guitar:
            state = until(hear(guitar), "session")
            assert (state["you"], state["leader"]) == (you, you)
            assert state["transport"]["position"] == 4.0
            assert [member["id"] for member in state["members"]] == [you]


def test_editing_tells_members_to_reload(stage: Stage) -> None:
    with host_page(stage) as host:
        token = open_session(stage, host)
        host.send_json(report(stage))
        with stage.member(token) as member:
            before = until(hear(member), "session", lambda item: stage.song_id in item["songs"])
            edits = stage.client.get(f"/api/projects/{stage.song_id}").json()["edits"]
            edits["transpose"] = 2
            saved = stage.client.put(f"/api/projects/{stage.song_id}/edits", json=edits)
            assert saved.status_code == 200
            old = before["songs"][stage.song_id]["version"]
            until(hear(member), "session", lambda i: i["songs"][stage.song_id]["version"] != old)


def test_setlist_is_kept_and_shared(stage: Stage) -> None:
    with host_page(stage) as host:
        saved = stage.client.put("/api/setlist", json={"songs": [stage.song_id, "0" * 32]})
        assert saved.status_code == 200
        # 없는 곡은 순서에 남지 않습니다. 순서는 곡 파일에 적힙니다.
        assert saved.json()["songs"] == [stage.song_id]
        state = until(host.receive_json, "session", lambda item: item["setlist"] == [stage.song_id])
        assert state["setlist"] == [stage.song_id]
        project = stage.client.get(f"/api/projects/{stage.song_id}").json()
        assert project["setlist_order"] == 0 and project["cue_id"] == "SONG_01"
        assert list(state["songs"]) == [stage.song_id]
    with host_page(stage) as host:
        open_session(stage, host)


def test_another_window_does_not_interrupt_a_session(stage: Stage) -> None:
    headers = {"origin": ORIGIN}
    with host_page(stage) as first:
        open_session(stage, first)
        with stage.client.websocket_connect(HOST_SOCKET, headers=headers) as second:
            with pytest.raises(WebSocketDisconnect) as refused:
                second.receive_json()
            assert refused.value.code == 4409
        taking = f"{HOST_SOCKET}?take_over=true"
        with stage.client.websocket_connect(taking, headers=headers) as second:
            assert second.receive_json()["open"]
            with pytest.raises(WebSocketDisconnect) as closed:
                while True:
                    first.receive_json()
            assert closed.value.code == 4409


def test_other_sites_cannot_control_the_session(stage: Stage) -> None:
    with (
        pytest.raises(WebSocketDisconnect),
        stage.client.websocket_connect(HOST_SOCKET, headers={"origin": "http://evil.example"}),
    ):
        pass
    refused = stage.client.post("/api/stage/open", headers={"origin": "http://evil.example"})
    assert refused.status_code == 403


def test_secret_value_is_never_logged(stage: Stage, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    with host_page(stage) as host:
        token = open_session(stage, host)
        with stage.member(token) as member:
            until(hear(member), "session")
        httpx.get(f"{stage.url}/stage/songs/{stage.song_id}", headers={"X-Stage-Token": token})
        ours = [item for item in caplog.records if item.name.startswith(("scoreforge", "uvicorn"))]
        assert ours
        assert not any(token in item.getMessage() for item in ours)


def test_busy_port_is_explained(stage: Stage) -> None:
    import socket

    with socket.socket() as busy:
        busy.bind(("127.0.0.1", stage.port))
        busy.listen()
        response = stage.client.post("/api/stage/open")
        assert response.status_code == 503
        assert str(stage.port) in response.json()["detail"]
    assert stage.client.post("/api/stage/open").status_code == 204


def test_https_uses_our_own_authority(stage: Stage, tmp_path: Path) -> None:
    with host_page(stage) as host:
        token = open_session(stage, host, secure=True)
        authority = httpx.get(f"{stage.url}/stage/ca.crt").content
        trusted = ssl.create_default_context(cadata=authority.decode())
        secure = f"https://127.0.0.1:{stage.port + 1}"
        assert httpx.get(f"{secure}/team", verify=trusted).status_code == 200
        with pytest.raises(httpx.ConnectError):
            httpx.get(f"{secure}/team")
        with connect(
            f"wss://127.0.0.1:{stage.port + 1}/stage/ws", origin=secure, ssl=trusted
        ) as member:
            member.send(
                json.dumps({"type": "join", "token": token, "key": "1" * 32, "part": "all"})
            )
            until(hear(member), "session")


def test_certificates_are_private_and_reused(tmp_path: Path) -> None:
    files = prepare_certificates(tmp_path / "https", "192.168.0.7")
    before = (files.authority.read_bytes(), files.server.read_bytes())
    for key in (tmp_path / "https" / "ca.key", files.server_key):
        assert key.stat().st_mode & 0o077 == 0
    prepare_certificates(tmp_path / "https", "192.168.0.7")
    assert (files.authority.read_bytes(), files.server.read_bytes()) == before
    prepare_certificates(tmp_path / "https", "10.0.0.5")
    assert files.authority.read_bytes() == before[0]
    assert files.server.read_bytes() != before[1]


def test_private_keys_are_ignored_by_git() -> None:
    root = Path(__file__).parents[2]
    for name in ("ca.key", "ca.crt", "server.key", "server.crt"):
        path = root / "비밀파일" / "https" / name
        done = subprocess.run(["git", "check-ignore", "-q", str(path)], cwd=root, check=False)
        assert done.returncode == 0, name


def test_only_home_network_addresses_are_used() -> None:
    assert all(map(is_lan, ("192.168.10.106", "10.1.2.3", "172.20.1.1")))
    assert not any(map(is_lan, ("100.64.1.1", "8.8.8.8", "127.0.0.1", "169.254.1.1")))
