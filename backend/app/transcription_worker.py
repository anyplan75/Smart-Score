# Copyright (c) 2026 anyplan75. All rights reserved.
"""분리와 분석이 끝난 곡의 미디와 악보를 만드는 작업 프로세스.

서버가 `python -m app.transcription_worker <곡 폴더> --task notes`로 실행합니다. 소식을 보내는
방법은 `app.worker`와 같습니다.
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from pathlib import Path

from .edits import apply_edits, original_of
from .schema import Project
from .storage import load_project
from .worker import Reporter, configure_logging

logger = logging.getLogger("scoreforge.worker")

# 전체 진행률에서 음표 찾기와 구간 찾기가 끝나는 지점
_NOTES_END, _FORM_END = 75, 80


def process(folder: Path, task: str, reporter: Reporter) -> None:
    started = time.perf_counter()
    project = load_project(folder)
    original = original_of(project)
    export_start = 0
    if task == "notes":
        reporter.progress("running", 1, "음표 찾을 준비 중")
        from .transcription.stems import transcribe_stems

        original.performances = transcribe_stems(
            folder,
            project.stems,
            lambda ratio, message: reporter.progress(
                "running", 1 + (_NOTES_END - 1) * ratio, message
            ),
        )
        export_start = _FORM_END
    if task == "notes" or not original.song_form:
        reporter.progress("running", _NOTES_END if task == "notes" else 1, "곡 구간 찾는 중")
        original.song_form = _song_form(folder, project)
    apply_edits(project, original, project.edits)

    from .export import export_all

    midi, scores = export_all(
        folder,
        project,
        lambda ratio, message: reporter.progress(
            "running", export_start + (100 - export_start) * ratio, message
        ),
    )
    reporter.send(
        "transcribed",
        seconds=round(time.perf_counter() - started, 1),
        revision=project.edits.revision,
        performances=[item.model_dump(mode="json") for item in original.performances]
        if task == "notes"
        else None,
        song_form=[item.model_dump(mode="json") for item in original.song_form],
        midi=[item.model_dump(mode="json") for item in midi],
        scores=[item.model_dump(mode="json") for item in scores],
    )


def _song_form(folder: Path, project: Project) -> list:
    from .song_form import estimate_song_form

    try:
        return estimate_song_form(
            folder,
            project.audio.path,
            project.stems,
            original_of(project).beats,
            project.audio.duration_sec,
        )
    except Exception:
        # 구간은 화면에서 직접 넣을 수 있으므로 미디와 악보까지 잃지 않게 합니다.
        logger.exception("곡 구간을 찾지 못했습니다.")
        return []


def main() -> None:
    parser = argparse.ArgumentParser(description="미디와 악보 만들기")
    parser.add_argument("folder", type=Path, help="곡 폴더")
    parser.add_argument(
        "--task", choices=("notes", "files"), default="notes", help="음표부터 또는 파일만"
    )
    parser.add_argument(
        "--mode", choices=("precision", "compat"), default="precision", help="처리 모드"
    )
    arguments = parser.parse_args()

    reporter = Reporter()
    configure_logging()
    import os

    os.environ["SCOREFORGE_MODE"] = arguments.mode
    from .runtime import apply_thread_limit

    apply_thread_limit(arguments.mode)
    try:
        process(arguments.folder, arguments.task, reporter)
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
    return "미디와 악보를 만들지 못했습니다. 다시 만들어 주세요."


if __name__ == "__main__":
    main()
