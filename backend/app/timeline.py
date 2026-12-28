# Copyright (c) 2026 anyplan75. All rights reserved.
"""원곡의 시각(초)과 악보의 위치(4분음표 수)를 서로 바꿉니다.

첫 마디 첫 박을 0으로 둡니다. 음표의 시각은 바꾸지 않고 자만 덧대므로, 박자나 BPM을 고쳐도
소리가 나는 시각은 그대로입니다. 마디 번호는 첫 마디가 0이고, 그보다 앞은 음수입니다.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from fractions import Fraction

import numpy as np

from .schema import Beat, MeterPoint, TimeSignature


class Timeline:
    def __init__(
        self, beats: Sequence[Beat], meters: Sequence[MeterPoint] | TimeSignature, bpm: float
    ) -> None:
        if isinstance(meters, TimeSignature):
            meters = [MeterPoint(time_sec=0.0, **meters.model_dump())]
        times = [beat.time_sec for beat in beats]
        positions = [beat.position for beat in beats]
        if len(times) < 2:
            # 박을 찾지 못한 짧은 소리는 일정한 빠르기로 봅니다.
            first = times[0] if times else 0.0
            times, positions = [first, first + 60 / bpm], [1, 2]
        anchor = positions.index(1) if 1 in positions else 0

        signs = [_active(meters, time) for time in times]
        self._first_sign, self._last_sign = signs[anchor], signs[-1]
        steps = [Fraction(4, sign.denominator) for sign in signs]
        quarters = [Fraction(0)]
        for step in steps[:-1]:
            quarters.append(quarters[-1] + step)
        quarters = [item - quarters[anchor] for item in quarters]
        self._times = np.array(times)
        self._quarters = np.array([float(item) for item in quarters])

        # 마디 처음의 위치와 박자. 곡 중간에 박자가 바뀌면 그 앞 마디는 짧을 수 있습니다.
        downbeats = [i for i in range(anchor, len(times)) if positions[i] == 1 or i == anchor]
        self._starts = [quarters[index] for index in downbeats]
        self._signs = [signs[index] for index in downbeats]
        self._starts.append(self._starts[-1] + _bar_length(self._signs[-1]))

    def quarter_at(self, time: float) -> float:
        return _interpolate(time, self._times, self._quarters)

    def time_at(self, quarter: float | Fraction) -> float:
        return _interpolate(float(quarter), self._quarters, self._times)

    def bar_at(self, quarter: float | Fraction) -> int:
        """그 위치가 든 마디의 번호."""
        if quarter < 0:
            return int(quarter // _bar_length(self._first_sign))
        if quarter >= self._starts[-1]:
            beyond = (quarter - self._starts[-1]) // _bar_length(self._last_sign)
            return len(self._starts) - 1 + int(beyond)
        return bisect_right(self._starts, quarter) - 1

    def bar_start(self, bar: int) -> Fraction:
        if bar < 0:
            return bar * _bar_length(self._first_sign)
        last = len(self._starts) - 1
        if bar > last:
            return self._starts[last] + (bar - last) * _bar_length(self._last_sign)
        return self._starts[bar]

    def bar_length(self, bar: int) -> Fraction:
        return self.bar_start(bar + 1) - self.bar_start(bar)

    def signature(self, bar: int) -> TimeSignature:
        """악보에 적을 박자. 박자가 바뀌기 직전의 짧은 마디는 실제 박 수로 적습니다."""
        if bar < 0:
            return self._first_sign
        if bar >= len(self._signs):
            return self._last_sign
        sign = self._signs[bar]
        if self.bar_length(bar) == _bar_length(sign):
            return sign
        count = self.bar_length(bar) / Fraction(4, sign.denominator)
        return TimeSignature(numerator=int(count), denominator=sign.denominator)

    def beat_length(self, bar: int) -> Fraction:
        return Fraction(4, self.signature(bar).denominator)


def _bar_length(sign: TimeSignature) -> Fraction:
    return Fraction(4 * sign.numerator, sign.denominator)


def _active(meters: Sequence[MeterPoint], time: float) -> TimeSignature:
    current = meters[0]
    for meter in meters[1:]:
        # 박자가 바뀌는 시각은 박의 시각과 같으므로 반올림 오차만큼 여유를 둡니다.
        if meter.time_sec <= time + 0.002:
            current = meter
    return TimeSignature(numerator=current.numerator, denominator=current.denominator)


def _interpolate(value: float, xs: np.ndarray, ys: np.ndarray) -> float:
    """양 끝 바깥은 가까운 여덟 박의 평균 빠르기로 이어 갑니다."""
    span = min(8, len(xs) - 1)
    if value < xs[0]:
        return float(ys[0] - (xs[0] - value) * (ys[span] - ys[0]) / (xs[span] - xs[0]))
    if value > xs[-1]:
        slope = (ys[-1] - ys[-1 - span]) / (xs[-1] - xs[-1 - span])
        return float(ys[-1] + (value - xs[-1]) * slope)
    return float(np.interp(value, xs, ys))
