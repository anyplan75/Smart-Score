# Copyright (c) 2026 anyplan75. All rights reserved.
"""이 컴퓨터의 세션 시각을 스마트 큐 허브의 시각으로 바꿉니다.

공통 시계는 허브의 시각이지만, 소리와 합주 화면은 컴퓨터를 켠 뒤 흐른 시간(app.stage.clock)으로
움직이고 허브로 보낼 때만 여기서 바꿉니다. 그래서 허브가 꺼지거나 허브 컴퓨터의 시계가 갑자기
바뀌어도 재생은 흔들리지 않습니다.
"""

from __future__ import annotations

from dataclasses import dataclass

# 시계는 저마다 조금씩 다른 빠르기로 가므로 이보다 오래된 측정은 버립니다.
_KEEP_SEC = 40
_SLACK_SEC = 0.002
# 허브는 천분의 일 초 아래를 버린 값을 주므로 평균만큼 되돌립니다.
_HUB_ROUNDING_SEC = 0.0005


@dataclass(frozen=True)
class _Sample:
    offset: float
    trip: float
    taken: float


class HubClock:
    def __init__(self) -> None:
        self._samples: list[_Sample] = []

    @property
    def ready(self) -> bool:
        return bool(self._samples)

    @property
    def offset(self) -> float:
        """허브 시각에서 세션 시각을 뺀 값(초). 가장 빨리 오간 답이 가장 정확합니다."""
        return self._best().offset

    def add(self, sent: float, hub_ms: float, received: float) -> None:
        """답이 오가는 시간의 한가운데를 허브가 답한 때로 봅니다."""
        offset = hub_ms / 1000 + _HUB_ROUNDING_SEC - (sent + received) / 2
        sample = _Sample(offset, max(0.0, received - sent), received)
        if self._samples:
            best = self._best()
            # 앞의 측정과 함께 맞을 수 없으면 허브의 시계가 바뀐 것이므로 새로 잽니다.
            if abs(offset - best.offset) > (sample.trip + best.trip) / 2 + _SLACK_SEC:
                self._samples.clear()
        self._samples = [item for item in self._samples if received - item.taken < _KEEP_SEC]
        self._samples.append(sample)

    def hub_ms(self, moment: float) -> float:
        return (moment + self.offset) * 1000

    def _best(self) -> _Sample:
        return min(self._samples, key=lambda sample: sample.trip)
