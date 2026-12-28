# Copyright (c) 2026 anyplan75. All rights reserved.
"""librosa와 madmom으로 BPM, 박자, 조성, 코드를 추출합니다."""

from __future__ import annotations

import itertools
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

import librosa
import numpy as np
from madmom.audio.signal import Signal
from madmom.features.chords import CNNChordFeatureProcessor, CRFChordRecognitionProcessor
from madmom.features.downbeats import DBNDownBeatTrackingProcessor, RNNDownBeatProcessor
from madmom.features.key import CNNKeyRecognitionProcessor, key_prediction_to_label

from .schema import Analysis, Beat, Chord, MusicalKey, TempoPoint, TimeSignature

# madmom 모델이 학습된 샘플레이트
_SAMPLE_RATE = 44_100
_BEAT_FPS = 100
# 한 마디 박 수 후보와 표기. 6박은 8분음표 6개짜리 박자로 봅니다.
_METERS = {3: (3, 4), 4: (4, 4), 6: (6, 8)}
# 마디 템포가 이 비율 안에서 흔들리면 같은 템포로 봅니다(박 위치 해상도가 10ms라 조금씩 흔들림).
_TEMPO_TOLERANCE = 0.03

_SHARP_TO_FLAT = {"C#": "Db", "D#": "Eb", "F#": "Gb", "G#": "Ab", "A#": "Bb"}
_FLAT_TO_SHARP = {flat: sharp for sharp, flat in _SHARP_TO_FLAT.items()}
_FLAT_KEYS = {
    ("F", "major"), ("Bb", "major"), ("Eb", "major"), ("Ab", "major"), ("Db", "major"),
    ("Gb", "major"), ("D", "minor"), ("G", "minor"), ("C", "minor"), ("F", "minor"),
    ("Bb", "minor"), ("Eb", "minor"),
}  # fmt: skip
NO_CHORD = "N.C."


class AnalysisFailed(Exception):
    """사용자에게 보여 줄 한국어 이유를 담습니다."""


@dataclass(frozen=True)
class AnalysisResult:
    analysis: Analysis
    tempo_map: list[TempoPoint]
    beats: list[Beat]
    chords: list[Chord]


def analyze(source: Path, on_progress: Callable[[float, str], None]) -> AnalysisResult:
    on_progress(0.0, "박자 분석 중")
    samples, _ = librosa.load(str(source), sr=_SAMPLE_RATE, mono=True)
    signal = Signal(samples, sample_rate=_SAMPLE_RATE, num_channels=1)
    beats = _find_beats(signal)

    on_progress(0.6, "조성 분석 중")
    key = _find_key(signal)

    on_progress(0.75, "코드 분석 중")
    chords = _find_chords(signal, key, [beat.time_sec for beat in beats])

    numerator, denominator = _METERS[max(beat.position for beat in beats)]
    return AnalysisResult(
        analysis=Analysis(
            bpm=average_bpm([beat.time_sec for beat in beats]),
            time_signature=TimeSignature(numerator=numerator, denominator=denominator),
            key=key,
        ),
        tempo_map=build_tempo_map(beats),
        beats=beats,
        chords=chords,
    )


def _find_beats(signal: Signal) -> list[Beat]:
    activations = RNNDownBeatProcessor()(signal)
    tracker = DBNDownBeatTrackingProcessor(beats_per_bar=list(_METERS), fps=_BEAT_FPS)
    found = tracker(activations)
    if len(found) < 2:
        raise AnalysisFailed("박자를 찾지 못했습니다. 리듬이 있는 음원인지 확인해 주세요.")
    return [
        Beat(time_sec=round(float(time), 3), position=int(position)) for time, position in found
    ]


def average_bpm(times: Sequence[float]) -> float:
    """박 번호와 시각의 직선 기울기로 구해, 박 하나하나의 오차가 결과를 흔들지 않게 합니다."""
    seconds_per_beat = np.polyfit(np.arange(len(times)), times, 1)[0]
    return round(60.0 / float(seconds_per_beat), 1)


def build_tempo_map(beats: Sequence[Beat]) -> list[TempoPoint]:
    """마디별 템포를 재고, 비슷한 마디끼리 묶어 템포가 바뀌는 곳만 남깁니다."""
    downbeats = [index for index, beat in enumerate(beats) if beat.position == 1]
    if len(downbeats) < 2:
        return [
            TempoPoint(
                time_sec=beats[0].time_sec, bpm=average_bpm([beat.time_sec for beat in beats])
            )
        ]

    sections: list[tuple[int, int]] = []
    for start, end in itertools.pairwise(downbeats):
        bar_bpm = _span_bpm(beats, start, end)
        if sections:
            section_start, section_end = sections[-1]
            section_bpm = _span_bpm(beats, section_start, section_end)
            if abs(bar_bpm - section_bpm) <= section_bpm * _TEMPO_TOLERANCE:
                sections[-1] = (section_start, end)
                continue
        sections.append((start, end))
    return [
        TempoPoint(time_sec=beats[start].time_sec, bpm=round(_span_bpm(beats, start, end), 1))
        for start, end in sections
    ]


def _span_bpm(beats: Sequence[Beat], start: int, end: int) -> float:
    return 60.0 * (end - start) / (beats[end].time_sec - beats[start].time_sec)


def _find_key(signal: Signal) -> MusicalKey:
    prediction = np.atleast_2d(CNNKeyRecognitionProcessor()(signal))
    tonic, mode = key_prediction_to_label(prediction).split()
    return MusicalKey(tonic=tonic, mode=mode, confidence=round(float(prediction[0].max()), 3))


def _find_chords(signal: Signal, key: MusicalKey, beat_times: Sequence[float]) -> list[Chord]:
    features = CNNChordFeatureProcessor()(signal)
    segments = [
        (float(start), float(end), str(label))
        for start, end, label in CRFChordRecognitionProcessor()(features)
    ]
    use_flats = (key.tonic, key.mode) in _FLAT_KEYS
    return snap_chords(segments, beat_times, use_flats)


def snap_chords(
    segments: Sequence[tuple[float, float, str]], beat_times: Sequence[float], use_flats: bool
) -> list[Chord]:
    """코드가 바뀌는 시각을 가장 가까운 박에 맞추고, 너무 짧아 사라지는 코드는 뺍니다."""
    beats = np.asarray(beat_times)
    # 박에서 이보다 멀면(전주의 무박 구간 등) 원래 시각을 그대로 둡니다.
    reach = float(np.median(np.diff(beats))) / 2

    def snap(time: float) -> float:
        nearest = float(beats[np.abs(beats - time).argmin()])
        return nearest if abs(nearest - time) <= reach else time

    chords: list[Chord] = []
    last = len(segments) - 1
    for index, (start, end, label) in enumerate(segments):
        begin = start if index == 0 else snap(start)
        finish = end if index == last else snap(end)
        if finish <= begin:
            continue
        symbol = chord_symbol(label, use_flats)
        if chords and chords[-1].symbol == symbol:
            chords[-1].end_sec = round(finish, 3)
        else:
            chords.append(Chord(start_sec=round(begin, 3), end_sec=round(finish, 3), symbol=symbol))
    return chords


def chord_symbol(label: str, use_flats: bool) -> str:
    """madmom 표기(`A#:min`)를 악보 표기(`Bbm`)로 바꿉니다."""
    if label == "N":
        return NO_CHORD
    root, quality = label.split(":")
    root = (_SHARP_TO_FLAT if use_flats else _FLAT_TO_SHARP).get(root, root)
    return root + {"maj": "", "min": "m"}[quality]
