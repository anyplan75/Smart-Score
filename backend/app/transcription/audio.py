# Copyright (c) 2026 anyplan75. All rights reserved.
"""스템 하나의 소리를 분석하는 공통 도구."""

from __future__ import annotations

from functools import cached_property
from pathlib import Path

import librosa
import numpy as np

RATE = 22_050
HOP = 128
_WINDOW = 512
_FLOOR = 1e-5


class StemAudio:
    def __init__(self, samples: np.ndarray) -> None:
        self.samples = samples

    @classmethod
    def load(cls, path: Path) -> StemAudio:
        samples, _ = librosa.load(str(path), sr=RATE, mono=True)
        return cls(samples)

    @staticmethod
    def frame(time: float) -> int:
        return max(0, round(time * RATE / HOP))

    @staticmethod
    def time(frame: float) -> float:
        return frame * HOP / RATE

    @cached_property
    def spectrum(self) -> np.ndarray:
        return np.abs(librosa.stft(self.samples, n_fft=_WINDOW, hop_length=HOP)) / _WINDOW

    @cached_property
    def frequencies(self) -> np.ndarray:
        return librosa.fft_frequencies(sr=RATE, n_fft=_WINDOW)

    def band_db(self, low: float, high: float) -> np.ndarray:
        """주파수 대역의 크기를 시간별 dB로 돌려줍니다."""
        band = (self.frequencies >= low) & (self.frequencies < high)
        power = (self.spectrum[band] ** 2).sum(axis=0)
        return 10 * np.log10(np.maximum(power, _FLOOR**2))

    @cached_property
    def level_db(self) -> np.ndarray:
        return self.band_db(0, RATE)

    @cached_property
    def loud_db(self) -> float:
        """이 스템에서 큰 소리의 기준. 세기와 잡음 판단에 씁니다."""
        return float(np.percentile(self.level_db, 98))

    def attack_rise(self, time: float) -> float:
        """이 시각에 소리가 갑자기 커진 정도(dB). 새로 튕기거나 때리면 커집니다."""
        level = self.level_db
        before = level[self.frame(time - 0.045) : max(1, self.frame(time - 0.008))]
        after = level[self.frame(time - 0.01) : self.frame(time + 0.05) + 1]
        if len(before) == 0 or len(after) == 0:
            return 60.0
        return float(after.max() - before.min())

    def peak_db(self, start: float, end: float) -> float:
        window = self.level_db[self.frame(start) : self.frame(end) + 1]
        return float(window.max()) if len(window) else -100.0

    def velocity(self, time: float) -> int:
        """어택의 실제 크기를 미디 세기로 바꿉니다."""
        return level_to_velocity(self.loud_db - self.peak_db(time - 0.01, time + 0.06))


def level_to_velocity(below_db: float) -> int:
    """큰 소리보다 몇 dB 작은지를 세기로 바꿉니다. 음원 모듈의 표준(세기의 제곱에 비례)을 따릅니다."""
    return int(np.clip(round(108 * 10 ** (-below_db / 40)), 8, 124))
