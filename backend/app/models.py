# Copyright (c) 2026 anyplan75. All rights reserved.
"""학습 모델은 설치 묶음에 넣지 않고, 처음 실행할 때 공식 경로에서 받습니다."""

from __future__ import annotations

import logging
import os
import threading
from pathlib import Path

import httpx

from .pitch_model import PITCH_HASH, PITCH_URL, bundled_pitch_model
from .sound.synth import FONT_HASH, FONT_NAME, FONT_URL
from .sound.synth import installed_font as muse_font

logger = logging.getLogger("scoreforge.models")

# Demucs가 htdemucs_6s를 받는 곳. demucs.hf의 이름 규칙과 같습니다.
_DEMUCS_REPO = "adefossez/HTDemucs-6s"
_DEMUCS_FILES = ("htdemucs_6s.yaml", "5c90dfd2.safetensors")
# 음성 안내. sound/voice.py와 같은 판입니다.
_VOICE_REPO = "onnx-community/Kokoro-82M-v1.0-ONNX"
_VOICE_REVISION = "1939ad2a8e416c0acfeecc08a694d14ef25f2231"
_VOICE_FILES = ("onnx/model_quantized.onnx", "voices/af_heart.bin", "tokenizer.json")


class ModelPrep:
    """서버를 켤 때 없는 모델을 받고, 진행률을 화면에 알려 줍니다."""

    def __init__(self, model_dir: Path) -> None:
        self._model_dir = model_dir
        self._lock = threading.Lock()
        self._thread: threading.Thread | None = None
        self.state = "waiting"
        self.progress = 0
        self.message = "모델 확인 중"
        self.error: str | None = None

    def snapshot(self) -> dict[str, object]:
        with self._lock:
            return {
                "state": self.state,
                "progress": self.progress,
                "message": self.message,
                "error": self.error,
            }

    def start(self) -> None:
        with self._lock:
            if self._thread and self._thread.is_alive():
                return
            self.state = "running"
            self.progress = 0
            self.message = "모델 확인 중"
            self.error = None
            self._thread = threading.Thread(target=self._run, name="model-prep", daemon=True)
            self._thread.start()

    def _run(self) -> None:
        try:
            self._prepare()
        except Exception:
            logger.exception("모델을 준비하지 못했습니다.")
            self._fail("모델을 내려받지 못했습니다. 인터넷 연결을 확인해 주세요.")

    def _prepare(self) -> None:
        os.environ["HF_HOME"] = str(self._model_dir)
        os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
        steps = [("분리 모델", self._demucs), ("음성 안내 모델", self._voice)]
        pitch = self._model_dir / "basic-pitch" / "nmp.onnx"
        if bundled_pitch_model() is None and not pitch.is_file():
            steps.append(("음 찾기 모델", self._pitch))
        if muse_font() is None:
            steps.append(("악기 소리", self._font))
        for index, (name, task) in enumerate(steps):
            self._set(int(index / len(steps) * 100), f"{name} 확인 중")
            task(index, len(steps), name)
        self._set(100, "모델 준비됨", state="ready")

    def _demucs(self, index: int, total: int, name: str) -> None:
        self._hub_files(_DEMUCS_REPO, _DEMUCS_FILES, None, index, total, name)

    def _voice(self, index: int, total: int, name: str) -> None:
        self._hub_files(_VOICE_REPO, _VOICE_FILES, _VOICE_REVISION, index, total, name)

    def _hub_files(
        self,
        repo: str,
        files: tuple[str, ...],
        revision: str | None,
        index: int,
        total: int,
        name: str,
    ) -> None:
        from huggingface_hub import hf_hub_download

        cache = self._model_dir / "hub"
        for number, filename in enumerate(files):
            self._set(
                int((index + number / len(files)) / total * 100),
                f"{name} 내려받는 중",
            )
            hf_hub_download(repo, filename, revision=revision, cache_dir=cache)

    def _pitch(self, index: int, total: int, name: str) -> None:
        import hashlib

        target = self._model_dir / "basic-pitch" / "nmp.onnx"
        if target.is_file():
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".tmp")
        digest = hashlib.sha256()
        received = 0
        try:
            with (
                httpx.stream("GET", PITCH_URL, follow_redirects=True, timeout=30) as response,
                temporary.open("wb") as file,
            ):
                response.raise_for_status()
                expected = int(response.headers.get("content-length") or 0)
                for chunk in response.iter_bytes():
                    digest.update(chunk)
                    file.write(chunk)
                    received += len(chunk)
                    if expected:
                        part = received / expected
                        self._set(int((index + part) / total * 100), f"{name} 내려받는 중")
        except (httpx.HTTPError, OSError):
            temporary.unlink(missing_ok=True)
            raise
        if digest.hexdigest() != PITCH_HASH:
            temporary.unlink(missing_ok=True)
            raise OSError("내려받은 음 찾기 모델이 올바르지 않습니다.")
        os.replace(temporary, target)

    def _font(self, index: int, total: int, name: str) -> None:
        import hashlib

        target = self._model_dir / "sounds" / FONT_NAME
        if target.is_file():
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary = target.with_suffix(".tmp")
        digest = hashlib.sha256()
        received = 0
        try:
            with (
                httpx.stream("GET", FONT_URL, follow_redirects=True, timeout=30) as response,
                temporary.open("wb") as file,
            ):
                response.raise_for_status()
                expected = int(response.headers.get("content-length") or 0)
                for chunk in response.iter_bytes():
                    digest.update(chunk)
                    file.write(chunk)
                    received += len(chunk)
                    if expected:
                        part = received / expected
                        self._set(int((index + part) / total * 100), f"{name} 내려받는 중")
        except (httpx.HTTPError, OSError):
            temporary.unlink(missing_ok=True)
            raise
        if digest.hexdigest() != FONT_HASH:
            temporary.unlink(missing_ok=True)
            raise OSError("내려받은 악기 소리 파일이 올바르지 않습니다.")
        os.replace(temporary, target)

    def _set(self, progress: int, message: str, state: str = "running") -> None:
        with self._lock:
            self.state = state
            self.progress = max(0, min(100, progress))
            self.message = message

    def _fail(self, message: str) -> None:
        with self._lock:
            self.state = "failed"
            self.message = message
            self.error = message
