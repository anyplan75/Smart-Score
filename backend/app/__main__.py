# Copyright (c) 2026 anyplan75. All rights reserved.
"""서버 실행: `python -m app`"""

from __future__ import annotations

import logging

import uvicorn

from .config import Settings
from .main import create_app


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
    settings = Settings()
    logging.getLogger("scoreforge.server").info(
        "ScoreForge AI 서버를 시작합니다: http://%s:%d", settings.host, settings.port
    )
    # uvicorn의 영어 안내 로그는 끄고 경고와 오류만 남깁니다.
    uvicorn.run(create_app(settings), host=settings.host, port=settings.port, log_level="warning")


if __name__ == "__main__":
    main()
