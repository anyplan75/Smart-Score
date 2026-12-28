# Copyright (c) 2026 anyplan75. All rights reserved.
"""6개 스템을 차례로 악기별 음표로 옮깁니다."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

import numpy as np

from ..schema import (
    STEM_NAMES,
    NoteTechnique,
    PedalPress,
    Performance,
    PerformedNote,
    Stem,
    StemId,
)
from . import bass, drums, guitar, melody, piano
from .audio import StemAudio
from .notes import Part

logger = logging.getLogger("scoreforge.transcription")

# 가장 큰 스템보다 이만큼 작으면 그 악기가 없는 곡으로 봅니다.
_SILENT_BELOW_DB = 40.0

NO_SOUND = "악기 소리가 없음"
NO_NOTES = "알아들을 수 있는 음이 없음"

_MODULES: dict[StemId, Callable[[Path, StemAudio], Part]] = {
    "vocals": melody.transcribe_vocals,
    "drums": lambda path, audio: drums.transcribe(audio),
    "bass": bass.transcribe,
    "guitar": guitar.transcribe,
    "piano": piano.transcribe,
    "other": melody.transcribe_other,
}


def transcribe_stems(
    folder: Path, stems: list[Stem], on_progress: Callable[[float, str], None]
) -> list[Performance]:
    loudness = {stem.id: _loudness_db(folder / stem.path) for stem in stems}
    loudest = max(loudness.values(), default=0.0)
    performances = []
    for index, stem in enumerate(stems):
        on_progress(index / len(stems), f"{STEM_NAMES[stem.id]} 음표 찾는 중")
        if loudness[stem.id] < loudest - _SILENT_BELOW_DB:
            performances.append(Performance(stem_id=stem.id, empty_reason=NO_SOUND))
            continue
        path = folder / stem.path
        part = _MODULES[stem.id](path, StemAudio.load(path))
        performances.append(to_performance(stem.id, part))
        logger.info("%s: 음표 %d개", STEM_NAMES[stem.id], len(part.notes))
    return performances


def _loudness_db(path: Path) -> float:
    samples = StemAudio.load(path).samples
    window = 2205
    blocks = samples[: len(samples) // window * window].reshape(-1, window)
    if len(blocks) == 0:
        return -120.0
    levels = 10 * np.log10(np.mean(blocks**2, axis=1) + 1e-12)
    return float(np.percentile(levels, 95))


def to_performance(stem_id: StemId, part: Part) -> Performance:
    notes = sorted(part.notes, key=lambda note: (note.start, note.pitch))
    return Performance(
        stem_id=stem_id,
        notes=[
            PerformedNote(
                id=index,
                start_sec=round(float(note.start), 4),
                end_sec=round(float(note.end), 4),
                pitch=int(note.pitch),
                velocity=int(note.velocity),
                pitch_curve=[(round(float(t), 4), round(float(v), 3)) for t, v in note.curve],
                techniques=[
                    NoteTechnique(
                        kind=item.kind,
                        start_sec=round(float(item.start), 4),
                        end_sec=round(float(item.end), 4),
                        confidence=item.confidence,
                        semitones=item.semitones,
                    )
                    for item in note.techniques
                ],
                link=note.link,
                string=note.string,
                fret=note.fret,
                hand=note.hand,
            )
            for index, note in enumerate(notes, start=1)
            if note.end > note.start
        ],
        pedal=[
            PedalPress(
                start_sec=round(float(press.start), 4),
                end_sec=round(float(press.end), 4),
                confidence=press.confidence,
            )
            for press in part.pedal
        ],
        empty_reason=None if notes else NO_NOTES,
    )
