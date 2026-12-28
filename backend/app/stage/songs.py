# Copyright (c) 2026 anyplan75. All rights reserved.
"""팀원 화면에 필요한 만큼만 추린 곡 정보. 파일 위치나 고친 기록은 보내지 않습니다."""

from __future__ import annotations

from pydantic import BaseModel

from ..schema import (
    STEM_NAMES,
    Beat,
    MeterPoint,
    Project,
    SongFormMarker,
    StemId,
    TempoPoint,
    TimeSignature,
)


class SongCard(BaseModel):
    title: str
    duration_sec: float
    # 음표나 구간을 고치면 달라집니다. 팀원 기기는 이 값이 바뀌면 악보를 다시 받습니다.
    version: str
    # 스마트큐가 이 곡을 부를 때 쓰는 이름. 없으면 null입니다.
    cue_id: str | None = None


class StagePart(BaseModel):
    stem_id: StemId
    name: str
    note_count: int
    # 악보가 없다면 그 이유
    empty_reason: str | None


class StageSong(SongCard):
    id: str
    bpm: float
    time_signature: TimeSignature
    tempo_map: list[TempoPoint]
    meters: list[MeterPoint]
    beats: list[Beat]
    song_form: list[SongFormMarker]
    parts: list[StagePart]


def card_of(project: Project) -> SongCard:
    return SongCard(
        title=project.title,
        duration_sec=project.audio.duration_sec,
        version=f"{project.edits.revision}-{project.transcription.seconds}",
        cue_id=project.cue_id,
    )


def stage_song(project: Project) -> StageSong | None:
    """분석이 끝나지 않은 곡은 박이 없어 함께 넘길 수 없습니다."""
    if project.analysis is None:
        return None
    return StageSong(
        **dict(card_of(project)),
        id=project.id,
        bpm=project.analysis.bpm,
        time_signature=project.analysis.time_signature,
        tempo_map=project.tempo_map,
        meters=project.meters,
        beats=project.beats,
        song_form=project.song_form,
        parts=[
            StagePart(
                stem_id=item.stem_id,
                name=STEM_NAMES[item.stem_id],
                note_count=len(item.notes),
                empty_reason=item.empty_reason,
            )
            for item in project.performances
        ],
    )
