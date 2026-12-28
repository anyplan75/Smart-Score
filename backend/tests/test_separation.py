# Copyright (c) 2026 anyplan75. All rights reserved.
from __future__ import annotations

import numpy as np
import soundfile
import torch

from app import device, separation


class StickySeparator:
    """실제 Demucs처럼, 가속 장치에서 한 번 실패한 모델은 CPU로 바꿔도 계속 실패합니다."""

    samplerate = 44_100
    audio_channels = 2

    def __init__(self, name: str, device: str, callback, **_options: object) -> None:
        self.stuck = device == "mps"
        self.callback = callback

    def separate_tensor(self, audio: torch.Tensor):
        if self.stuck:
            raise RuntimeError("MPS backend out of memory")
        self.callback({"state": "end", "segment_offset": 1, "audio_length": 2})
        return audio, {stem: audio * 0.5 for stem in separation.STEM_IDS}


def test_가속_장치가_실패하면_새_모델로_CPU에서_6개_스템을_저장한다(tmp_path, monkeypatch):
    monkeypatch.setattr(separation, "Separator", StickySeparator)
    monkeypatch.setattr(device, "_is_available", lambda name: name != "cuda")
    monkeypatch.setattr(device, "_release_memory", lambda name: None)
    source = tmp_path / "source.wav"
    soundfile.write(str(source), np.full((44_100, 2), 0.2, dtype=np.float32), 44_100)

    outcome = separation.separate(
        source, tmp_path / "stems", "auto", lambda progress: None, lambda name, reason: None
    )

    assert (outcome.device, outcome.fallback_reason) == ("cpu", "MPS 실행 실패")
    assert [stem.id for stem in outcome.result] == list(separation.STEM_IDS)
    for stem in outcome.result:
        samples, rate = soundfile.read(str(tmp_path / stem.path))
        assert rate == 44_100
        assert samples.shape == (44_100, 2)
