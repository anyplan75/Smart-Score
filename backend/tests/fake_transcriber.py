# Copyright (c) 2026 anyplan75. All rights reserved.
"""실제 모델 없이 악보 작업을 시험하는 대역 프로세스."""

import json
import os
import sys
from pathlib import Path

folder, mode, task = Path(sys.argv[1]), sys.argv[2], sys.argv[3]


def send(kind: str, **values: object) -> None:
    print(json.dumps({"type": kind, **values}), flush=True)


send("progress", status="running", progress=1, message="음표 찾을 준비 중")

if mode == "error":
    send("error", message="분리한 음원 파일이 없습니다. 곡을 다시 올려 주세요.")
    sys.exit(1)
if mode == "crash":
    os._exit(134)

(folder / "midi").mkdir(exist_ok=True)
(folder / "midi" / "all.mid").write_bytes(b"MThd")
send(
    "transcribed",
    seconds=1.0,
    revision=json.loads((folder / "project.json").read_text("utf-8"))["edits"]["revision"],
    song_form=[{"id": "a", "time_sec": 0.0, "label": "Intro"}],
    performances=None
    if task == "files"
    else [
        {
            "stem_id": "piano",
            "notes": [{"id": 1, "start_sec": 0.0, "end_sec": 1.0, "pitch": 60, "velocity": 90}],
        }
    ],
    midi=[
        {"id": "midi-all", "name": "전체 미디", "path": "midi/all.mid", "note_count": 1},
        {"id": "midi-drums", "name": "드럼 미디", "stem_id": "drums", "reason": "악기 소리가 없음"},
    ],
    scores=[{"id": "gp5", "name": "Guitar Pro", "format": "gp5", "path": "scores/score.gp5"}],
)
