# Copyright (c) 2026 anyplan75. All rights reserved.
"""곡 하나를 분리하고 분석하는 작업 프로세스.

서버가 `python -m app.worker <음원> --device auto`로 실행합니다. 진행 소식은 표준 출력에
JSON 한 줄씩 보내고, 로그는 표준 오류로 보냅니다.
"""

from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from pathlib import Path
from typing import Any

from .config import DEVICE_CHOICES, Settings
from .device import DEVICE_NAMES

logger = logging.getLogger("scoreforge.worker")

# 전체 진행률에서 분리가 끝나는 지점
_SEPARATION_START, _SEPARATION_END = 5, 75


class Reporter:
    """라이브러리가 출력하는 글자와 섞이지 않게 표준 출력을 따로 잡아 둡니다."""

    def __init__(self) -> None:
        self._stream = os.fdopen(os.dup(sys.stdout.fileno()), "w", encoding="utf-8")
        os.dup2(sys.stderr.fileno(), sys.stdout.fileno())

    def send(self, kind: str, **values: Any) -> None:
        self._stream.write(json.dumps({"type": kind, **values}, ensure_ascii=False) + "\n")
        self._stream.flush()

    def progress(self, status: str, progress: float, message: str) -> None:
        self.send("progress", status=status, progress=int(progress), message=message)


def configure_logging() -> None:
    # 외부 라이브러리의 영어 로그는 경고부터만 남깁니다.
    logging.basicConfig(
        level=logging.WARNING, stream=sys.stderr, format="%(asctime)s [%(levelname)s] %(message)s"
    )
    logging.getLogger("scoreforge").setLevel(logging.INFO)


def process(source: Path, device: str, reporter: Reporter, mode: str = "precision") -> None:
    reporter.progress("separating", 1, "분리 모델 준비 중")
    # 무거운 라이브러리는 첫 진행률을 보낸 뒤에 불러옵니다.
    from .separation import separate

    current_device = DEVICE_NAMES["cpu"]

    def on_device(name: str, reason: str | None) -> None:
        nonlocal current_device
        current_device = DEVICE_NAMES[name]
        logger.info("음원 분리 장치: %s%s", current_device, f" ({reason})" if reason else "")
        reporter.send("device", device=name, fallback_reason=reason)
        on_separation(0.0)

    def on_separation(ratio: float) -> None:
        span = _SEPARATION_END - _SEPARATION_START
        reporter.progress(
            "separating", _SEPARATION_START + span * ratio, f"음원 분리 중 ({current_device})"
        )

    started = time.perf_counter()
    song_folder = source.parent.parent
    outcome = separate(source, song_folder / "stems", device, on_separation, on_device, mode)
    reporter.send(
        "separated",
        seconds=round(time.perf_counter() - started, 1),
        stems=[stem.model_dump() for stem in outcome.result],
    )

    from .analysis import analyze

    def on_analysis(ratio: float, message: str) -> None:
        reporter.progress("analyzing", _SEPARATION_END + (100 - _SEPARATION_END) * ratio, message)

    started = time.perf_counter()
    result = analyze(source, on_analysis)
    reporter.send(
        "analyzed",
        seconds=round(time.perf_counter() - started, 1),
        analysis=result.analysis.model_dump(),
        tempo_map=[item.model_dump() for item in result.tempo_map],
        beats=[item.model_dump() for item in result.beats],
        chords=[item.model_dump() for item in result.chords],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="음원 분리와 분석")
    parser.add_argument("source", type=Path, help="음원 파일")
    parser.add_argument("--device", choices=DEVICE_CHOICES, default="auto", help="사용할 장치")
    parser.add_argument(
        "--mode", choices=("precision", "compat"), default="precision", help="처리 모드"
    )
    arguments = parser.parse_args()

    reporter = Reporter()
    configure_logging()
    os.environ["SCOREFORGE_MODE"] = arguments.mode
    from .runtime import apply_thread_limit

    apply_thread_limit(arguments.mode)

    # 모델 파일은 프로젝트 안에만 내려받습니다.
    model_dir = str(Settings().model_dir)
    os.environ["HF_HOME"] = model_dir
    os.environ["TORCH_HOME"] = model_dir
    os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
    os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"
    os.environ["HF_HUB_VERBOSITY"] = "error"

    try:
        device = "cpu" if arguments.mode == "compat" else arguments.device
        process(arguments.source, device, reporter, arguments.mode)
    except Exception as error:
        logger.exception("작업에 실패했습니다.")
        reporter.send("error", message=_explain(error))
        sys.exit(1)


def _explain(error: Exception) -> str:
    # 분석 모듈을 불러오기 전에 실패했을 수도 있어 클래스 이름으로 구분합니다.
    if type(error).__name__ == "AnalysisFailed":
        return str(error)
    if isinstance(error, MemoryError):
        return "메모리가 부족합니다. 다른 앱을 닫고 다시 올려 주세요."
    if isinstance(error, OSError):
        return "파일을 읽거나 쓰지 못했습니다. 저장 공간과 인터넷 연결을 확인해 주세요."
    return "음원을 처리하지 못했습니다. 곡을 다시 올려 주세요."


if __name__ == "__main__":
    main()
