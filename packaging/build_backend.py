# Copyright (c) 2026 anyplan75. All rights reserved.
"""분석 서버를 설치 파일에 넣을 폴더로 만듭니다.

사용: backend/.venv/bin/python packaging/build_backend.py
결과: release/backend/scoreforge-backend/
모델 가중치, 비밀 파일, keygen.py는 넣지 않습니다.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = ROOT / "packaging" / "scoreforge-backend.spec"
DIST = ROOT / "release" / "backend"
WORK = ROOT / "release" / "pyinstaller"


def main() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    if WORK.exists():
        shutil.rmtree(WORK)
    DIST.mkdir(parents=True)
    command = [
        sys.executable,
        "-m",
        "PyInstaller",
        "--noconfirm",
        "--clean",
        "--distpath",
        str(DIST),
        "--workpath",
        str(WORK),
        str(SPEC),
    ]
    subprocess.run(command, check=True, cwd=ROOT)
    built = DIST / "scoreforge-backend" / "scoreforge-backend"
    if sys.platform == "win32":
        built = built.with_suffix(".exe")
    if not built.is_file():
        raise SystemExit("분석 서버 실행 파일을 만들지 못했습니다.")
    print(f"분석 서버를 만들었습니다: {built}")


if __name__ == "__main__":
    main()
