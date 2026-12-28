# Copyright (c) 2026 anyplan75. All rights reserved.
"""이 앱이 쓰는 GM 드럼 번호와 이름."""

from __future__ import annotations

KICK, SNARE, CLOSED_HAT, OPEN_HAT, CRASH, RIDE = 36, 38, 42, 46, 49, 51
LOW_TOM, MID_LOW_TOM, MID_HIGH_TOM, HIGH_TOM = 41, 45, 47, 50

DRUM_NAMES = {
    KICK: "킥",
    SNARE: "스네어",
    CLOSED_HAT: "클로즈 하이햇",
    OPEN_HAT: "오픈 하이햇",
    CRASH: "크래시",
    RIDE: "라이드",
    LOW_TOM: "로우 탐",
    MID_LOW_TOM: "미들 로우 탐",
    MID_HIGH_TOM: "미들 하이 탐",
    HIGH_TOM: "하이 탐",
}
