# Copyright (c) 2026 anyplan75. All rights reserved.
"""연주할 곡의 순서와 큐 아이디. 둘 다 각 곡의 project.json에 적습니다.

예전에는 순서를 data/setlist.json에만 적었습니다. 그 파일이 남아 있고 어느 곡에도 순서가
없으면, 서버를 켤 때 한 번 옮기고 파일 이름을 바꿉니다.
"""

from __future__ import annotations

import logging
import re
import threading
from pathlib import Path

from pydantic import Field, ValidationError

from ..schema import Project, SchemaModel
from ..storage import ProjectNotFound, ProjectStore

logger = logging.getLogger("scoreforge.stage")

# 스마트큐가 보내는 이름. 글자와 숫자, 밑줄과 붙임표만 씁니다.
CUE_ID = re.compile(r"^[A-Za-z0-9_-]{1,32}$")
_MAX_SONGS = 200


class Setlist(SchemaModel):
    schema_version: int = 1
    songs: list[str] = Field(default_factory=list, max_length=_MAX_SONGS)


class SetlistStore:
    def __init__(self, store: ProjectStore, data_dir: Path) -> None:
        self._store = store
        self._legacy = data_dir / "setlist.json"
        self._lock = threading.Lock()

    def migrate(self) -> None:
        """옛 setlist.json의 순서를 곡마다 옮깁니다. 이미 옮겼으면 아무것도 하지 않습니다."""
        with self._lock:
            if not self._legacy.is_file():
                return
            if any(project.setlist_order is not None for project in self._store.list()):
                return
            try:
                old = Setlist.model_validate_json(self._legacy.read_text(encoding="utf-8"))
            except (ValidationError, OSError):
                logger.warning("예전 셋리스트를 읽지 못해 그대로 둡니다.")
                return
            self._write(old.songs)
            self._legacy.replace(self._legacy.with_name("setlist.옮김.json"))
            logger.info("예전 셋리스트 %d곡을 곡 파일로 옮겼습니다.", len(old.songs))

    def load(self) -> Setlist:
        placed = [
            (project.setlist_order, project.created_at, project.id)
            for project in self._store.list()
            if project.setlist_order is not None
        ]
        placed.sort()
        return Setlist(songs=[song_id for _, _, song_id in placed])

    def save(self, setlist: Setlist) -> Setlist:
        with self._lock:
            self._write(setlist.songs)
            # 없는 곡은 순서에 남지 않으므로 실제로 저장된 순서를 돌려줍니다.
            return self.load()

    def cue_ids(self) -> dict[str, str]:
        """곡 번호 → 큐 아이디. 큐 아이디가 없는 곡은 빠집니다."""
        return {
            project.id: project.cue_id
            for project in self._store.list()
            if project.cue_id is not None
        }

    def set_cue(self, song_id: str, cue_id: str | None) -> Project:
        """곡의 큐 아이디를 바꿉니다. 비우면 지웁니다."""
        if cue_id is not None and not CUE_ID.fullmatch(cue_id):
            raise ValueError("큐 아이디는 영문, 숫자, _, - 만 써서 32자까지 적을 수 있습니다.")
        with self._lock:
            if cue_id is not None:
                for other in self._store.list():
                    if other.id != song_id and other.cue_id == cue_id:
                        raise ValueError(f"큐 아이디 {cue_id}는 다른 곡이 쓰고 있습니다.")

            def change(project: Project) -> None:
                project.cue_id = cue_id

            return self._store.update(song_id, change)

    def _write(self, songs: list[str]) -> None:
        order: dict[str, int] = {}
        for song_id in songs:
            if song_id in order:
                continue
            try:
                self._store.load(song_id)
            except (ProjectNotFound, ValueError):
                continue
            order[song_id] = len(order)
        taken = {project.cue_id for project in self._store.list() if project.cue_id}
        # 큐 아이디는 셋리스트 순서대로 붙입니다.
        projects = sorted(
            self._store.list(),
            key=lambda item: (order.get(item.id) is None, order.get(item.id) or 0),
        )
        for project in projects:
            wanted = order.get(project.id)
            cue = project.cue_id
            # 셋리스트에 처음 넣는 곡에는 빈 큐 아이디를 붙여 둡니다. 화면에서 고칠 수 있습니다.
            if wanted is not None and cue is None:
                cue = _free_cue(taken)
                taken.add(cue)
            if project.setlist_order == wanted and project.cue_id == cue:
                continue

            def change(item: Project, wanted: int | None = wanted, cue: str | None = cue) -> None:
                item.setlist_order = wanted
                item.cue_id = cue

            self._store.update(project.id, change)


def _free_cue(taken: set[str]) -> str:
    number = 1
    while f"SONG_{number:02d}" in taken:
        number += 1
    return f"SONG_{number:02d}"
