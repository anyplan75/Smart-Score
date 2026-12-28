# Copyright (c) 2026 anyplan75. All rights reserved.
"""비동기 작업 큐.

메모리를 많이 쓰는 작업이라 한 번에 하나만 처리합니다. 작업마다 별도 프로세스를 띄워
작업 중에도 서버가 멈추지 않고, 끝나면 메모리가 모두 반납됩니다.

한 곡은 두 작업을 차례로 거칩니다. 먼저 분리와 분석을 마쳐 믹서를 쓸 수 있게 하고, 그다음에
미디와 악보를 만듭니다. 뒤 작업이 실패해도 믹서는 그대로 쓸 수 있습니다. 음표나 박자를 고친
뒤에는 음표 찾기를 건너뛰고 파일만 다시 만듭니다.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import sys
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Literal

from .config import BACKEND_DIR, Settings
from .edits import apply_edits, original_of
from .progress import ProgressHub
from .schema import (
    UNFINISHED_STATUSES,
    UNFINISHED_TRANSCRIPTION,
    Analysis,
    Beat,
    Chord,
    MidiFile,
    Performance,
    Project,
    ProjectSummary,
    ScoreFile,
    SongFormMarker,
    Stem,
    TempoPoint,
    Transcription,
)
from .storage import ProjectNotFound, ProjectStore

logger = logging.getLogger("scoreforge.jobs")

CommandBuilder = Callable[[Path, str], list[str]]
TranscriptionTask = Literal["notes", "files"]
TranscriptionCommand = Callable[[Path, TranscriptionTask], list[str]]
JobKind = Literal["separation", "transcription"]
Event = dict[str, Any]

# 분석 결과 한 줄이 길어 asyncio 기본값(64KB)을 넘을 수 있습니다.
_LINE_LIMIT = 16 * 1024 * 1024


class JobFailed(Exception):
    """사용자에게 보여 줄 한국어 이유를 담습니다."""


class WorkerCrashed(Exception):
    pass


def _program(module: str, flag: str) -> list[str]:
    """개발에서는 파이썬 모듈로, 설치 파일에서는 같은 실행 파일로 작업을 띄웁니다."""
    if getattr(sys, "frozen", False):
        return [sys.executable, flag]
    return [sys.executable, "-m", module]


def worker_command(source: Path, device: str, mode: str = "precision") -> list[str]:
    return [
        *_program("app.worker", "--worker"),
        str(source),
        "--device",
        device,
        "--mode",
        mode,
    ]


def transcription_command(
    folder: Path, task: TranscriptionTask, mode: str = "precision"
) -> list[str]:
    return [
        *_program("app.transcription_worker", "--transcription"),
        str(folder),
        "--task",
        task,
        "--mode",
        mode,
    ]


class JobQueue:
    def __init__(
        self,
        store: ProjectStore,
        hub: ProgressHub,
        settings: Settings,
        command: CommandBuilder = worker_command,
        transcribe: TranscriptionCommand = transcription_command,
        mode_of: Callable[[], str] | None = None,
    ) -> None:
        self._store = store
        self._hub = hub
        self._settings = settings
        self._command = command
        self._transcribe = transcribe
        self._mode_of = mode_of or (lambda: "precision")
        self._queue: asyncio.Queue[tuple[JobKind, str]] = asyncio.Queue()
        self._task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        # 서버가 꺼져서 끝나지 못한 작업은 먼저 올린 곡부터 다시 시작합니다.
        for project in reversed(self._store.list()):
            if project.processing.status in UNFINISHED_STATUSES:
                logger.info("끝나지 않은 작업을 다시 대기열에 넣습니다: %s", project.title)
                self._update(project.id, _reset)
                self.enqueue(project)
            elif project.transcription.status in UNFINISHED_TRANSCRIPTION:
                logger.info("끝나지 않은 악보 작업을 다시 대기열에 넣습니다: %s", project.title)
                self.enqueue_transcription(project.id, project.transcription.task)
            elif project.transcription.status == "completed" and project.schema_version < 3:
                logger.info("예전에 만든 곡의 구간을 찾습니다: %s", project.title)
                self.enqueue_transcription(project.id, "files")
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
        self._queue.put_nowait(("separation", project.id))

    def enqueue_transcription(self, project_id: str, task: TranscriptionTask) -> Project:
        """notes는 음표부터 다시 찾고, files는 고친 내용으로 파일만 다시 만듭니다."""

        def change(project: Project) -> None:
            project.transcription = Transcription(status="queued", task=task, message="대기 중")
            if task == "notes":
                # 새로 찾은 음표는 번호가 달라 예전에 고친 내용을 옮길 수 없습니다.
                original = original_of(project).model_copy(update={"performances": []})
                edits = project.edits.model_copy(
                    update={"notes": [], "revision": project.edits.revision + 1}
                )
                apply_edits(project, original, edits)
                project.midi = []
                project.scores = []

        project = self._update(project_id, change)
        self._queue.put_nowait(("transcription", project_id))
        return project

    async def _run(self) -> None:
        while True:
            kind, project_id = await self._queue.get()
            try:
                project = self._store.load(project_id)
                if kind == "separation":
                    await self._separate(project)
                else:
                    await self._write_scores(project)
            except ProjectNotFound:
                logger.warning("곡 폴더가 없어 작업을 건너뜁니다: %s", project_id)
            except Exception:
                # 한 곡의 문제로 대기열 전체가 멈추면 안 됩니다.
                logger.exception("작업을 처리하지 못했습니다: %s", project_id)

    async def _separate(self, project: Project) -> None:
        logger.info("작업을 시작합니다: %s", project.title)
        source = self._store.folder(project.id) / project.audio.path

        def apply(event: Event) -> bool:
            return self._apply(project.id, event)

        async def attempt(device: str) -> None:
            await self._run_worker(self._with_mode(self._command, source, device), apply)

        async def with_cpu_retry() -> None:
            try:
                await attempt(self._settings.device)
            except WorkerCrashed as crash:
                # 가속 장치 드라이버 오류는 프로세스 자체를 종료시켜 작업 안에서 잡을 수 없습니다.
                used = self._store.load(project.id).processing.device
                if self._settings.device == "cpu" or used == "cpu":
                    raise
                logger.warning("작업 프로세스가 종료되어 CPU로 다시 시도합니다: %s", crash)

                def restart(item: Project) -> None:
                    _reset(item)
                    item.processing.fallback_reason = "가속 장치 작업이 비정상 종료됨"

                self._update(project.id, restart)
                await attempt("cpu")

        reason = await self._reason_of_failure(project, with_cpu_retry())
        if reason is not None:

            def fail(item: Project) -> None:
                item.processing.status = "failed"
                item.processing.message = "실패"
                item.processing.error = reason

            self._update(project.id, fail)
            return
        self.enqueue_transcription(project.id, "notes")

    async def _write_scores(self, project: Project) -> None:
        logger.info("미디와 악보를 만듭니다: %s", project.title)
        folder = self._store.folder(project.id)
        command = self._with_mode(self._transcribe, folder, project.transcription.task)
        reason = await self._reason_of_failure(
            project,
            self._run_worker(command, lambda event: self._apply_transcription(project.id, event)),
        )
        if reason is not None:

            def fail(item: Project) -> None:
                item.transcription.status = "failed"
                item.transcription.message = "실패"
                item.transcription.error = reason

            self._update(project.id, fail)

    async def _reason_of_failure(self, project: Project, work: Awaitable[None]) -> str | None:
        """작업을 끝까지 기다리고, 실패했다면 화면에 보여 줄 이유를 돌려줍니다."""
        try:
            await work
        except JobFailed as error:
            reason = str(error)
        except WorkerCrashed as error:
            reason = f"작업이 비정상 종료되었습니다. ({error})"
        except Exception:
            logger.exception("작업 중 오류가 났습니다: %s", project.title)
            reason = "작업 중 오류가 났습니다."
        else:
            return None
        logger.error("작업에 실패했습니다: %s — %s", project.title, reason)
        return reason

    def _with_mode(self, build: Callable[..., list[str]], *arguments: object) -> list[str]:
        """시험용 가짜 작업은 인자가 둘뿐이라, 받을 수 있을 때만 모드를 붙입니다."""
        import inspect

        mode = self._mode_of()
        if len(inspect.signature(build).parameters) >= len(arguments) + 1:
            return build(*arguments, mode)
        return build(*arguments)

    async def _run_worker(self, command: list[str], apply: Callable[[Event], bool]) -> None:
        """작업 프로세스를 띄워 소식을 받습니다. apply는 마지막 소식에 True를 돌려줍니다."""
        environment = {
            **os.environ,
            "PYTHONUNBUFFERED": "1",
            "PYTHONUTF8": "1",
            "SCOREFORGE_MODEL_DIR": str(self._settings.model_dir),
        }
        process = await asyncio.create_subprocess_exec(
            *command,
            stdout=asyncio.subprocess.PIPE,
            cwd=self._settings.data_dir if getattr(sys, "frozen", False) else BACKEND_DIR,
            env=environment,
            limit=_LINE_LIMIT,
        )
        assert process.stdout is not None
        try:
            finished = False
            async for line in process.stdout:
                event: Event = json.loads(line)
                if event["type"] == "error":
                    raise JobFailed(event["message"])
                finished = apply(event) or finished
            return_code = await process.wait()
        finally:
            if process.returncode is None:
                process.kill()
                await process.wait()
        if not finished:
            raise WorkerCrashed(f"종료 코드 {return_code}")

    def _apply(self, project_id: str, event: Event) -> bool:
        """작업 프로세스가 보낸 소식을 project.json에 반영합니다. 완료되면 True를 돌려줍니다."""

        def change(project: Project) -> None:
            processing = project.processing
            match event["type"]:
                case "progress":
                    processing.status = event["status"]
                    processing.progress = int(event["progress"])
                    processing.message = event["message"]
                case "device":
                    processing.device = event["device"]
                    processing.fallback_reason = (
                        event["fallback_reason"] or processing.fallback_reason
                    )
                case "separated":
                    processing.separation_sec = event["seconds"]
                    project.stems = [Stem.model_validate(stem) for stem in event["stems"]]
                case "analyzed":
                    processing.analysis_sec = event["seconds"]
                    project.analysis = Analysis.model_validate(event["analysis"])
                    project.tempo_map = [TempoPoint.model_validate(i) for i in event["tempo_map"]]
                    project.beats = [Beat.model_validate(item) for item in event["beats"]]
                    project.chords = [Chord.model_validate(item) for item in event["chords"]]
                    processing.status = "completed"
                    processing.progress = 100
                    processing.message = "완료"
                    logger.info("작업을 마쳤습니다: %s", project.title)
                case kind:
                    raise ValueError(f"알 수 없는 작업 소식입니다: {kind}")

        self._update(project_id, change)
        return event["type"] == "analyzed"

    def _apply_transcription(self, project_id: str, event: Event) -> bool:
        def change(project: Project) -> None:
            transcription = project.transcription
            match event["type"]:
                case "progress":
                    transcription.status = event["status"]
                    transcription.progress = int(event["progress"])
                    transcription.message = event["message"]
                case "transcribed":
                    self._store_result(project, event)
                    logger.info("미디와 악보를 만들었습니다: %s", project.title)
                case kind:
                    raise ValueError(f"알 수 없는 작업 소식입니다: {kind}")

        self._update(project_id, change)
        return event["type"] == "transcribed"

    def _store_result(self, project: Project, event: Event) -> None:
        original = original_of(project)
        original.song_form = [SongFormMarker.model_validate(item) for item in event["song_form"]]
        if event["performances"] is not None:
            original.performances = [
                Performance.model_validate(item) for item in event["performances"]
            ]
        # 작업하는 동안 고친 내용이 있을 수 있어 지금의 수정 내용을 다시 적용합니다.
        apply_edits(project, original, project.edits)
        project.midi = [MidiFile.model_validate(item) for item in event["midi"]]
        project.scores = [ScoreFile.model_validate(item) for item in event["scores"]]
        project.transcription = Transcription(
            status="completed",
            task=project.transcription.task,
            progress=100,
            message="완료",
            seconds=event["seconds"],
            revision=event["revision"],
        )

    def _update(self, project_id: str, change: Callable[[Project], None]) -> Project:
        project = self._store.update(project_id, change)
        self._publish(project)
        return project

    def _publish(self, project: Project) -> None:
        self._hub.publish(ProjectSummary.from_project(project))


def _reset(project: Project) -> None:
    project.processing = type(project.processing)()
    project.stems = []
    project.transcription = Transcription()
