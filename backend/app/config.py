# Copyright (c) 2026 anyplan75. All rights reserved.
"""서버 설정. 값은 모두 환경 변수로 바꿀 수 있습니다."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

BACKEND_DIR = Path(__file__).resolve().parent.parent
ROOT_DIR = BACKEND_DIR.parent

DEVICE_CHOICES = ("auto", "cuda", "mps", "cpu")


def _int_env(name: str, default: int) -> int:
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"환경 변수 {name}은 숫자여야 합니다: {raw}") from error
    if value <= 0:
        raise ValueError(f"환경 변수 {name}은 0보다 커야 합니다: {raw}")
    return value


def _port_env(name: str, default: int) -> int:
    """0도 받는 번호. 0은 그 기능을 끈다는 뜻입니다."""
    raw = os.environ.get(name)
    if raw is None:
        return default
    try:
        value = int(raw)
    except ValueError as error:
        raise ValueError(f"환경 변수 {name}은 숫자여야 합니다: {raw}") from error
    if not 0 <= value <= 65535:
        raise ValueError(f"환경 변수 {name}은 0~65535여야 합니다: {raw}")
    return value


def _device_env() -> str:
    value = os.environ.get("SCOREFORGE_DEVICE", "auto").lower()
    if value not in DEVICE_CHOICES:
        raise ValueError(
            f"환경 변수 SCOREFORGE_DEVICE는 {', '.join(DEVICE_CHOICES)} 중 하나여야 합니다: {value}"
        )
    return value


@dataclass(frozen=True)
class Settings:
    # 외부 접속을 막기 위해 기본 주소는 이 컴퓨터(127.0.0.1)입니다.
    host: str = field(default_factory=lambda: os.environ.get("SCOREFORGE_HOST", "127.0.0.1"))
    port: int = field(default_factory=lambda: _int_env("SCOREFORGE_PORT", 43000))
    data_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("SCOREFORGE_DATA_DIR", ROOT_DIR / "data"))
    )
    model_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("SCOREFORGE_MODEL_DIR", BACKEND_DIR / "models"))
    )
    device: str = field(default_factory=_device_env)
    max_upload_mb: int = field(default_factory=lambda: _int_env("SCOREFORGE_MAX_UPLOAD_MB", 300))
    # 웹 화면이 6개 스템을 모두 메모리에 올리므로 곡 길이를 제한합니다.
    max_duration_sec: int = field(
        default_factory=lambda: _int_env("SCOREFORGE_MAX_DURATION_SEC", 15 * 60)
    )
    allowed_origins: tuple[str, ...] = field(
        default_factory=lambda: tuple(
            origin.strip()
            for origin in os.environ.get(
                "SCOREFORGE_ALLOWED_ORIGINS",
                "http://127.0.0.1:43030,http://localhost:43030",
            ).split(",")
            if origin.strip()
        )
    )

    # 합주 세션을 여는 동안에만 같은 네트워크에 여는 번호. HTTPS는 바로 다음 번호를 씁니다.
    stage_port: int = field(default_factory=lambda: _int_env("SCOREFORGE_STAGE_PORT", 43020))
    # 비워 두면 공유기에서 받은 주소를 찾아 씁니다.
    stage_host: str = field(default_factory=lambda: os.environ.get("SCOREFORGE_STAGE_HOST", ""))
    # 스마트큐의 OSC 신호를 받는 번호. 0이면 받지 않습니다.
    smartcue_osc_port: int = field(
        default_factory=lambda: _port_env("SCOREFORGE_SMARTCUE_OSC_PORT", 43010)
    )
    # 팀원에게 보여 줄 웹 화면을 가져오는 곳
    web_url: str = field(
        default_factory=lambda: os.environ.get("SCOREFORGE_WEB_URL", "http://127.0.0.1:43030")
    )
    secret_dir: Path = field(
        default_factory=lambda: Path(os.environ.get("SCOREFORGE_SECRET_DIR", ROOT_DIR / "비밀파일"))
    )
    # 설치 파일에서만 씁니다. 있으면 이 폴더의 웹 화면을 같은 서버가 보여 줍니다.
    web_dir: Path | None = field(
        default_factory=lambda: (
            Path(value) if (value := os.environ.get("SCOREFORGE_WEB_DIR")) else None
        )
    )

    @property
    def projects_dir(self) -> Path:
        return self.data_dir / "projects"

    @property
    def max_upload_bytes(self) -> int:
        return self.max_upload_mb * 1024 * 1024
