# Copyright (c) 2026 anyplan75. All rights reserved.
"""곡 폴더와 project.json 읽기·쓰기."""

from __future__ import annotations

import logging
import os
import re
import shutil
import threading
import uuid
from collections.abc import Callable
from pathlib import Path

from pydantic import ValidationError

from .schema import SCHEMA_VERSION, Project, utc_now

logger = logging.getLogger("scoreforge.storage")

PROJECT_FILE = "project.json"
_ID_PATTERN = re.compile(r"[0-9a-f]{32}")


class ProjectNotFound(Exception):
    pass


class ProjectStore:
    def __init__(self, projects_dir: Path) -> None:
        self.projects_dir = projects_dir
        self._locks: dict[str, threading.RLock] = {}
        self._locks_guard = threading.Lock()
        projects_dir.mkdir(parents=True, exist_ok=True)

    def new_id(self) -> str:
        return uuid.uuid4().hex

    def folder(self, project_id: str) -> Path:
        # 정해진 형식의 번호만 받아 곡 폴더 밖으로 나가는 경로를 막습니다.
        if not _ID_PATTERN.fullmatch(project_id):
            raise ProjectNotFound(project_id)
        return self.projects_dir / project_id

    def load(self, project_id: str) -> Project:
        return load_project(self.folder(project_id))

    def save(self, project: Project) -> None:
        save_project(self.folder(project.id), project)

    def update(self, project_id: str, change: Callable[[Project], None]) -> Project:
        """읽고 고쳐서 저장합니다.

        작업 소식과 화면에서 고친 내용이 동시에 들어와도 서로 덮어쓰지 않게 곡마다 차례로 합니다.
        """
        with self._locks_guard:
            lock = self._locks.setdefault(project_id, threading.RLock())
        with lock:
            project = self.load(project_id)
            change(project)
            self.save(project)
            return project

    def remove(self, project_id: str) -> None:
        shutil.rmtree(self.folder(project_id), ignore_errors=True)

    def list(self) -> list[Project]:
        projects: list[Project] = []
        for path in self.projects_dir.glob(f"*/{PROJECT_FILE}"):
            try:
                projects.append(load_project(path.parent))
            except (ValidationError, ValueError, OSError) as error:
                logger.warning(
                    "곡 정보를 읽지 못해 목록에서 뺍니다: %s (%s)", path.parent.name, error
                )
        return sorted(projects, key=lambda project: project.created_at, reverse=True)

    def remove_incomplete(self) -> None:
        """업로드 도중 서버가 꺼져 project.json이 없는 폴더를 지웁니다."""
        for folder in self.projects_dir.iterdir():
            if (
                folder.is_dir()
                and _ID_PATTERN.fullmatch(folder.name)
                and not (folder / PROJECT_FILE).exists()
            ):
                logger.info("완료되지 않은 업로드를 정리합니다: %s", folder.name)
                shutil.rmtree(folder, ignore_errors=True)


def load_project(folder: Path) -> Project:
    path = folder / PROJECT_FILE
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError as error:
        raise ProjectNotFound(folder.name) from error
    return Project.model_validate_json(text)


def save_project(folder: Path, project: Project) -> None:
    """쓰는 도중 꺼져도 파일이 깨지지 않게 임시 파일에 쓴 뒤 바꿉니다."""
    project.updated_at = utc_now()
    project.schema_version = SCHEMA_VERSION
    path = folder / PROJECT_FILE
    temporary = path.with_suffix(".json.tmp")
    temporary.write_text(project.model_dump_json(indent=2), encoding="utf-8")
    os.replace(temporary, path)
