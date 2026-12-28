# Copyright (c) 2026 anyplan75. All rights reserved.
"""이 앱이 쓰는 도구와 모델의 출처·라이선스.

설치본의 라이선스 파일과 공식 배포 페이지에서 확인한 내용만 적습니다.
확인하지 못한 항목은 모른다고 적습니다.
"""

from __future__ import annotations

NOTICE = (
    "이 앱은 교회 찬양팀을 위한 비영리 목적 전용입니다. "
    "유료로 팔지 않습니다. madmom 분석 모델은 비상업 조건입니다."
)

# name, source, license, note
ITEMS: tuple[tuple[str, str, str, str], ...] = (
    (
        "Demucs 코드",
        "https://github.com/adefossez/demucs",
        "MIT",
        "설치된 demucs 4.1.0의 라이선스 표시",
    ),
    (
        "Demucs htdemucs_6s 모델",
        "https://huggingface.co/adefossez/HTDemucs-6s",
        "모름",
        "공식 배포 페이지와 API에 라이선스 표시가 없습니다",
    ),
    ("madmom 코드", "https://github.com/CPJKU/madmom", "BSD", "설치된 패키지의 라이선스 표시"),
    (
        "madmom 분석 모델",
        "https://github.com/CPJKU/madmom",
        "CC BY-NC-SA 4.0",
        "설치된 madmom/models/LICENSE에서 확인",
    ),
    (
        "Basic Pitch 코드와 모델",
        "https://github.com/spotify/basic-pitch",
        "Apache-2.0",
        "설치본 LICENSE 파일. 설치 파일에는 모델을 넣지 않고, 없으면 v0.4.0의 nmp.onnx를 받습니다",
    ),
    ("librosa", "https://librosa.org", "ISC", "설치된 패키지의 라이선스 표시"),
    ("resampy", "https://github.com/bmcfee/resampy", "ISC", "설치된 패키지의 라이선스 표시"),
    ("soundfile", "https://github.com/bastibe/python-soundfile", "BSD-3-Clause", "설치된 패키지"),
    ("onnxruntime", "https://onnxruntime.ai", "MIT", "설치된 패키지"),
    ("pretty_midi", "https://github.com/craffel/pretty-midi", "MIT", "설치된 패키지"),
    ("mir_eval", "https://github.com/mir-evaluation/mir_eval", "MIT", "설치된 패키지"),
    ("mido", "https://mido.readthedocs.io", "MIT", "설치된 패키지"),
    ("music21", "https://github.com/cuthbertLab/music21", "BSD-3-Clause", "설치된 패키지"),
    (
        "PyGuitarPro",
        "https://github.com/Perlence/PyGuitarPro",
        "LGPL-3.0-only",
        "설치된 패키지. 이 부분을 바꿔 쓸 수 있어야 합니다",
    ),
    (
        "MuseScore 4",
        "이 컴퓨터에 따로 설치한 프로그램",
        "모름",
        "앱 묶음에서 라이선스 파일을 찾지 못했습니다. PDF를 만들 때만 실행합니다",
    ),
    (
        "MS Basic 악기 소리",
        "MuseScore 설치 폴더 또는 MuseScore GitHub",
        "모름",
        "같은 폴더의 안내 파일은 MuseScore_General.sf2의 MIT만 적고, MS Basic.sf3의 라이선스는 적지 않았습니다",
    ),
    ("alphaTab", "https://alphatab.net", "MPL-2.0", "설치된 패키지의 LICENSE"),
    ("Bravura 악보 글꼴", "alphaTab에 들어 있는 글꼴", "SIL OFL 1.1", "Bravura-OFL.txt"),
    ("python-stretch", "https://github.com/gregogiudici/python-stretch", "MIT", "설치본 LICENSE"),
    ("tinysoundfont", "tinysoundfont 0.3.7 설치본", "MIT", "설치본 LICENSE와 분류"),
    (
        "Kokoro 음성 모델",
        "https://huggingface.co/onnx-community/Kokoro-82M-v1.0-ONNX",
        "Apache-2.0",
        "공식 배포 API의 license 표시. 원본은 hexgrad/Kokoro-82M",
    ),
    ("uqr", "https://github.com/unjs/uqr", "MIT", "설치된 패키지"),
    (
        "cryptography",
        "https://github.com/pyca/cryptography",
        "Apache-2.0 OR BSD-3-Clause",
        "설치된 패키지",
    ),
    (
        "PyTorch",
        "https://pytorch.org",
        "Apache-2.0 외 여러 라이선스",
        "설치된 torch의 License-Expression",
    ),
    ("FastAPI", "https://github.com/fastapi/fastapi", "MIT", "설치된 패키지"),
    ("Uvicorn", "https://github.com/Kludex/uvicorn", "BSD-3-Clause", "설치된 패키지"),
    (
        "websockets",
        "https://github.com/python-websockets/websockets",
        "BSD-3-Clause",
        "설치된 패키지",
    ),
    (
        "python-osc",
        "https://github.com/attwad/python-osc",
        "퍼블릭 도메인",
        "설치된 패키지의 License 문구",
    ),
    (
        "huggingface_hub",
        "https://github.com/huggingface/huggingface_hub",
        "Apache-2.0",
        "설치된 패키지",
    ),
    ("httpx", "https://github.com/encode/httpx", "BSD-3-Clause", "설치된 패키지"),
    ("NumPy", "https://numpy.org", "BSD-3-Clause 외", "설치된 패키지의 License-Expression"),
    ("SciPy", "https://scipy.org", "BSD", "설치된 패키지의 분류"),
    ("Next.js", "https://nextjs.org", "MIT", "설치된 패키지"),
    ("React", "https://react.dev", "MIT", "설치된 패키지"),
    ("Electron", "https://www.electronjs.org", "MIT", "설치된 electron 39.2.7의 package.json"),
    (
        "PyInstaller 부트로더",
        "https://pyinstaller.org",
        "GPL-2.0-or-later, 배포 예외 있음",
        "설치된 PyInstaller 6.22.3의 라이선스 문구. 설치 파일을 만드는 데 쓰며, 예외는 만든 프로그램을 배포할 수 있게 합니다",
    ),
)


def catalog() -> dict[str, object]:
    return {
        "notice": NOTICE,
        "items": [
            {"name": name, "source": source, "license": license_name, "note": note}
            for name, source, license_name, note in ITEMS
        ],
    }
