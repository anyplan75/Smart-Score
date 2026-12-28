# Copyright (c) 2026 anyplan75. All rights reserved.
"""분리와 분석이 끝난 곡의 미디와 악보를 만드는 작업 프로세스.

서버가 `python -m app.transcription_worker <곡 폴더>`로 실행합니다. 소식을 보내는 방법은
`app.worker`와 같습니다.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from .storage import load_project
from .worker import Reporter, configure_logging

logger = logging.getLogger("scoreforge.worker")

# 전체 진행률에서 음표 찾기가 끝나는 지점
_NOTES_END = 80


def process(folder: Path, reporter: Reporter) -> None:
    reporter.progress("running", 1, "음표 찾을 준비 중")
    from .export import export_all
    from .transcription import transcribe_stems

    started = time.perf_counter()
    project = load_project(folder)
    project.performances = transcribe_stems(
        folder,
        project.stems,
        lambda ratio, message: reporter.progress("running", 1 + (_NOTES_END - 1) * ratio, message),
    )
    midi, scores = export_all(
        folder,
        project,
        lambda ratio, message: reporter.progress(
            "running", _NOTES_END + (100 - _NOTES_END) * ratio, message
        ),
    )
    reporter.send(
        "transcribed",
        seconds=round(time.perf_counter() - started, 1),
        performances=[item.model_dump(mode="json") for item in project.performances],
        midi=[item.model_dump(mode="json") for item in midi],
        scores=[item.model_dump(mode="json") for item in scores],
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="미디와 악보 만들기")
    parser.add_argument("folder", type=Path, help="곡 폴더")
    arguments = parser.parse_args()

    reporter = Reporter()
    configure_logging()
    try:
        process(arguments.folder, reporter)
    except Exception as error:
        logger.exception("미디와 악보를 만들지 못했습니다.")
        reporter.send("error", message=_explain(error))
        sys.exit(1)


def _explain(error: Exception) -> str:
    if isinstance(error, MemoryError):
        return "메모리가 부족합니다. 다른 앱을 닫고 다시 시도해 주세요."
    if isinstance(error, FileNotFoundError):
        return "분리한 음원 파일이 없습니다. 곡을 다시 올려 주세요."
    if isinstance(error, OSError):
        return "파일을 읽거나 쓰지 못했습니다. 저장 공간을 확인해 주세요."
    return f"미디와 악보를 만들지 못했습니다. ({type(error).__name__})"


if __name__ == "__main__":
    main()
