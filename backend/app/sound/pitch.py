# Copyright (c) 2026 anyplan75. All rights reserved.
"""음원의 길이는 그대로 두고 음높이만 옮깁니다.

`python -m app.sound.pitch <음원> <결과> <반음>`으로 실행합니다. 스템마다 프로세스를 따로 띄워야
여러 스템을 동시에 빠르게 처리할 수 있습니다.
"""

from __future__ import annotations

import sys

import numpy as np
import soundfile
from python_stretch import Signalsmith

# 음높이 오차와 소리 시작의 번짐이 모두 작은 길이(초)입니다.
_BLOCK, _STEP = 0.2, 0.04


def shift_pitch(samples: np.ndarray, rate: int, semitones: int) -> np.ndarray:
    """(표본, 채널) 모양의 소리를 받아 같은 길이로 돌려줍니다."""
    channels = samples.shape[1]
    stretch = Signalsmith.Stretch()
    stretch.configure(channels, int(_BLOCK * rate), int(_STEP * rate))
    stretch.setTransposeSemitones(semitones)
    # 시작점은 라이브러리가 맞춰 줍니다. 곡의 끝이 잘리지 않게 처리 지연만큼 뒤를 채웁니다.
    delay = stretch.inputLatency() + stretch.outputLatency()
    padded = np.concatenate([samples, np.zeros((delay, channels), samples.dtype)])
    moved = stretch.process(np.ascontiguousarray(padded.T))
    return moved[:, : len(samples)].T


def main() -> None:
    source, target, semitones = sys.argv[1:]
    samples, rate = soundfile.read(source, dtype="float32", always_2d=True)
    moved = shift_pitch(samples, rate, int(semitones))
    peak = float(np.abs(moved).max(initial=0.0))
    if peak > 1:
        moved = moved / peak
    soundfile.write(target, moved, rate, subtype="PCM_16", format="WAV")


if __name__ == "__main__":
    main()
