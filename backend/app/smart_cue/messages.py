# Copyright (c) 2026 anyplan75. All rights reserved.
"""스마트 큐 허브로 보내는 곡 소식.

SONG_MAP은 박과 구간이 적힌 표이고, SONG_STATE는 "허브 시각 T에 곡의 몇 초였다"는 기준점입니다.
받는 제품은 이 둘로 다음 박의 시각을 스스로 계산하므로 박마다 신호를 보내지 않습니다.
"""

from __future__ import annotations

from bisect import bisect_right

from ..schema import MeterPoint, Project
from ..stage.session import Transport

Message = dict[str, object]

# 박 시각은 천분의 일 초로 저장되므로 그만큼은 같은 때로 봅니다.
_SAME_SEC = 0.002


class SongMap:
    """한 곡의 박, 박자, 구간. 고친 내용을 저장할 때마다 새로 만듭니다."""

    def __init__(self, project: Project) -> None:
        if project.analysis is None:
            raise ValueError("분석이 끝나지 않은 곡에는 박이 없습니다.")
        self.song_id = project.id
        self._project = project
        self._bpm = project.analysis.bpm
        self._duration = project.audio.duration_sec
        self._times = [beat.time_sec for beat in project.beats]
        self._positions = [beat.position for beat in project.beats]
        self._bars = [beat.time_sec for beat in project.beats if beat.position == 1]
        self._meters = project.meters or [
            MeterPoint(time_sec=0.0, **project.analysis.time_signature.model_dump())
        ]

    def message(self) -> Message:
        project = self._project
        return {
            "type": "SONG_MAP",
            "songId": project.id,
            "mapVersion": project.edits.revision,
            "title": project.title,
            "durationSec": self._duration,
            "bpm": self._bpm,
            "beats": [
                {"timeSec": beat.time_sec, "position": beat.position} for beat in project.beats
            ],
            "meters": [
                {
                    "timeSec": meter.time_sec,
                    "numerator": meter.numerator,
                    "denominator": meter.denominator,
                }
                for meter in self._meters
            ],
            "sections": [
                {
                    "id": marker.id,
                    "cueId": marker.cue_id,
                    "timeSec": marker.time_sec,
                    "label": marker.label,
                }
                for marker in project.song_form
            ],
        }

    def state(self, transport: Transport, moment: float) -> tuple[Message, float]:
        """지금의 재생 상태와 그 기준 시각(세션 시각). 소리가 곧 시작할 참이면 시작하는 때를 씁니다."""
        at = max(moment, transport.at) if transport.playing else moment
        position = min(self._duration, transport.position_at(at))
        time = position + _SAME_SEC
        meter = [item for item in self._meters if item.time_sec <= time or item is self._meters[0]]
        tempo = [item.bpm for item in self._project.tempo_map if item.time_sec <= time]
        beat = bisect_right(self._times, time) - 1
        loop = transport.loop
        return {
            "type": "SONG_STATE",
            "songId": self.song_id,
            "mapVersion": self._project.edits.revision,
            "playing": transport.playing,
            "positionSec": round(position, 4),
            "rate": 1,
            "loop": loop and {"startSec": loop.start, "endSec": loop.end},
            "bpm": tempo[-1] if tempo else self._bpm,
            "meter": {"numerator": meter[-1].numerator, "denominator": meter[-1].denominator},
            "bar": bisect_right(self._bars, time),
            "beat": self._positions[beat] if beat >= 0 else None,
        }, at
