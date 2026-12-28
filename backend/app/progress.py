# Copyright (c) 2026 anyplan75. All rights reserved.
"""작업 진행률을 웹소켓 접속자 모두에게 전달합니다."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from contextlib import contextmanager

from .schema import ProjectSummary

# 느린 접속자가 메모리를 계속 차지하지 않게 밀린 소식은 오래된 것부터 버립니다.
_MAX_PENDING = 100


class ProgressHub:
    def __init__(self) -> None:
        self._listeners: set[asyncio.Queue[ProjectSummary]] = set()

    def publish(self, summary: ProjectSummary) -> None:
        for queue in self._listeners:
            if queue.full():
                queue.get_nowait()
            queue.put_nowait(summary)

    @contextmanager
    def listen(self) -> Iterator[asyncio.Queue[ProjectSummary]]:
        queue: asyncio.Queue[ProjectSummary] = asyncio.Queue(maxsize=_MAX_PENDING)
        self._listeners.add(queue)
        try:
            yield queue
        finally:
            self._listeners.discard(queue)
