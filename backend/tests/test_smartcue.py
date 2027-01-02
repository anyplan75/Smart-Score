# Copyright (c) 2026 anyplan75. All rights reserved.
"""스마트큐 신호: 셋리스트와 큐 아이디, HTTP·웹소켓·OSC로 곡이 바뀌는지."""

from __future__ import annotations

import socket
import time
from pathlib import Path

from pythonosc.udp_client import SimpleUDPClient
from test_server import ORIGIN, make_audio, running, upload, wait_until_finished
from test_stage_server import HOST_SOCKET, until


def free_udp() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def two_songs(client, folder: Path) -> tuple[str, str]:
    first = upload(client, "첫째.wav", make_audio(folder, "wav")).json()["id"]
    second = upload(client, "둘째.wav", make_audio(folder, "wav", seconds=7)).json()["id"]
    wait_until_finished(client, first, "transcription")
    wait_until_finished(client, second, "transcription")
    return first, second


def test_setlist_and_cue_live_in_project(tmp_path: Path) -> None:
    with running(tmp_path, smartcue_osc_port=0) as client:
        first, second = two_songs(client, tmp_path)
        saved = client.put("/api/setlist", json={"songs": [second, first]})
        assert saved.status_code == 200
        assert saved.json()["songs"] == [second, first]
        one = client.get(f"/api/projects/{second}").json()
        two = client.get(f"/api/projects/{first}").json()
        assert one["setlist_order"] == 0 and one["cue_id"] == "SONG_01"
        assert two["setlist_order"] == 1 and two["cue_id"] == "SONG_02"
        changed = client.put(f"/api/projects/{first}/cue", json={"cue_id": "SONG_B"})
        assert changed.status_code == 200 and changed.json()["cue_id"] == "SONG_B"
        clash = client.put(f"/api/projects/{second}/cue", json={"cue_id": "SONG_B"})
        assert clash.status_code == 422


def test_http_next_and_cue_switch_the_leader(tmp_path: Path) -> None:
    port = free_udp()
    with running(tmp_path, smartcue_osc_port=port) as client:
        first, second = two_songs(client, tmp_path)
        client.put("/api/setlist", json={"songs": [first, second]})
        with client.websocket_connect(HOST_SOCKET, headers={"origin": ORIGIN}) as host:
            host.receive_json()
            host.send_json(
                {
                    "type": "report",
                    "song_id": first,
                    "playing": False,
                    "position": 0,
                    "at": 0,
                    "ready": True,
                    "answers": 0,
                }
            )
            answer = client.post("/api/smartcue/trigger", json={"action": "next_song"})
            assert answer.status_code == 200 and answer.json()["song_id"] == second
            command = until(host.receive_json, "command")
            assert command["action"] == "song" and command["song_id"] == second
            host.send_json(
                {
                    "type": "report",
                    "song_id": second,
                    "playing": False,
                    "position": 0,
                    "at": 0,
                    "ready": True,
                    "answers": command["number"],
                }
            )
            cue = client.get(f"/api/projects/{first}").json()["cue_id"]
            loaded = client.post(
                "/api/smartcue/trigger", json={"action": "load_song", "cue_id": cue}
            )
            assert loaded.status_code == 200 and loaded.json()["song_id"] == first
            back = until(host.receive_json, "command", lambda item: item.get("song_id") == first)
            assert back["action"] == "song"


def test_websocket_and_osc_are_received(tmp_path: Path) -> None:
    port = free_udp()
    with running(tmp_path, smartcue_osc_port=port) as client:
        first, second = two_songs(client, tmp_path)
        client.put("/api/setlist", json={"songs": [first, second]})
        with client.websocket_connect(HOST_SOCKET, headers={"origin": ORIGIN}) as host:
            host.receive_json()
            host.send_json(
                {
                    "type": "report",
                    "song_id": first,
                    "playing": False,
                    "position": 0,
                    "at": 0,
                    "ready": True,
                    "answers": 0,
                }
            )
            with client.websocket_connect(
                "ws://127.0.0.1:43000/ws/smartcue", headers={"origin": ORIGIN}
            ) as cue:
                status = cue.receive_json()
                assert status["type"] == "status" and status["osc_on"] is True
                cue.send_json({"action": "load_song", "cue_id": "SONG_02"})
                result = cue.receive_json()
                assert result["type"] == "result" and result["song_id"] == second
            command = until(host.receive_json, "command")
            assert command["song_id"] == second
            host.send_json(
                {
                    "type": "report",
                    "song_id": second,
                    "playing": False,
                    "position": 0,
                    "at": 0,
                    "ready": True,
                    "answers": command["number"],
                }
            )
            SimpleUDPClient("127.0.0.1", port).send_message("/scoreforge/cue/SONG_01", [])
            deadline = time.time() + 3
            back = None
            while time.time() < deadline:
                message = host.receive_json()
                if message.get("type") == "command" and message.get("song_id") == first:
                    back = message
                    break
            assert back is not None and back["action"] == "song"
            log = client.get("/api/smartcue").json()["log"]
            assert any(item["source"] == "OSC" and item["ok"] for item in log)
            assert any(item["source"] == "웹소켓" and item["ok"] for item in log)


def test_busy_osc_port_moves_to_a_free_port() -> None:
    from app.smartcue.osc import OscListener

    holder = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    holder.bind(("127.0.0.1", 0))
    busy = holder.getsockname()[1]
    listener = OscListener(busy, lambda *_: None)
    try:
        listener.start()
        assert listener.running
        assert listener.error is None
        assert listener.port != busy
    finally:
        listener.stop()
        holder.close()


def test_jump_section_uses_song_form(tmp_path: Path) -> None:
    with running(tmp_path, smartcue_osc_port=0) as client:
        first, _ = two_songs(client, tmp_path)
        project = client.get(f"/api/projects/{first}").json()
        label = project["song_form"][0]["label"]
        with client.websocket_connect(HOST_SOCKET, headers={"origin": ORIGIN}) as host:
            host.receive_json()
            host.send_json(
                {
                    "type": "report",
                    "song_id": first,
                    "playing": False,
                    "position": 0,
                    "at": 0,
                    "ready": True,
                    "answers": 0,
                }
            )
            answer = client.post(
                "/api/smartcue/trigger", json={"action": "jump_section", "section": label}
            )
            assert answer.status_code == 200
            command = until(host.receive_json, "command")
            assert command["action"] == "seek" and command["jump"]
