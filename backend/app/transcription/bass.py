# Copyright (c) 2026 anyplan75. All rights reserved.
"""베이스 모듈: 한 번에 한 음만 남기고 세기, 길이, 고스트 노트를 지킵니다."""

from __future__ import annotations

from pathlib import Path

import numpy as np
from scipy.ndimage import uniform_filter1d
from scipy.signal import find_peaks

from .audio import StemAudio
from .fretboard import BASS, assign_positions
from .notes import Note, Part, Technique
from .pitch import PitchTrack, RawNote, detect_notes, remove_harmonics, track_pitch

# 가장 큰 소리에서 이보다 작으면 분리하다 섞인 잡음으로 봅니다.
_NOISE_GATE_DB = 34.0
_PICK_RISE_DB = 3.0
_RELEASE_DB = 18.0
_SHORTEST_SEC = 0.035
_GHOST_SEC = 0.16
_GHOST_LEVEL_DB = 9.0


def transcribe(path: Path, audio: StemAudio) -> Part:
    # 한 번에 한 음만 치는 악기라, 겹쳐 잡힌 높은 음은 모두 배음으로 봅니다.
    raw = remove_harmonics(
        detect_notes(path, BASS.lowest, BASS.highest), lambda note: False, low_ratio=1.4
    )
    track = track_pitch(audio, BASS.lowest - 5, BASS.highest)
    level = _smooth_level(audio)
    starts = _find_starts(audio, level, raw)
    notes: list[Note] = []
    for index, start in enumerate(starts):
        limit = starts[index + 1] if index + 1 < len(starts) else audio.time(len(audio.level_db))
        note = _read_note(start, limit, notes, raw, track, audio, level)
        if note is not None:
            notes.append(note)
    return Part(assign_positions(notes, BASS))


def _smooth_level(audio: StemAudio) -> np.ndarray:
    """낮은 음은 파형 하나가 길어 음량이 떨려 보이므로 40ms로 평균을 냅니다."""
    return 10 * np.log10(uniform_filter1d(10 ** (audio.level_db / 10), 7) + 1e-10)


def _find_starts(audio: StemAudio, level: np.ndarray, raw: list[RawNote]) -> list[float]:
    """새로 튕긴 순간과, 튕기지 않고 음만 바뀐 순간을 모읍니다."""
    gate = audio.loud_db - _NOISE_GATE_DB
    floored = np.maximum(level, gate - 6)
    lag = 7
    rise = np.zeros_like(level)
    rise[lag:] = floored[lag:] - floored[:-lag]
    # 손가락이 줄에 닿는 소리는 높은 대역에서 가장 먼저 커집니다.
    touch = np.maximum(audio.band_db(400, 8000), audio.loud_db - 60)
    snap = np.zeros_like(touch)
    snap[2:] = touch[2:] - touch[:-2]
    peaks, _ = find_peaks(rise, height=_PICK_RISE_DB, distance=9)
    starts: list[float] = []
    for peak in peaks:
        if level[peak : peak + 10].max() < gate:
            continue
        first = max(0, int(peak) - lag - 3)
        starts.append(audio.time(max(0, first + int(snap[first : peak + 3].argmax()) - 1)))
    for previous, note in zip([None, *raw[:-1]], raw, strict=True):
        far = all(abs(note.start - start) > 0.09 for start in starts)
        changed = previous is None or previous.pitch != note.pitch
        if far and changed and note.strength >= 0.5 and audio.peak_db(note.start, note.end) >= gate:
            starts.append(note.start)
    return sorted(starts)


def _read_note(
    start: float,
    limit: float,
    before: list[Note],
    raw: list[RawNote],
    track: PitchTrack,
    audio: StemAudio,
    level: np.ndarray,
) -> Note | None:
    first, last = audio.frame(start), min(len(level), audio.frame(limit))
    if last - first < 3:
        return None
    peak = float(level[first : min(last, first + 12)].max())
    quiet = np.flatnonzero(level[first + 3 : last] < peak - _RELEASE_DB)
    end = audio.time(first + 3 + int(quiet[0])) if len(quiet) else limit
    if end - start < _SHORTEST_SEC:
        return None

    pitch, sure = _choose_pitch(start, end, raw, track)
    ghost = _ghost_confidence(end - start, audio.loud_db - peak, sure)
    if pitch is None:
        if ghost < 0.5 or not before:
            return None
        # 고스트 노트는 음정이 거의 없으므로, 손이 얹혀 있던 앞 음의 자리에 적습니다.
        pitch = before[-1].pitch
    note = Note(start, end, pitch, audio.velocity(start))
    if ghost >= 0.5:
        note.techniques.append(Technique("ghost", start, end, ghost))
    return note


def _choose_pitch(
    start: float, end: float, raw: list[RawNote], track: PitchTrack
) -> tuple[int | None, bool]:
    _, values = track.between(start + 0.025, end)
    voiced = values[~np.isnan(values)]
    heard = [
        (min(note.end, end) - max(note.start, start), note)
        for note in raw
        if min(note.end, end) - max(note.start, start) > 0.03
    ]
    strongest = max(heard, key=lambda item: item[0] * item[1].strength)[1] if heard else None
    if len(voiced) >= max(4, 0.4 * len(values)):
        pitch = round(float(np.median(voiced)))
        if strongest is not None and abs(strongest.pitch - pitch) in (12, 24):
            # 두 방법이 옥타브만 다르면, 창 길이의 영향을 덜 받는 Basic Pitch의 낮은 쪽을 믿습니다.
            pitch = min(pitch, strongest.pitch)
        if BASS.lowest <= pitch <= BASS.highest:
            return pitch, True
    return (strongest.pitch, False) if strongest is not None else (None, False)


def _ghost_confidence(duration: float, below_db: float, sure: bool) -> float:
    if duration > _GHOST_SEC or below_db < _GHOST_LEVEL_DB:
        return 0.0
    quiet = float(np.clip((below_db - _GHOST_LEVEL_DB) / 8, 0, 1))
    return round(min(1.0, 0.55 + 0.35 * quiet + (0.0 if sure else 0.1)), 2)
