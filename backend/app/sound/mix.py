# Copyright (c) 2026 anyplan75. All rights reserved.
"""여러 트랙을 하나로 섞은 파일을 만듭니다."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import soundfile


def write_mix(sources: list[Path], target: Path) -> None:
    """무선으로 빨리 받을 수 있게 소리를 잃지 않는 압축(FLAC)으로 저장합니다."""
    total: np.ndarray | None = None
    rate = 0
    for source in sources:
        samples, rate = soundfile.read(source, dtype="float32", always_2d=True)
        if total is None:
            total = samples
            continue
        length = min(len(total), len(samples))
        total = total[:length]
        total += samples[:length]
    if total is None:
        raise ValueError("섞을 트랙이 없습니다.")
    peak = float(np.abs(total).max(initial=0.0))
    if peak > 1:
        total /= peak
    soundfile.write(target, total, rate, subtype="PCM_16", format="FLAC")
