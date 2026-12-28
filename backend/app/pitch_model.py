# Copyright (c) 2026 anyplan75. All rights reserved.
"""Basic Pitch 모델 파일의 위치. 설치 파일에는 넣지 않고 첫 실행 때 받습니다."""

from __future__ import annotations

import os
from pathlib import Path

# spotify/basic-pitch v0.4.0의 nmp.onnx와 설치본 0.4.0의 파일이 같습니다.
PITCH_HASH = "2c3c1d144bfa61ad236e92e169c13535c880469a12a047d4e73451f2c059a0ec"
PITCH_URL = (
    "https://raw.githubusercontent.com/spotify/basic-pitch/v0.4.0/"
    "basic_pitch/saved_models/icassp_2022/nmp.onnx"
)


def downloaded_pitch_model() -> Path:
    folder = Path(os.environ.get("SCOREFORGE_MODEL_DIR", "models"))
    return folder / "basic-pitch" / "nmp.onnx"


def bundled_pitch_model() -> Path | None:
    try:
        import basic_pitch
    except ImportError:
        return None
    path = Path(basic_pitch.__file__).parent / "saved_models" / "icassp_2022" / "nmp.onnx"
    return path if path.is_file() else None


def pitch_model_path() -> Path:
    downloaded = downloaded_pitch_model()
    if downloaded.is_file():
        return downloaded
    bundled = bundled_pitch_model()
    if bundled is not None:
        return bundled
    raise FileNotFoundError("음 찾기 모델이 없습니다. 앱을 다시 켜서 모델을 받아 주세요.")
