# Copyright (c) 2026 anyplan75. All rights reserved.
"""연주할 곡의 순서. 곡 내용은 각 곡의 project.json에만 있고 여기에는 번호만 적습니다."""

from __future__ import annotations

import os
import threading
from pathlib import Path

from pydantic import Field, ValidationError

from ..schema import SchemaModel


class Setlist(SchemaModel):
    schema_version: int = 1
    songs: list[str] = Field(default_factory=list, max_length=200)


class SetlistStore:
    def __init__(self, data_dir: Path) -> None:
        self._path = data_dir / "setlist.json"
        self._lock = threading.Lock()

    def load(self) -> Setlist:
        try:
            return Setlist.model_validate_json(self._path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValidationError):
            return Setlist()

    def save(self, setlist: Setlist) -> Setlist:
        with self._lock:
            temporary = self._path.with_suffix(".tmp")
            temporary.write_text(setlist.model_dump_json(indent=2), encoding="utf-8")
            os.replace(temporary, self._path)
        return setlist
