# Copyright (c) 2026 anyplan75. All rights reserved.
"""설치 파일의 시작점. 서버를 켜거나, 분리 작업과 악보 작업을 따로 실행합니다."""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _support_dir() -> Path:
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "ScoreForge AI"
    if sys.platform == "win32":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        return base / "ScoreForge AI"
    return Path.home() / ".local" / "share" / "ScoreForge AI"


def prepare_environment() -> None:
    """설치 파일은 앱 묶음 안에 쓰지 않고, 사용자 폴더에 곡과 모델을 둡니다."""
    if not getattr(sys, "frozen", False):
        return
    support = _support_dir()
    os.environ.setdefault("SCOREFORGE_DATA_DIR", str(support / "data"))
    os.environ.setdefault("SCOREFORGE_MODEL_DIR", str(support / "models"))
    os.environ.setdefault("SCOREFORGE_SECRET_DIR", str(support / "비밀파일"))
    Path(os.environ["SCOREFORGE_DATA_DIR"]).mkdir(parents=True, exist_ok=True)
    Path(os.environ["SCOREFORGE_MODEL_DIR"]).mkdir(parents=True, exist_ok=True)


def main() -> None:
    prepare_environment()
    if sys.argv[1:2] == ["--worker"]:
        sys.argv = [sys.argv[0], *sys.argv[2:]]
        from app.worker import main as worker_main

        worker_main()
        return
    if sys.argv[1:2] == ["--transcription"]:
        sys.argv = [sys.argv[0], *sys.argv[2:]]
        from app.transcription_worker import main as transcription_main

        transcription_main()
        return
    if sys.argv[1:2] == ["--pitch"]:
        sys.argv = [sys.argv[0], *sys.argv[2:]]
        from app.sound.pitch import main as pitch_main

        pitch_main()
        return
    from app.__main__ import main as server_main

    server_main()


if __name__ == "__main__":
    main()
