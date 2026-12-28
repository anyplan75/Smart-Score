# Copyright (c) 2026 anyplan75. All rights reserved.
"""합주 세션의 기준 시계.

리더와 팀원의 화면은 모두 이 시각에 맞춥니다. 스마트 큐 허브의 시각을 따르게 할 때는 이 파일의
now()만 허브 시각을 돌려주도록 바꾸면 됩니다.
"""

from __future__ import annotations

import time


def now() -> float:
    """초 단위 시각. 컴퓨터 시계를 고쳐도 뒤로 가지 않습니다."""
    return time.monotonic()
