# Copyright (c) 2026 anyplan75. All rights reserved.
"""Demucs(htdemucs_6s)로 음원을 6개 스템으로 분리합니다."""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path
from typing import get_args

import soundfile
import torch
from demucs.api import Separator
from demucs.audio import convert_audio

from .device import DeviceRun, run_with_fallback
from .runtime import COMPAT_SEGMENT_SEC, Mode
from .schema import STEM_NAMES, Stem, StemId

logger = logging.getLogger("scoreforge.separation")

MODEL_NAME = "htdemucs_6s"
STEM_IDS: tuple[StemId, ...] = get_args(StemId)
_PEAK_LIMIT = 0.99


def separate(
    source: Path,
    stems_dir: Path,
    requested_device: str,
    on_progress: Callable[[float], None],
    on_device: Callable[[str, str | None], None],
    mode: Mode = "precision",
) -> DeviceRun[list[Stem]]:
    """스템을 WAV로 저장합니다. 진행률은 0~1로 알려 줍니다.

    일반 호환 모드는 소리를 짧은 구간으로 나눠 메모리를 덜 씁니다.
    """
    samples, sample_rate = soundfile.read(str(source), dtype="float32", always_2d=True)

    def run(device: str) -> tuple[dict[str, torch.Tensor], int]:
        furthest = 0.0

        def report(event: dict) -> None:
            nonlocal furthest
            if event["state"] == "end":
                furthest = max(furthest, event["segment_offset"] / event["audio_length"])
                on_progress(furthest)

        # 가속 장치에서 실패한 모델은 그 장치에 남아 있어 CPU에서 다시 쓸 수 없으므로 매번 새로 만듭니다.
        # 일반 호환 모드는 구간을 짧게 나눠 한 번에 올리는 양을 줄입니다.
        options: dict[str, object] = {"device": device, "callback": report, "split": True}
        if mode == "compat":
            options["segment"] = COMPAT_SEGMENT_SEC
            options["jobs"] = 1
        model = Separator(MODEL_NAME, **options)
        audio = convert_audio(
            torch.from_numpy(samples.T), sample_rate, model.samplerate, model.audio_channels
        )
        _, stems = model.separate_tensor(audio)
        stems = {name: stem.cpu() for name, stem in stems.items()}
        if not all(torch.isfinite(stem).all() for stem in stems.values()):
            # 가속 장치에서 숫자가 깨지면 소리가 망가지므로 실패로 보고 CPU로 다시 돌립니다.
            raise RuntimeError("분리 결과에 잘못된 값이 있습니다.")
        return stems, model.samplerate

    outcome = run_with_fallback(run, requested_device, on_device)
    stems, model_rate = outcome.result
    saved = _save_stems(stems, stems_dir, model_rate)
    on_progress(1.0)
    return DeviceRun(saved, outcome.device, outcome.fallback_reason)


def _save_stems(stems: dict[str, torch.Tensor], stems_dir: Path, sample_rate: int) -> list[Stem]:
    stems_dir.mkdir(parents=True, exist_ok=True)
    # 16비트로 저장할 때 소리가 찌그러지지 않게 줄이되, 6개를 같은 비율로 줄여 균형을 지킵니다.
    peak = max(float(stem.abs().max()) for stem in stems.values())
    gain = min(1.0, _PEAK_LIMIT / peak) if peak > 0 else 1.0
    if gain < 1.0:
        logger.info("스템 음량을 똑같이 %.2f배로 줄여 저장합니다.", gain)

    saved: list[Stem] = []
    for stem_id in STEM_IDS:
        path = stems_dir / f"{stem_id}.wav"
        soundfile.write(str(path), (stems[stem_id] * gain).T.numpy(), sample_rate, subtype="PCM_16")
        saved.append(
            Stem(id=stem_id, name=STEM_NAMES[stem_id], path=f"{stems_dir.name}/{path.name}")
        )
    return saved
