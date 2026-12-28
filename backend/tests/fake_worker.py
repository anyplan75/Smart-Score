# Copyright (c) 2026 anyplan75. All rights reserved.
"""실제 모델 없이 작업 큐를 시험하는 대역 프로세스. 진짜 작업과 같은 형식의 소식을 보냅니다."""

import json
import os
import sys
from pathlib import Path

import numpy as np
import soundfile

source, device, mode = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
stems_dir = source.parent.parent / "stems"


def send(kind: str, **values: object) -> None:
    print(json.dumps({"type": kind, **values}), flush=True)


send("progress", status="separating", progress=1, message="분리 모델 준비 중")

if mode == "error":
    send("error", message="박자를 찾지 못했습니다.")
    sys.exit(1)

if mode == "crash-on-gpu" and device != "cpu":
    send("device", device="mps", fallback_reason=None)
    os._exit(134)

if mode == "always-crash":
    os._exit(134)

send("device", device="cpu" if device == "cpu" else "mps", fallback_reason=None)
send("progress", status="separating", progress=40, message="음원 분리 중")
stems_dir.mkdir(exist_ok=True)
stems = []
for name in ("vocals", "drums", "bass", "guitar", "piano", "other"):
    soundfile.write(str(stems_dir / f"{name}.wav"), np.zeros((4410, 2)), 44_100)
    stems.append({"id": name, "name": name, "path": f"stems/{name}.wav"})
send("separated", seconds=1.0, stems=stems)
send("progress", status="analyzing", progress=80, message="박자 분석 중")
send(
    "analyzed",
    seconds=1.0,
    analysis={
        "bpm": 120.0,
        "time_signature": {"numerator": 4, "denominator": 4},
        "key": {"tonic": "C", "mode": "major", "confidence": 0.9},
    },
    tempo_map=[{"time_sec": 0.0, "bpm": 120.0}],
    beats=[{"time_sec": 0.0, "position": 1}],
    chords=[{"start_sec": 0.0, "end_sec": 2.0, "symbol": "C"}],
)
