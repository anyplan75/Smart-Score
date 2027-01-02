# Copyright (c) 2026 anyplan75. All rights reserved.
"""스마트 큐 허브의 주소와 연결 여부. 곡이 아니라 이 컴퓨터의 설정이라 따로 저장합니다."""

from __future__ import annotations

import os
import secrets
from pathlib import Path

from pydantic import Field, ValidationError, field_validator

from ..schema import SchemaModel

DEFAULT_PORT = 43600
# 이름이나 IP 주소, 그리고 필요하면 포트
_ADDRESS = r"^[A-Za-z0-9]([A-Za-z0-9.\-]{0,251}[A-Za-z0-9])?(:[0-9]{1,5})?$"


class HubChoice(SchemaModel):
    """화면에서 바꾸는 값"""

    enabled: bool = False
    address: str = Field(default=f"127.0.0.1:{DEFAULT_PORT}", pattern=_ADDRESS)

    @field_validator("address")
    @classmethod
    def with_port(cls, address: str) -> str:
        host, _, port = address.partition(":")
        if port and not 0 < int(port) < 65536:
            raise ValueError("포트 번호가 올바르지 않습니다.")
        return f"{host}:{port or DEFAULT_PORT}"


class HubOptions(HubChoice):
    schema_version: int = 1
    # 허브가 다시 붙은 기기를 알아보는 이름표
    client_id: str = Field(default_factory=lambda: f"smart-score-{secrets.token_hex(4)}")


class HubOptionsStore:
    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "smart-cue.json"

    def load(self) -> HubOptions:
        try:
            return HubOptions.model_validate_json(self._path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValidationError):
            return HubOptions()

    def save(self, options: HubOptions) -> None:
        temporary = self._path.with_suffix(".tmp")
        temporary.write_text(options.model_dump_json(indent=2), encoding="utf-8")
        os.replace(temporary, self._path)
