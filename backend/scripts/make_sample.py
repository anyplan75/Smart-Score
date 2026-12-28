# Copyright (c) 2026 anyplan75. All rights reserved.
"""저작권 걱정이 없는 시험용 음원을 직접 합성해 WAV, FLAC, MP3로 저장합니다.

정답을 아는 곡이라 분석 결과가 맞는지 바로 비교할 수 있습니다.
정답: 120 BPM, 4/4, C 장조, 코드 C - G - Am - F 반복

실행: `python scripts/make_sample.py <저장할 폴더>`
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import soundfile

RATE = 44_100
BPM = 120
BEAT = 60 / BPM
BARS = 16
# (베이스 음, 화음 음) — MIDI 음 번호
PROGRESSION = [
    (36, (60, 64, 67)),
    (43, (59, 62, 67)),
    (45, (60, 64, 69)),
    (41, (60, 65, 69)),
]
MELODY = [(76, 74, 72, 74), (74, 71, 67, 71), (72, 76, 74, 72), (69, 72, 77, 76)]


def tone(note: int, seconds: float, harmonics: int, decay: float) -> np.ndarray:
    time = np.arange(int(seconds * RATE)) / RATE
    frequency = 440 * 2 ** ((note - 69) / 12)
    wave = sum(
        np.sin(2 * np.pi * frequency * k * time) / k**1.5
        for k in range(1, harmonics + 1)
        if frequency * k < RATE / 2
    )
    fade = np.minimum(1, np.minimum(time / 0.005, (seconds - time) / 0.02))
    return wave * np.exp(-decay * time) * fade


def kick() -> np.ndarray:
    time = np.arange(int(0.25 * RATE)) / RATE
    return np.sin(2 * np.pi * (50 * time + 8 * (1 - np.exp(-time * 30)))) * np.exp(-time * 14)


def noise_hit(seconds: float, decay: float, random: np.random.Generator) -> np.ndarray:
    time = np.arange(int(seconds * RATE)) / RATE
    noise = np.diff(random.standard_normal(len(time) + 1))
    return noise * np.exp(-time * decay)


def build_song() -> np.ndarray:
    random = np.random.default_rng(7)
    song = np.zeros((int((BARS * 4 * BEAT + 1) * RATE), 2))

    def add(sound: np.ndarray, start: float, level: float, pan: float = 0.5) -> None:
        begin = int(start * RATE)
        song[begin : begin + len(sound), 0] += sound * level * (1 - pan)
        song[begin : begin + len(sound), 1] += sound * level * pan

    for bar in range(BARS):
        start = bar * 4 * BEAT
        root, chord = PROGRESSION[bar % 4]
        for note in chord:
            add(tone(note, 4 * BEAT, 8, 1.2), start, 0.22, 0.35)
        for beat in range(4):
            at = start + beat * BEAT
            add(tone(root, BEAT, 6, 3.0), at, 0.6)
            add(tone(MELODY[bar % 4][beat], BEAT, 12, 2.0), at, 0.25, 0.65)
            add(
                kick() if beat % 2 == 0 else noise_hit(0.2, 22, random),
                at,
                0.8 if beat % 2 == 0 else 0.25,
            )
            for half in (0, 0.5):
                add(noise_hit(0.05, 90, random), at + half * BEAT, 0.12)
    return song / np.abs(song).max() * 0.8


def main() -> None:
    if len(sys.argv) != 2:
        sys.exit("사용법: python scripts/make_sample.py <저장할 폴더>")
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    song = build_song()
    for extension, subtype in (("wav", "PCM_16"), ("flac", "PCM_16"), ("mp3", None)):
        path = folder / f"시험곡.{extension}"
        soundfile.write(str(path), song, RATE, subtype=subtype)
        print(f"저장했습니다: {path}")


if __name__ == "__main__":
    main()
