# Copyright (c) 2026 anyplan75. All rights reserved.
"""만든 소리를 곡 폴더의 cache에 두고 다시 씁니다. cache는 지워도 다시 만들어집니다."""

from __future__ import annotations

import hashlib
import logging
import os
import subprocess
import sys
import threading
from collections.abc import Callable
from pathlib import Path

from ..config import BACKEND_DIR, Settings
from ..schema import Project, StemId
from .synth import MidiPlayer, SoundUnavailable
from .voice import VoiceGuide

logger = logging.getLogger("scoreforge.sound")

# 스템마다 남겨 두는 파일 수. 조를 두세 개 오가며 견주어도 다시 만들지 않습니다.
_KEPT = 3
_PITCH_WORKERS = 4


class SoundLibrary:
    def __init__(self, settings: Settings) -> None:
        self._player = MidiPlayer(settings.model_dir)
        self.voice = VoiceGuide(settings.model_dir)
        self._pitch_slots = threading.Semaphore(_PITCH_WORKERS)
        self._locks: dict[Path, threading.Lock] = {}
        self._guard = threading.Lock()

    def close(self) -> None:
        self._player.close()

    def shifted_stem(self, folder: Path, source: Path, stem_id: StemId, semitones: int) -> Path:
        def make(target: Path) -> None:
            command = [sys.executable, "-m", "app.sound.pitch"]
            with self._pitch_slots:
                done = subprocess.run(
                    [*command, str(source), str(target), str(semitones)],
                    cwd=BACKEND_DIR,
                    stderr=subprocess.PIPE,
                    check=False,
                )
            if done.returncode != 0:
                logger.error("원곡을 이조하지 못했습니다: %s", done.stderr.decode(errors="replace"))
                raise SoundUnavailable("원곡 소리의 키를 바꾸지 못했습니다.")

        return self._cached(folder, f"stem-{stem_id}", f"{semitones:+d}", make)

    def midi_sound(self, folder: Path, project: Project, stem_id: StemId, reference: Path) -> Path:
        performance = next((i for i in project.performances if i.stem_id == stem_id), None)
        if performance is None or not performance.notes:
            reason = performance.empty_reason if performance else None
            raise SoundUnavailable(reason or "연주할 음표가 없습니다.")
        content = performance.model_dump_json() + str(project.audio.duration_sec)
        version = hashlib.sha256(content.encode()).hexdigest()[:16]
        return self._cached(
            folder,
            f"midi-{stem_id}",
            version,
            lambda target: self._player.render(
                performance, project.audio.duration_sec, reference, target
            ),
        )

    def _cached(self, folder: Path, name: str, version: str, make: Callable[[Path], None]) -> Path:
        cache = folder / "cache"
        path = cache / f"{name}.{version}.wav"
        with self._guard:
            lock = self._locks.setdefault(path, threading.Lock())
        with lock:
            if path.is_file():
                os.utime(path)
                return path
            cache.mkdir(exist_ok=True)
            temporary = path.with_suffix(".tmp")
            try:
                make(temporary)
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
        files = sorted(
            cache.glob(f"{name}.*.wav"), key=lambda item: item.stat().st_mtime, reverse=True
        )
        for old in files[_KEPT:]:
            old.unlink(missing_ok=True)
        return path
