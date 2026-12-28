# Copyright (c) 2026 anyplan75. All rights reserved.
"""원곡의 시각(초)과 악보의 위치(4분음표 수)를 서로 바꿉니다.

첫 마디 첫 박을 0으로 둡니다. 음표의 시각은 바꾸지 않고 자만 덧대므로, 박자나 BPM을 고쳐도
소리가 나는 시각은 그대로입니다.
"""

from __future__ import annotations

from collections.abc import Sequence
from fractions import Fraction

import numpy as np

from .schema import Beat, TimeSignature


class Timeline:
    def __init__(self, beats: Sequence[Beat], signature: TimeSignature, bpm: float) -> None:
        self.signature = signature
        self.beat = Fraction(4, signature.denominator)
        self.bar = self.beat * signature.numerator
        times = [beat.time_sec for beat in beats]
        if len(times) < 2:
            # 박을 찾지 못한 짧은 소리는 일정한 빠르기로 봅니다.
            first = times[0] if times else 0.0
            times = [first, first + 60 / bpm]
        first = next((index for index, beat in enumerate(beats) if beat.position == 1), 0)
        self._times = np.array(times)
        self._quarters = (np.arange(len(times)) - first) * float(self.beat)

    def quarter_at(self, time: float) -> float:
        return _interpolate(time, self._times, self._quarters)

    def time_at(self, quarter: float) -> float:
        return _interpolate(quarter, self._quarters, self._times)

    @property
    def last_beat(self) -> float:
        return float(self._quarters[-1])


def _interpolate(value: float, xs: np.ndarray, ys: np.ndarray) -> float:
    """양 끝 바깥은 가까운 여덟 박의 평균 빠르기로 이어 갑니다."""
    span = min(8, len(xs) - 1)
    if value < xs[0]:
        return float(ys[0] - (xs[0] - value) * (ys[span] - ys[0]) / (xs[span] - xs[0]))
    if value > xs[-1]:
        slope = (ys[-1] - ys[-1 - span]) / (xs[-1] - xs[-1 - span])
        return float(ys[-1] + (value - xs[-1]) * slope)
    return float(np.interp(value, xs, ys))
