# Copyright (c) 2026 anyplan75. All rights reserved.
"""다음 구간을 알리는 음성 조각("Chorus", "2", "3" 등)을 만듭니다.

Kokoro 음성 모델(Apache-2.0)을 씁니다. 읽을 낱말이 정해져 있어 발음 기호를 직접 적어 두었고,
글자를 발음으로 바꾸는 프로그램은 필요하지 않습니다.
"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

import httpx
import numpy as np
import soundfile

from .synth import SoundUnavailable

logger = logging.getLogger("scoreforge.sound")

_REPOSITORY = "onnx-community/Kokoro-82M-v1.0-ONNX"
_REVISION = "1939ad2a8e416c0acfeecc08a694d14ef25f2231"
_FILES = ("onnx/model_quantized.onnx", "voices/af_heart.bin", "tokenizer.json")
_RATE = 24_000
_LOUDNESS = 0.16

# 낱말마다의 발음 기호. 구간 이름은 song_form.SECTION_NAMES와 같아야 합니다.
WORDS = {
    "Intro": "ˈɪntɹO", "Verse": "vˈɜɹs", "Pre-Chorus": "pɹˈikˌɔɹəs", "Chorus": "kˈɔɹəs",
    "Post-Chorus": "pˈOstkˌɔɹəs", "Bridge": "bɹˈɪʤ", "Interlude": "ˈɪntəɹlˌud", "Solo": "sˈOlO",
    "Instrumental": "ˌɪnstɹəmˈɛntᵊl", "Breakdown": "bɹˈAkdˌWn", "Hook": "hˈʊk", "Tag": "tˈæɡ",
    "Vamp": "vˈæmp", "Ending": "ˈɛndɪŋ", "Outro": "ˈWtɹO",
    "1": "wˈʌn", "2": "tˈu", "3": "θɹˈi", "4": "fˈɔɹ", "5": "fˈIv", "6": "sˈɪks",
    "7": "sˈɛvən", "8": "ˈAt", "9": "nˈIn", "10": "tˈɛn", "11": "ᵻlˈɛvən", "12": "twˈɛlv",
    "13": "θˌɜɹtˈin", "14": "fˌɔɹtˈin", "15": "fˌɪftˈin",
}  # fmt: skip
# 박이 짧은 빠른 곡에서는 빨리 읽은 조각을 씁니다.
SPEEDS = {"normal": 1.0, "fast": 1.45}


class VoiceGuide:
    def __init__(self, model_dir: Path) -> None:
        self._model_dir = model_dir
        self._clips = model_dir / "voice-clips"
        self._lock = threading.Lock()
        self._session = None
        self._style = np.zeros(0)
        self._vocabulary: dict[str, int] = {}

    def clip(self, word: str, speed: str) -> Path:
        path = self._clips / f"{word}-{speed}.wav"
        with self._lock:
            if not path.is_file():
                samples = self._speak(WORDS[word], SPEEDS[speed])
                self._clips.mkdir(parents=True, exist_ok=True)
                soundfile.write(path, samples, _RATE, subtype="PCM_16")
        return path

    def _speak(self, phonemes: str, speed: float) -> np.ndarray:
        self._load()
        assert self._session is not None
        tokens = [self._vocabulary[symbol] for symbol in phonemes + "."]
        (samples,) = self._session.run(
            None,
            {
                "input_ids": np.array([[0, *tokens, 0]]),
                "style": self._style[len(tokens)],
                "speed": np.array([speed], np.float32),
            },
        )
        return _trim(samples.ravel())

    def _load(self) -> None:
        if self._session is not None:
            return
        import onnxruntime
        from huggingface_hub import hf_hub_download

        try:
            model, voice, tokenizer = (
                hf_hub_download(
                    _REPOSITORY, name, revision=_REVISION, cache_dir=self._model_dir / "hub"
                )
                for name in _FILES
            )
        except (OSError, ValueError, httpx.HTTPError) as error:
            logger.warning("음성 안내 모델을 내려받지 못했습니다: %s", error)
            raise SoundUnavailable(
                "음성 안내를 내려받지 못했습니다. 인터넷 연결을 확인해 주세요."
            ) from None
        self._vocabulary = json.loads(Path(tokenizer).read_text("utf-8"))["model"]["vocab"]
        self._style = np.fromfile(voice, np.float32).reshape(-1, 1, 256)
        self._session = onnxruntime.InferenceSession(model, providers=["CPUExecutionProvider"])


def _trim(samples: np.ndarray) -> np.ndarray:
    """박에 바로 맞출 수 있게 앞뒤의 빈 소리를 자르고 크기를 맞춥니다."""
    loud = np.flatnonzero(np.abs(samples) > 0.03 * np.abs(samples).max())
    samples = samples[loud[0] : loud[-1] + 1].copy()
    fade = _RATE // 200
    samples[:fade] *= np.linspace(0, 1, fade)
    samples[-fade:] *= np.linspace(1, 0, fade)
    gain = _LOUDNESS / float(np.sqrt((samples**2).mean()))
    return samples * min(gain, 0.95 / float(np.abs(samples).max()))
