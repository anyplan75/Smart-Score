# Copyright (c) 2026 anyplan75. All rights reserved.
"""Basic Pitch 음 검출과 pYIN 미세 피치 추적."""

from __future__ import annotations

import logging
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import librosa
import numpy as np
import soundfile

from ..runtime import COMPAT_PITCH_OVERLAP_SEC, COMPAT_PITCH_SEC
from .audio import HOP, RATE, StemAudio

# 낮은 음의 배음이 따로 울리는 음처럼 잡히는 간격(반음)
_HARMONICS = (12, 19, 24, 28, 31, 34, 36)
_GHOST_RATIO = 0.7
_LOW_PITCH = 48
# 배음은 원래 음과 거의 같이 시작합니다. 이보다 늦으면 새로 친 음인지 따로 확인합니다.
_SAME_ATTACK_SEC = 0.12
_SHORTEST_NOTE_MS = 58


@dataclass
class RawNote:
    start: float
    end: float
    pitch: int
    strength: float


@lru_cache(maxsize=1)
def _model():
    # 쓰지 않는 엔진(TensorFlow 등)이 없다는 안내가 경고로 나오므로 불러오는 동안만 끕니다.
    logging.disable(logging.WARNING)
    try:
        import basic_pitch
        from basic_pitch.inference import Model

        folder = Path(basic_pitch.__file__).parent
        return Model(folder / "saved_models" / "icassp_2022" / "nmp.onnx")
    finally:
        logging.disable(logging.NOTSET)


def detect_notes(path: Path, lowest: int, highest: int) -> list[RawNote]:
    """Basic Pitch로 음을 찾습니다. 배음을 잘못 잡은 음도 섞여 있습니다.

    일반 호환 모드에서는 소리를 짧은 구간으로 나눠 한 번에 읽는 양을 줄입니다.
    """
    if os.environ.get("SCOREFORGE_MODE") == "compat":
        return _detect_in_parts(path, lowest, highest)
    return _predict(path, lowest, highest)


def _predict(path: Path, lowest: int, highest: int, offset: float = 0.0) -> list[RawNote]:
    model = _model()
    from basic_pitch.inference import predict

    _, _, events = predict(
        str(path),
        model,
        minimum_note_length=_SHORTEST_NOTE_MS,
        minimum_frequency=float(librosa.midi_to_hz(lowest - 0.5)),
        maximum_frequency=float(librosa.midi_to_hz(highest + 0.5)),
    )
    notes = [
        RawNote(float(start) + offset, float(end) + offset, int(pitch), float(strength))
        for start, end, pitch, strength, _ in events
        if lowest <= pitch <= highest
    ]
    return sorted(notes, key=lambda note: (note.start, note.pitch))


def _detect_in_parts(path: Path, lowest: int, highest: int) -> list[RawNote]:
    """구간마다 찾고, 겹친 앞부분은 앞 구간의 결과를 씁니다."""
    samples, rate = soundfile.read(str(path), dtype="float32", always_2d=True)
    window = int(COMPAT_PITCH_SEC * rate)
    overlap = int(COMPAT_PITCH_OVERLAP_SEC * rate)
    if len(samples) <= window:
        return _predict(path, lowest, highest)

    notes: list[RawNote] = []
    start = 0
    with tempfile.TemporaryDirectory(prefix="scoreforge-pitch-") as folder:
        while start < len(samples):
            end = min(len(samples), start + window)
            piece = Path(folder) / f"{start}.wav"
            soundfile.write(str(piece), samples[start:end], rate)
            found = _predict(piece, lowest, highest, start / rate)
            last = end >= len(samples)
            # 겹친 부분은 앞 구간이 이미 봤으므로, 이번 구간에서 새로 시작하는 음만 남깁니다.
            keep_from = 0.0 if start == 0 else (start + overlap) / rate
            keep_until = len(samples) / rate if last else (end - overlap) / rate
            for note in found:
                if keep_from <= note.start < keep_until or (last and note.start >= keep_from):
                    notes.append(note)
            if last:
                break
            start = end - overlap
    return sorted(notes, key=lambda note: (note.start, note.pitch))


def remove_harmonics(
    notes: list[RawNote],
    is_struck: Callable[[RawNote], bool],
    low_ratio: float = _GHOST_RATIO,
) -> list[RawNote]:
    """낮은 음의 배음을 따로 친 음으로 잡은 것을 뺍니다.

    low_ratio: 낮은 음에서 쓰는 세기 기준. 기타처럼 기본음이 약한 악기는 배음이 더 세게 잡힙니다.
    """

    def is_harmonic(note: RawNote, base: RawNote) -> bool:
        interval = note.pitch - base.pitch
        if interval not in _HARMONICS or not base.start - 0.05 <= note.start < base.end:
            return False
        # 옥타브 위 음은 실제로 함께 치는 일이 많아 낮은 음에서도 기준을 그대로 둡니다.
        low = base.pitch < _LOW_PITCH and interval > 12
        if note.strength >= base.strength * (low_ratio if low else _GHOST_RATIO):
            return False
        return note.start <= base.start + _SAME_ATTACK_SEC or not is_struck(note)

    return [note for note in notes if not any(is_harmonic(note, base) for base in notes)]


@dataclass(frozen=True)
class PitchTrack:
    """시간별 음높이(소수점 있는 미디 번호). 음이 없는 곳은 NaN입니다."""

    midi: np.ndarray

    def between(self, start: float, end: float) -> tuple[np.ndarray, np.ndarray]:
        first = StemAudio.frame(start)
        values = self.midi[first : StemAudio.frame(end) + 1]
        return StemAudio.time(first) + np.arange(len(values)) * HOP / RATE, values

    def match(self, note: RawNote) -> float:
        """음 길이 가운데 이 추적이 같은 음을 가리키는 비율."""
        _, values = self.between(note.start, note.end)
        if len(values) == 0:
            return 0.0
        return float(np.mean(np.abs(values - note.pitch) <= 0.8))


def track_pitch(audio: StemAudio, lowest: int, highest: int) -> PitchTrack:
    # 창은 가장 낮은 음이 두 번 넘게 들어가는 길이여야 합니다.
    lowest_hz = float(librosa.midi_to_hz(lowest))
    window = 1024 if lowest_hz * 1024 / RATE > 2.5 else 2048
    frequency, voiced, _ = librosa.pyin(
        audio.samples,
        fmin=lowest_hz,
        fmax=float(librosa.midi_to_hz(highest)),
        sr=RATE,
        frame_length=window,
        hop_length=HOP,
        resolution=0.05,
    )
    with np.errstate(invalid="ignore"):
        midi = librosa.hz_to_midi(np.where(voiced, frequency, np.nan))
    return PitchTrack(midi)
