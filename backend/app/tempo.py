# Copyright (c) 2026 anyplan75. All rights reserved.
"""박의 시각에서 빠르기를 구합니다."""

from __future__ import annotations

import itertools
from collections.abc import Sequence

import numpy as np

from .schema import Beat, TempoPoint

# 마디 템포가 이 비율 안에서 흔들리면 같은 템포로 봅니다(박 위치 해상도가 10ms라 조금씩 흔들림).
_TEMPO_TOLERANCE = 0.03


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
