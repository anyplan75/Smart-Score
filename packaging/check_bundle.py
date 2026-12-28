# Copyright (c) 2026 anyplan75. All rights reserved.
"""설치 묶음에 비밀 파일, 모델 가중치, MuseScore가 없는지 확인합니다."""

from __future__ import annotations

import sys
from pathlib import Path

FORBIDDEN_NAMES = {
    ".env",
    "private.key",
    "keygen.py",
    "nmp.onnx",
    "5c90dfd2.safetensors",
    "model_quantized.onnx",
}
FORBIDDEN_SUFFIXES = (".safetensors", ".p12", ".key", ".th")
FORBIDDEN_PARTS = ("비밀파일", "musescore", "MuseScore")


def problems(root: Path) -> list[str]:
    found: list[str] = []
    for path in root.rglob("*"):
        if not path.is_file():
            continue
        name = path.name
        text = str(path)
        if name in FORBIDDEN_NAMES or name.endswith(FORBIDDEN_SUFFIXES):
            found.append(text)
            continue
        # certifi의 공개 인증서 묶음은 비밀 열쇠가 아닙니다.
        if name.endswith(".pem") and "certifi" not in path.parts:
            found.append(text)
            continue
        if any(part in path.parts or part in text for part in FORBIDDEN_PARTS):
            found.append(text)
    return found


def main() -> None:
    root = Path(sys.argv[1])
    found = problems(root)
    if found:
        print("설치 묶음에 넣으면 안 되는 파일이 있습니다.")
        for item in found[:40]:
            print(item)
        raise SystemExit(1)
    print(f"비밀 파일과 모델 가중치가 없습니다: {root}")


if __name__ == "__main__":
    main()
