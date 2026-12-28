# Copyright (c) 2026 anyplan75. All rights reserved.
"""합주 세션의 기준 시계.

리더와 팀원의 화면은 모두 이 시각에 맞춥니다. 스마트 큐 허브의 시각으로는 허브에 보낼 때만
바꿉니다(app/smart_cue/clock.py). 허브가 꺼지거나 허브의 시계가 뛰어도 합주는 이어져야 하기 때문입니다.
"""

from __future__ import annotations

import time


def now() -> float:
    """초 단위 시각. 컴퓨터 시계를 고쳐도 뒤로 가지 않습니다."""
    return time.monotonic()
