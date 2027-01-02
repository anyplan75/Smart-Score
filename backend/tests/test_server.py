# Copyright (c) 2026 anyplan75. All rights reserved.
"""업로드, 작업 큐, 진행률 전송, 접근 제한 시험."""

from __future__ import annotations

import json
import sys
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

import numpy as np
import pytest
import soundfile
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from app.config import Settings
from app.main import create_app
from app.schema import AudioSource, Project, ProjectSummary
from app.storage import ProjectStore

ORIGIN = "http://127.0.0.1:43030"
SOCKET_URL = "ws://127.0.0.1:43000/ws/progress"
FAKE_WORKER = Path(__file__).with_name("fake_worker.py")
FAKE_TRANSCRIBER = Path(__file__).with_name("fake_transcriber.py")


def make_audio(folder: Path, extension: str, seconds: float = 6, channels: int = 2) -> bytes:
    path = folder / f"tone.{extension}"
    time_axis = np.arange(int(seconds * 44_100)) / 44_100
    tone = np.sin(2 * np.pi * 440 * time_axis) * 0.3
    soundfile.write(str(path), np.repeat(tone[:, None], channels, axis=1), 44_100)
    return path.read_bytes()


@contextmanager
def running(
    tmp_path: Path, mode: str = "ok", scores: str = "ok", **overrides: object
) -> Iterator[TestClient]:
    settings = Settings(data_dir=tmp_path / "data", model_dir=tmp_path / "models", **overrides)

    def command(source: Path, device: str) -> list[str]:
        return [sys.executable, str(FAKE_WORKER), str(source), device, mode]

    def transcribe(folder: Path, task: str) -> list[str]:
        return [sys.executable, str(FAKE_TRANSCRIBER), str(folder), scores, task]

    app = create_app(settings, command, transcribe, prepare_models=False)
    with TestClient(app, base_url="http://127.0.0.1:43000") as client:
        yield client


def upload(client: TestClient, name: str, content: bytes):
    return client.post("/api/projects", params={"filename": name}, content=content)


def wait_until_finished(client: TestClient, project_id: str, step: str = "processing") -> dict:
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline:
        project = client.get(f"/api/projects/{project_id}").json()
        if project[step]["status"] in ("completed", "failed"):
            return project
        time.sleep(0.05)
    pytest.fail("작업이 제한 시간 안에 끝나지 않았습니다.")


@pytest.mark.parametrize("extension", ["mp3", "wav", "flac"])
def test_upload_to_completion(tmp_path: Path, extension: str) -> None:
    with running(tmp_path) as client:
        response = upload(client, f"우리 노래.{extension}", make_audio(tmp_path, extension))
        assert response.status_code == 201
        assert response.json()["audio"]["format"] == extension

        project = wait_until_finished(client, response.json()["id"])
        assert project["title"] == "우리 노래"
        assert project["processing"]["status"] == "completed"
        assert [stem["id"] for stem in project["stems"]] == [
            "vocals", "drums", "bass", "guitar", "piano", "other",
        ]  # fmt: skip
        assert project["cue_id"] is None

        stem = client.get(f"/api/projects/{project['id']}/stems/vocals")
        assert stem.status_code == 200
        assert stem.content[:4] == b"RIFF"


@pytest.mark.parametrize(
    ("name", "build", "message"),
    [
        ("곡.ogg", lambda folder: b"OggS", "MP3, WAV, FLAC"),
        ("곡.mp3", lambda folder: b"not audio" * 500, "읽을 수 없습니다"),
        ("곡.flac", lambda folder: make_audio(folder, "wav"), "FLAC 형식이 아닙니다"),
        ("곡.wav", lambda folder: make_audio(folder, "wav", seconds=1), "너무 짧습니다"),
        ("곡.wav", lambda folder: make_audio(folder, "wav", channels=6), "스테레오"),
    ],
)
def test_rejects_wrong_audio(
    tmp_path: Path, name: str, build: Callable[[Path], bytes], message: str
) -> None:
    with running(tmp_path) as client:
        response = upload(client, name, build(tmp_path))
        assert response.status_code == 415
        assert message in response.json()["detail"]
        assert client.get("/api/projects").json() == []
        assert list((tmp_path / "data" / "projects").iterdir()) == []


def test_rejects_too_large_file_even_without_declared_size(tmp_path: Path) -> None:
    with running(tmp_path, max_upload_mb=1) as client:
        assert upload(client, "곡.wav", b"0" * (1024 * 1024 + 1)).status_code == 413

        def chunks() -> Iterator[bytes]:
            for _ in range(20):
                yield b"0" * 100_000

        response = client.post("/api/projects", params={"filename": "곡.wav"}, content=chunks())
        assert response.status_code == 413
        assert list((tmp_path / "data" / "projects").iterdir()) == []


def test_rejects_too_long_audio(tmp_path: Path) -> None:
    with running(tmp_path, max_duration_sec=5) as client:
        response = upload(client, "곡.wav", make_audio(tmp_path, "wav"))
        assert response.status_code == 415
        assert "너무 깁니다" in response.json()["detail"]


def test_file_name_cannot_escape_folder(tmp_path: Path) -> None:
    with running(tmp_path) as client:
        project = upload(client, "../../밖으로.wav", make_audio(tmp_path, "wav")).json()
        assert project["title"] == "밖으로"
        assert project["audio"]["path"] == "source/original.wav"
        assert client.get("/api/projects/..%2F..").status_code == 404


def test_other_sites_are_blocked(tmp_path: Path) -> None:
    with running(tmp_path) as client:
        evil = {"origin": "https://evil.example"}
        assert client.get("/api/projects", headers=evil).status_code == 403
        assert client.get("/api/projects", headers={"host": "evil.example"}).status_code == 400
        allowed = client.get("/api/projects", headers={"origin": ORIGIN})
        assert allowed.headers["access-control-allow-origin"] == ORIGIN
        with (
            pytest.raises(WebSocketDisconnect),
            client.websocket_connect(SOCKET_URL, headers=evil),
        ):
            pass


def test_progress_is_pushed_in_order(tmp_path: Path) -> None:
    with running(tmp_path) as client:
        with client.websocket_connect(SOCKET_URL, headers={"origin": ORIGIN}) as socket:
            upload(client, "곡.wav", make_audio(tmp_path, "wav"))
            states = []
            while not states or states[-1]["status"] != "completed":
                states.append(socket.receive_json()["processing"])
        progress = [state["progress"] for state in states]
        assert progress == sorted(progress)
        assert states[0]["status"] == "queued"
        assert {"separating", "analyzing"} <= {state["status"] for state in states}

        # 나중에 접속해도 현재 상태를 바로 받습니다.
        with client.websocket_connect(SOCKET_URL, headers={"origin": ORIGIN}) as socket:
            assert socket.receive_json()["processing"]["status"] == "completed"


def test_waiting_update_is_not_changed_by_later_work() -> None:
    project = Project(
        id="a",
        title="곡",
        audio=AudioSource(
            path="source/original.wav",
            original_name="곡.wav",
            format="wav",
            duration_sec=6,
            sample_rate=44_100,
            channels=2,
            size_bytes=1,
        ),
    )
    project.processing.status = "analyzing"
    waiting = ProjectSummary.from_project(project)
    project.processing.status = "completed"
    assert waiting.processing.status == "analyzing"


def test_worker_error_is_shown_and_queue_continues(tmp_path: Path) -> None:
    with running(tmp_path, mode="error") as client:
        ids = [upload(client, f"{n}.wav", make_audio(tmp_path, "wav")).json()["id"] for n in "가나"]
        for project_id in ids:
            processing = wait_until_finished(client, project_id)["processing"]
            assert processing["status"] == "failed"
            assert processing["error"] == "박자를 찾지 못했습니다."


def test_gpu_crash_is_retried_on_cpu(tmp_path: Path) -> None:
    with running(tmp_path, mode="crash-on-gpu") as client:
        project_id = upload(client, "곡.wav", make_audio(tmp_path, "wav")).json()["id"]
        processing = wait_until_finished(client, project_id)["processing"]
        assert processing["status"] == "completed"
        assert processing["device"] == "cpu"
        assert processing["fallback_reason"] == "가속 장치 작업이 비정상 종료됨"


def test_repeated_crash_becomes_failure(tmp_path: Path) -> None:
    with running(tmp_path, mode="always-crash") as client:
        project_id = upload(client, "곡.wav", make_audio(tmp_path, "wav")).json()["id"]
        project = wait_until_finished(client, project_id)
        processing = project["processing"]
        assert processing["status"] == "failed"
        assert project["transcription"]["status"] == "none"
        assert "비정상 종료" in processing["error"]


def test_unfinished_work_restarts_with_server(tmp_path: Path) -> None:
    store = ProjectStore(tmp_path / "data" / "projects")
    project = Project(
        id=store.new_id(),
        title="멈춘 곡",
        audio=AudioSource(
            path="source/original.wav",
            original_name="멈춘 곡.wav",
            format="wav",
            duration_sec=6,
            sample_rate=44_100,
            channels=2,
            size_bytes=1,
        ),
    )
    project.processing.status = "separating"
    source = store.folder(project.id) / "source" / "original.wav"
    source.parent.mkdir(parents=True)
    source.write_bytes(make_audio(tmp_path, "wav"))
    store.save(project)
    (store.projects_dir / store.new_id() / "source").mkdir(parents=True)

    with running(tmp_path) as client:
        assert wait_until_finished(client, project.id)["processing"]["status"] == "completed"
        assert len(list(store.projects_dir.iterdir())) == 1


def test_scores_follow_analysis_and_can_be_downloaded(tmp_path: Path) -> None:
    with running(tmp_path) as client:
        project_id = upload(client, "우리 노래.wav", make_audio(tmp_path, "wav")).json()["id"]
        project = wait_until_finished(client, project_id, "transcription")
        assert project["transcription"]["status"] == "completed"
        assert project["performances"][0]["notes"][0]["pitch"] == 60

        files = f"/api/projects/{project_id}/files"
        response = client.get(f"{files}/midi-all")
        assert response.content == b"MThd"
        assert "%EC%9A%B0%EB%A6%AC" in response.headers["content-disposition"]
        # 이유가 있는 파일, 사라진 파일, 목록에 없는 파일
        assert client.get(f"{files}/midi-drums").json()["detail"] == "악기 소리가 없음"
        assert "다시 만들어" in client.get(f"{files}/gp5").json()["detail"]
        assert client.get(f"{files}/..%2Fproject.json").status_code == 404


@pytest.mark.parametrize(
    ("mode", "message"), [("error", "음원 파일이 없습니다"), ("crash", "비정상")]
)
def test_failed_scores_keep_the_mixer(tmp_path: Path, mode: str, message: str) -> None:
    with running(tmp_path, scores=mode) as client:
        project_id = upload(client, "곡.wav", make_audio(tmp_path, "wav")).json()["id"]
        project = wait_until_finished(client, project_id, "transcription")
        assert project["transcription"]["status"] == "failed"
        assert message in project["transcription"]["error"]
        assert project["processing"]["status"] == "completed"
        assert client.get(f"/api/projects/{project_id}/stems/drums").status_code == 200

        again = client.post(f"/api/projects/{project_id}/transcription")
        assert again.status_code == 202
        assert again.json()["transcription"]["status"] == "queued"
        assert client.post(f"/api/projects/{project_id}/transcription").status_code == 409


def test_scores_need_finished_analysis(tmp_path: Path) -> None:
    with running(tmp_path, mode="error") as client:
        project_id = upload(client, "곡.wav", make_audio(tmp_path, "wav")).json()["id"]
        wait_until_finished(client, project_id)
        assert client.post(f"/api/projects/{project_id}/transcription").status_code == 409


def test_song_from_first_version_opens_and_unfinished_scores_restart(tmp_path: Path) -> None:
    with running(tmp_path) as client:
        project_id = upload(client, "곡.wav", make_audio(tmp_path, "wav")).json()["id"]
        wait_until_finished(client, project_id, "transcription")
    path = tmp_path / "data" / "projects" / project_id / "project.json"
    saved = json.loads(path.read_text(encoding="utf-8"))
    old = {
        key: value for key, value in saved.items() if key not in ("performances", "transcription")
    } | {"schema_version": 1, "midi": [], "scores": []}
    path.write_text(json.dumps(old), encoding="utf-8")
    with running(tmp_path) as client:
        assert client.get(f"/api/projects/{project_id}").json()["transcription"]["status"] == "none"

    path.write_text(
        json.dumps(old | {"transcription": {"status": "running", "progress": 40}}), encoding="utf-8"
    )
    with running(tmp_path) as client:
        project = wait_until_finished(client, project_id, "transcription")
        assert project["transcription"]["status"] == "completed"
        assert project["schema_version"] == 4


def test_edits_are_saved_and_files_follow(tmp_path: Path) -> None:
    with running(tmp_path) as client:
        project_id = upload(client, "곡.wav", make_audio(tmp_path, "wav")).json()["id"]
        url = f"/api/projects/{project_id}"
        project = wait_until_finished(client, project_id, "transcription")
        assert project["song_form"][0]["label"] == "Intro"
        edits = project["edits"] | {"transpose": 2}

        saved = client.put(f"{url}/edits", json=edits).json()
        assert saved["edits"]["revision"] == edits["revision"] + 1
        assert saved["performances"][0]["notes"][0]["pitch"] == 62
        assert saved["original"]["performances"][0]["notes"][0]["pitch"] == 60
        # 먼저 저장한 창의 내용을 옛 내용으로 덮어쓰지 못합니다.
        assert client.put(f"{url}/edits", json=edits).status_code == 409
        wrong = saved["edits"] | {"chords": [{"index": 999, "symbol": "C"}]}
        assert "코드가 없습니다" in client.put(f"{url}/edits", json=wrong).json()["detail"]
        assert client.put(f"{url}/edits", json=edits | {"transpose": 7}).status_code == 422

        assert client.post(f"{url}/transcription", params={"task": "files"}).status_code == 202
        done = wait_until_finished(client, project_id, "transcription")
        assert done["transcription"]["revision"] == saved["edits"]["revision"]
        assert done["performances"][0]["notes"][0]["pitch"] == 62

        note_edit = {"stem_id": "piano", "note_id": 1, "deleted": True}
        client.put(f"{url}/edits", json=done["edits"] | {"notes": [note_edit]})
        # 음표를 다시 찾으면 음표를 고친 내용만 지우고 키는 그대로 둡니다.
        client.post(f"{url}/transcription")
        again = wait_until_finished(client, project_id, "transcription")
        assert again["edits"]["notes"] == []
        assert again["performances"][0]["notes"][0]["pitch"] == 62


def test_score_and_sound_requests(tmp_path: Path) -> None:
    with running(tmp_path) as client:
        project_id = upload(client, "곡.wav", make_audio(tmp_path, "wav")).json()["id"]
        wait_until_finished(client, project_id, "transcription")
        url = f"/api/projects/{project_id}"
        score = client.get(f"{url}/score", params={"stem": "piano"}).json()
        assert score["parts"][0]["name"] == "피아노"
        assert client.get(f"{url}/score", params={"stem": "guitar", "capo": 8}).status_code == 422
        wrong = client.get(f"{url}/score", params={"stem": "bass", "tuning": "dadgad"})
        assert "없는 조율" in wrong.json()["detail"]
        silent = client.get(f"{url}/midi-sound/drums")
        assert (silent.status_code, silent.json()["detail"]) == (503, "연주할 음표가 없습니다.")
        assert client.get(f"{url}/stems/vocals", params={"transpose": 9}).status_code == 422
        assert client.get("/api/voice/비밀").status_code == 404
