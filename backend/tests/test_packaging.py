# Copyright (c) 2026 anyplan75. All rights reserved.
"""설치 파일용 서버가 화면을 보여 주고, 작업 명령을 같은 실행 파일로 바꾸는지 봅니다."""

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.jobs import transcription_command, worker_command
from app.main import create_app


def test_설치_화면은_같은_서버에서_열린다(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<p>화면</p>", encoding="utf-8")
    team = web / "team"
    team.mkdir()
    (team / "index.html").write_text("<p>합주</p>", encoding="utf-8")
    settings = Settings(
        data_dir=tmp_path / "data",
        model_dir=tmp_path / "models",
        web_dir=web,
    )
    with TestClient(
        create_app(settings, prepare_models=False), base_url="http://127.0.0.1:8710"
    ) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert "화면" in home.text
        member = client.get("/team")
        assert member.status_code == 200
        assert "합주" in member.text
        assert client.get("/team/").status_code == 200
        assert client.get("/api/runtime").status_code == 200


def test_설치_화면_파일은_시스템_mime_없이도_열린다(tmp_path: Path, monkeypatch) -> None:
    def blocked(*_args: object, **_kwargs: object) -> None:
        raise PermissionError(1, "Operation not permitted", "/etc/apache2/mime.types")

    monkeypatch.setattr("starlette.responses.guess_type", blocked)
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text("<p>화면</p>", encoding="utf-8")
    next_dir = web / "_next"
    next_dir.mkdir()
    (next_dir / "app.js").write_text("console.log(1)", encoding="utf-8")
    (next_dir / "app.css").write_text("body{}", encoding="utf-8")
    (web / "icon.svg").write_text("<svg></svg>", encoding="utf-8")
    (web / "index.txt").write_text("화면", encoding="utf-8")
    (web / "LICENSE").write_text("license", encoding="utf-8")
    settings = Settings(
        data_dir=tmp_path / "data",
        model_dir=tmp_path / "models",
        web_dir=web,
    )
    with TestClient(
        create_app(settings, prepare_models=False), base_url="http://127.0.0.1:8710"
    ) as client:
        home = client.get("/")
        assert home.status_code == 200
        assert home.headers["content-type"].startswith("text/html")
        script = client.get("/_next/app.js")
        assert script.status_code == 200
        assert script.headers["content-type"].startswith("text/javascript")
        style = client.get("/_next/app.css")
        assert style.status_code == 200
        assert style.headers["content-type"].startswith("text/css")
        icon = client.get("/icon.svg")
        assert icon.status_code == 200
        assert icon.headers["content-type"].startswith("image/svg+xml")
        text = client.get("/index.txt")
        assert text.status_code == 200
        assert text.headers["content-type"].startswith("text/plain")
        license_file = client.get("/LICENSE")
        assert license_file.status_code == 200
        assert license_file.headers["content-type"].startswith("application/octet-stream")


def test_설치_파일의_이조는_같은_실행_파일을_부른다(monkeypatch) -> None:
    from app.sound.library import _pitch_command

    monkeypatch.setattr("app.sound.library.sys.frozen", True, raising=False)
    monkeypatch.setattr("app.sound.library.sys.executable", "/tmp/scoreforge-backend")
    assert _pitch_command() == ["/tmp/scoreforge-backend", "--pitch"]


def test_개발_작업_명령은_파이썬_모듈이다(tmp_path: Path) -> None:
    command = worker_command(tmp_path / "song.wav", "cpu", "compat")
    assert command[1:3] == ["-m", "app.worker"]
    notes = transcription_command(tmp_path, "notes", "precision")
    assert notes[1:3] == ["-m", "app.transcription_worker"]
