# Copyright (c) 2026 anyplan75. All rights reserved.
"""연주 내용을 미디와 악보 파일로 내보냅니다."""

from __future__ import annotations

import logging
import shutil
import tempfile
from collections.abc import Callable
from pathlib import Path

from ..schema import (
    STEM_NAMES,
    ExportedFile,
    MidiFile,
    MusicalKey,
    Performance,
    Project,
    ScoreFile,
    StemId,
)
from ..timeline import Timeline
from .engrave import EngravingFailed, PrintJob, engrave_pdfs
from .guitarpro import SUPPORTED, write_guitar_pro
from .layout import Span, bar_span
from .midi import write_midi
from .musicxml import write_musicxml

logger = logging.getLogger("scoreforge.export")

_MIDI_DIR, _SCORE_DIR = "midi", "scores"
_NOTHING = "악보에 적을 음이 없음"
_FAILED = "파일을 만들지 못함"


def export_all(
    folder: Path, project: Project, on_progress: Callable[[float, str], None]
) -> tuple[list[MidiFile], list[ScoreFile]]:
    """곡 폴더에 미디와 악보를 만들고 목록을 돌려줍니다. 만들지 못한 파일은 이유를 적습니다."""
    if project.analysis is None:
        raise ValueError("분석이 끝나지 않은 곡입니다.")
    timeline = Timeline(
        project.beats, project.meters or project.analysis.time_signature, project.analysis.bpm
    )
    exporter = _Exporter(folder, project, project.analysis.key, timeline)
    on_progress(0.0, "미디 만드는 중")
    midi = exporter.midi()
    on_progress(0.2, "악보 만드는 중")
    scores = exporter.scores(lambda: on_progress(0.5, "PDF 만드는 중"))
    return midi, scores


class _Exporter:
    def __init__(self, folder: Path, project: Project, key: MusicalKey, timeline: Timeline) -> None:
        self._folder = folder
        self._project = project
        self._key = key
        self._timeline = timeline
        self._played = [item for item in project.performances if item.notes]
        self._empty = {
            item.stem_id: item.empty_reason or _NOTHING
            for item in project.performances
            if not item.notes
        }
        self._span: Span = bar_span(self._played, timeline)
        # 예전에 만든 파일이 새 목록과 섞이지 않게 비웁니다.
        for name in (_MIDI_DIR, _SCORE_DIR):
            shutil.rmtree(folder / name, ignore_errors=True)

    def midi(self) -> list[MidiFile]:
        merged = self._midi_file("midi-all", "전체 미디", None, self._played)
        parts = [
            self._midi_file(f"midi-{stem_id}", f"{STEM_NAMES[stem_id]} 미디", stem_id, played)
            for stem_id, played in self._by_stem()
        ]
        return [merged, *parts]

    def scores(self, before_printing: Callable[[], None]) -> list[ScoreFile]:
        tabs = [item for item in self._played if item.stem_id in SUPPORTED]
        guitar_pro = ScoreFile(id="gp5", name="Guitar Pro", format="gp5")
        self._write(
            guitar_pro,
            f"{_SCORE_DIR}/score.gp5",
            "기타, 베이스, 드럼 음이 없음" if not tabs else None,
            lambda path: write_guitar_pro(
                path,
                self._project.title,
                tabs,
                self._timeline,
                self._span,
                self._key,
                self._project.song_form,
            ),
        )
        full_xml = ScoreFile(id="musicxml", name="MusicXML", format="musicxml")
        self._write(
            full_xml,
            f"{_SCORE_DIR}/score.musicxml",
            None if self._played else _NOTHING,
            lambda path: self._write_xml(path, self._project.title, self._played),
        )
        before_printing()
        return [guitar_pro, full_xml, *self._printed(full_xml)]

    def _by_stem(self) -> list[tuple[StemId, list[Performance]]]:
        played = {item.stem_id: item for item in self._played}
        return [
            (item.stem_id, [played[item.stem_id]] if item.stem_id in played else [])
            for item in self._project.performances
        ]

    def _midi_file(
        self, file_id: str, name: str, stem_id: StemId | None, performances: list[Performance]
    ) -> MidiFile:
        file = MidiFile(id=file_id, name=name, stem_id=stem_id)
        missing = None
        if not performances:
            missing = self._empty.get(stem_id, _NOTHING) if stem_id else _NOTHING

        def write(path: Path) -> None:
            counts = write_midi(path, performances, self._timeline, self._key)
            for field, value in counts.items():
                setattr(file, field, value)

        self._write(file, f"{_MIDI_DIR}/{stem_id or 'all'}.mid", missing, write)
        return file

    def _write_xml(self, path: Path, title: str, performances: list[Performance]) -> None:
        only_drums = all(item.stem_id == "drums" for item in performances)
        write_musicxml(
            path,
            title,
            performances,
            self._timeline,
            self._span,
            self._key,
            [] if only_drums else self._project.chords,
            self._project.song_form,
        )

    def _printed(self, full_xml: ScoreFile) -> list[ScoreFile]:
        full = ScoreFile(id="pdf-all", name="전체 악보", format="pdf")
        files = [full]
        jobs: dict[str, PrintJob] = {}
        with tempfile.TemporaryDirectory(prefix="scoreforge-") as temporary:
            work_dir = Path(temporary)
            if full_xml.path is None:
                full.reason = full_xml.reason
            else:
                source = self._folder / full_xml.path
                jobs[full.id] = PrintJob(source, self._folder / _SCORE_DIR / "all.pdf")
            for stem_id, played in self._by_stem():
                name = STEM_NAMES[stem_id]
                part = ScoreFile(
                    id=f"pdf-{stem_id}", name=f"{name} 악보", stem_id=stem_id, format="pdf"
                )
                files.append(part)
                if not played:
                    part.reason = self._empty.get(stem_id, _NOTHING)
                    continue
                source = work_dir / f"{stem_id}.musicxml"
                try:
                    self._write_xml(source, f"{self._project.title} - {name}", played)
                except Exception:
                    logger.exception("%s 악보를 만들지 못했습니다.", name)
                    part.reason = _FAILED
                    continue
                jobs[part.id] = PrintJob(source, self._folder / _SCORE_DIR / f"{stem_id}.pdf")
            failure = _FAILED
            if jobs:
                try:
                    engrave_pdfs(list(jobs.values()), work_dir)
                except EngravingFailed as error:
                    logger.warning("PDF를 만들지 못했습니다: %s", error)
                    failure = str(error)
        for file in files:
            job = jobs.get(file.id)
            if job is None:
                continue
            if job.pdf.is_file():
                file.path = job.pdf.relative_to(self._folder).as_posix()
            else:
                file.reason = failure
        return files

    def _write(
        self,
        file: ExportedFile,
        relative: str,
        missing: str | None,
        write: Callable[[Path], None],
    ) -> None:
        if missing is not None:
            file.reason = missing
            return
        try:
            write(self._folder / relative)
        except Exception:
            # 파일 하나의 문제로 나머지 파일까지 잃지 않게 합니다.
            logger.exception("%s 파일을 만들지 못했습니다.", file.name)
            (self._folder / relative).unlink(missing_ok=True)
            file.reason = _FAILED
            return
        file.path = relative
