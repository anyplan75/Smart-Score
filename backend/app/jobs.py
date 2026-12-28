# Copyright (c) 2026 anyplan75. All rights reserved.
"""비동기 작업 큐.

분리와 분석은 메모리를 많이 쓰므로 한 번에 한 곡만 처리합니다. 곡마다 별도 프로세스를
띄워 작업 중에도 서버가 멈추지 않고, 끝나면 메모리가 모두 반납됩니다.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Any

from .config import BACKEND_DIR, Settings
from .progress import ProgressHub
from .schema import (
    UNFINISHED_STATUSES,
    Analysis,
    Beat,
    Chord,
    Project,
    ProjectSummary,
    Stem,
    TempoPoint,
)
from .storage import ProjectNotFound, ProjectStore

logger = logging.getLogger("scoreforge.jobs")

CommandBuilder = Callable[[Path, str], list[str]]

# 분석 결과 한 줄이 길어 asyncio 기본값(64KB)을 넘을 수 있습니다.
_LINE_LIMIT = 16 * 1024 * 1024


class JobFailed(Exception):
    """사용자에게 보여 줄 한국어 이유를 담습니다."""


class WorkerCrashed(Exception):
    pass


def worker_command(source: Path, device: str) -> list[str]:
    return [sys.executable, "-m", "app.worker", str(source), "--device", device]


class JobQueue:
    def __init__(
        self,
        store: ProjectStore,
        hub: ProgressHub,
        settings: Settings,
        command: CommandBuilder = worker_command,
    ) -> None:
        self._store = store
        self._hub = hub
        self._settings = settings
        self._command = command
        self._queue: asyncio.Queue[str] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        # 서버가 꺼져서 끝나지 못한 작업은 먼저 올린 곡부터 다시 시작합니다.
        for project in reversed(self._store.list()):
            if project.processing.status in UNFINISHED_STATUSES:
                logger.info("끝나지 않은 작업을 다시 대기열에 넣습니다: %s", project.title)
                self._reset(project)
                self.enqueue(project)
        self._task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self._task is None:
            return
        self._task.cancel()
        try:
            await self._task
        except asyncio.CancelledError:
            pass
        self._task = None

    def enqueue(self, project: Project) -> None:
        self._publish(project)
        self._queue.put_nowait(project.id)

    async def _run(self) -> None:
        while True:
            project_id = await self._queue.get()
            try:
                await self._process(project_id)
            except Exception:
                # 한 곡의 문제로 대기열 전체가 멈추면 안 됩니다.
                logger.exception("작업을 처리하지 못했습니다: %s", project_id)

    async def _process(self, project_id: str) -> None:
        try:
            project = self._store.load(project_id)
        except ProjectNotFound:
            logger.warning("곡 폴더가 없어 작업을 건너뜁니다: %s", project_id)
            return

        logger.info("작업을 시작합니다: %s", project.title)
        try:
            try:
                await self._run_worker(project, self._settings.device)
            except WorkerCrashed as crash:
                # 가속 장치 드라이버 오류는 프로세스 자체를 종료시켜 작업 안에서 잡을 수 없습니다.
                if self._settings.device == "cpu" or project.processing.device == "cpu":
                    raise
                logger.warning("작업 프로세스가 종료되어 CPU로 다시 시도합니다: %s", crash)
                self._reset(project)
                project.processing.fallback_reason = "가속 장치 작업이 비정상 종료됨"
                await self._run_worker(project, "cpu")
        except JobFailed as error:
            self._fail(project, str(error))
        except WorkerCrashed as error:
            self._fail(project, f"작업이 비정상 종료되었습니다. ({error})")
        except Exception as error:
            logger.exception("작업 중 오류가 났습니다: %s", project.title)
            self._fail(project, f"작업 중 오류가 났습니다. ({type(error).__name__})")

    async def _run_worker(self, project: Project, device: str) -> None:
        source = self._store.folder(project.id) / project.audio.path
        environment = {
            **os.environ,
            "PYTHONUNBUFFERED": "1",
            "PYTHONUTF8": "1",
            "SCOREFORGE_MODEL_DIR": str(self._settings.model_dir),
        }
        process = await asyncio.create_subprocess_exec(
            *self._command(source, device),
            stdout=asyncio.subprocess.PIPE,
            cwd=BACKEND_DIR,
            env=environment,
            limit=_LINE_LIMIT,
        )
        assert process.stdout is not None
        try:
            finished = False
            async for line in process.stdout:
                event: dict[str, Any] = json.loads(line)
                finished = self._apply(project, event) or finished
            return_code = await process.wait()
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if not finished:
            raise WorkerCrashed(f"종료 코드 {return_code}")

    def _apply(self, project: Project, event: dict[str, Any]) -> bool:
        """작업 프로세스가 보낸 소식을 project.json에 반영합니다. 완료되면 True를 돌려줍니다."""
        processing = project.processing
        kind = event["type"]
        if kind == "error":
            raise JobFailed(event["message"])
        if kind == "progress":
            progress = int(event["progress"])
            unchanged = (processing.status, processing.progress, processing.message) == (
                event["status"],
                progress,
                event["message"],
            )
            if unchanged:
                return False
            processing.status = event["status"]
            processing.progress = progress
            processing.message = event["message"]
        elif kind == "device":
            processing.device = event["device"]
            processing.fallback_reason = event["fallback_reason"] or processing.fallback_reason
        elif kind == "separated":
            processing.separation_sec = event["seconds"]
            project.stems = [Stem.model_validate(stem) for stem in event["stems"]]
        elif kind == "analyzed":
            processing.analysis_sec = event["seconds"]
            project.analysis = Analysis.model_validate(event["analysis"])
            project.tempo_map = [TempoPoint.model_validate(item) for item in event["tempo_map"]]
            project.beats = [Beat.model_validate(item) for item in event["beats"]]
            project.chords = [Chord.model_validate(item) for item in event["chords"]]
            processing.status = "completed"
            processing.progress = 100
            processing.message = "완료"
            logger.info("작업을 마쳤습니다: %s", project.title)
        else:
            raise ValueError(f"알 수 없는 작업 소식입니다: {kind}")
        self._store.save(project)
        self._publish(project)
        return kind == "analyzed"

    def _reset(self, project: Project) -> None:
        project.processing = type(project.processing)()
        project.stems = []
        self._store.save(project)

    def _fail(self, project: Project, reason: str) -> None:
        logger.error("작업에 실패했습니다: %s — %s", project.title, reason)
        project.processing.status = "failed"
        project.processing.message = "실패"
        project.processing.error = reason
        self._store.save(project)
        self._publish(project)

    def _publish(self, project: Project) -> None:
        self._hub.publish(ProjectSummary.from_project(project))
