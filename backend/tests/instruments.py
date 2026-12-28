# Copyright (c) 2026 anyplan75. All rights reserved.
"""정답을 아는 시험 음원을 계산으로 만듭니다."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

import numpy as np
import soundfile

RATE = 44_100
Curve = Callable[[np.ndarray], np.ndarray]


def frequency(pitch: float | np.ndarray) -> float | np.ndarray:
    return 440.0 * 2 ** ((np.asarray(pitch) - 69) / 12)


class Tape:
    """소리를 시각에 맞춰 더해 가는 빈 테이프."""

    def __init__(self, seconds: float) -> None:
        self._samples = np.zeros(int(seconds * RATE))
        self._random = np.random.default_rng(1)

    def _add(self, sound: np.ndarray, start: float) -> None:
        begin = int(start * RATE)
        sound = sound[: len(self._samples) - begin]
        self._samples[begin : begin + len(sound)] += sound

    def string(
        self,
        pitch: int,
        start: float,
        seconds: float,
        level: float = 0.3,
        curve: Curve | None = None,
        decay: float = 1.2,
        brightness: float = 0.55,
    ) -> None:
        """튕긴 줄 소리. curve는 초를 받아 음높이가 벗어난 반음을 돌려줍니다."""
        time = np.arange(int(seconds * RATE)) / RATE
        bent = pitch + (curve(time) if curve else 0.0)
        phase = np.cumsum(np.broadcast_to(frequency(bent), time.shape)) / RATE
        sound = np.zeros_like(time)
        for harmonic in range(1, 13):
            if frequency(pitch + 3) * harmonic > RATE / 2:
                break
            sound += (
                brightness ** (harmonic - 1)
                * np.sin(2 * np.pi * harmonic * phase + harmonic)
                * np.exp(-time * decay * (0.7 + 0.3 * harmonic))
            )
        click = self._random.normal(size=len(time)) * np.exp(-time * 220) * 0.35
        edge = np.minimum(1, np.minimum(time / 0.002, (seconds - time) / 0.015))
        self._add((sound + click) * edge * level, start)

    def kick(self, start: float, level: float = 0.8) -> None:
        time = np.arange(int(0.25 * RATE)) / RATE
        phase = 50 * time + 3 * (1 - np.exp(-time * 40))
        self._add(np.sin(2 * np.pi * phase) * np.exp(-time * 16) * level, start)

    def snare(self, start: float, level: float = 0.6) -> None:
        time = np.arange(int(0.25 * RATE)) / RATE
        body = np.sin(2 * np.pi * 190 * time) + 0.8 * np.sin(2 * np.pi * 330 * time)
        wires = self._colored_noise(len(time), 300, 7000)
        self._add((body * np.exp(-time * 25) * 0.5 + wires * np.exp(-time * 20)) * level, start)

    def hat(self, start: float, level: float = 0.15) -> None:
        time = np.arange(int(0.08 * RATE)) / RATE
        self._add(self._colored_noise(len(time), 6000, 16_000) * np.exp(-time * 70) * level, start)

    def crash(self, start: float, level: float = 0.4) -> None:
        time = np.arange(int(2.0 * RATE)) / RATE
        self._add(self._colored_noise(len(time), 400, 16_000) * np.exp(-time * 1.6) * level, start)

    def _colored_noise(self, length: int, low: float, high: float) -> np.ndarray:
        spectrum = np.fft.rfft(self._random.normal(size=length))
        hertz = np.fft.rfftfreq(length, 1 / RATE)
        spectrum[(hertz < low) | (hertz > high)] = 0
        noise = np.fft.irfft(spectrum, length)
        return noise / np.abs(noise).max()

    def save(self, path: Path) -> Path:
        peak = max(1.0, np.abs(self._samples).max() / 0.9)
        soundfile.write(str(path), np.repeat(self._samples[:, None] / peak, 2, axis=1), RATE)
        return path
