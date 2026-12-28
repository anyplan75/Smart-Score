# Copyright (c) 2026 anyplan75. All rights reserved.
"""보컬과 그 외 악기: 전용 주법 없이 음만 옮깁니다."""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .audio import StemAudio
from .notes import Note, Part
from .pitch import detect_notes, remove_harmonics, track_pitch

_VOICE_LOW, _VOICE_HIGH = 36, 84
_OTHER_LOW, _OTHER_HIGH = 28, 96
_NOISE_GATE_DB = 34.0
_ATTACK_RISE_DB = 3.0


def transcribe_vocals(path: Path, audio: StemAudio) -> Part:
    """목소리는 한 번에 한 음이므로, pYIN이 따라간 음만 남기고 겹치는 음을 정리합니다."""
    track = track_pitch(audio, _VOICE_LOW, _VOICE_HIGH)
    notes: list[Note] = []
    for raw in detect_notes(path, _VOICE_LOW, _VOICE_HIGH):
        _, values = track.between(raw.start, raw.end)
        near = np.abs(values - raw.pitch) <= 1.2
        if not len(values) or near.mean() < 0.4 or _is_noise(raw.start, raw.end, audio):
            continue
        note = Note(raw.start, raw.end, raw.pitch, audio.velocity(raw.start))
        if notes and notes[-1].end > note.start:
            notes[-1].end = note.start
            if notes[-1].duration < 0.05:
                notes.pop()
        notes.append(note)
    return Part(notes)


def transcribe_other(path: Path, audio: StemAudio) -> Part:
    return Part(
        [
            Note(raw.start, raw.end, raw.pitch, audio.velocity(raw.start))
            for raw in remove_harmonics(
                detect_notes(path, _OTHER_LOW, _OTHER_HIGH),
                lambda note: audio.attack_rise(note.start) >= _ATTACK_RISE_DB,
            )
            if not _is_noise(raw.start, raw.end, audio)
        ]
    )


def _is_noise(start: float, end: float, audio: StemAudio) -> bool:
    return audio.peak_db(start, end) < audio.loud_db - _NOISE_GATE_DB
