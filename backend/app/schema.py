# Copyright (c) 2026 anyplan75. All rights reserved.
"""모든 곡 데이터를 담는 표준 스키마(project.json).

파일 경로는 윈도우에서도 그대로 쓸 수 있게 곡 폴더 기준의 상대 경로와 `/`로 적습니다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 1

StemId = Literal["vocals", "drums", "bass", "guitar", "piano", "other"]

STEM_NAMES: dict[StemId, str] = {
    "vocals": "보컬",
    "drums": "드럼",
    "bass": "베이스",
    "guitar": "기타",
    "piano": "피아노",
    "other": "그 외",
}

ProcessingStatus = Literal["queued", "separating", "analyzing", "completed", "failed"]

UNFINISHED_STATUSES: frozenset[str] = frozenset({"queued", "separating", "analyzing"})


def utc_now() -> datetime:
    return datetime.now(UTC)


class SchemaModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class AudioSource(SchemaModel):
    path: str
    original_name: str
    format: Literal["mp3", "wav", "flac"]
    duration_sec: float
    sample_rate: int
    channels: int
    size_bytes: int


class Stem(SchemaModel):
    id: StemId
    name: str
    path: str


class TempoPoint(SchemaModel):
    """이 시각부터 다음 항목 전까지의 템포."""

    time_sec: float
    bpm: float


class TimeSignature(SchemaModel):
    numerator: int
    denominator: int


class MusicalKey(SchemaModel):
    tonic: str
    mode: Literal["major", "minor"]
    confidence: float


class Beat(SchemaModel):
    time_sec: float
    # 마디 안에서 몇 번째 박인지(1이 첫 박)
    position: int


class Chord(SchemaModel):
    start_sec: float
    end_sec: float
    symbol: str


class Analysis(SchemaModel):
    bpm: float
    time_signature: TimeSignature
    key: MusicalKey


class MidiFile(SchemaModel):
    stem_id: StemId
    path: str


class ScoreFile(SchemaModel):
    name: str
    format: Literal["musicxml", "pdf"]
    path: str


class SongFormMarker(SchemaModel):
    cue_id: str | None = None
    time_sec: float
    label: str


class Processing(SchemaModel):
    status: ProcessingStatus = "queued"
    progress: int = Field(default=0, ge=0, le=100)
    message: str = "대기 중"
    error: str | None = None
    # 음원 분리에 실제로 쓴 장치
    device: Literal["cuda", "mps", "cpu"] | None = None
    # 가속 장치가 실패해 CPU로 바꿨다면 그 이유
    fallback_reason: str | None = None
    separation_sec: float | None = None
    analysis_sec: float | None = None


class Project(SchemaModel):
    schema_version: Literal[1] = SCHEMA_VERSION
    id: str
    cue_id: str | None = None
    title: str
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)
    audio: AudioSource
    stems: list[Stem] = Field(default_factory=list)
    analysis: Analysis | None = None
    tempo_map: list[TempoPoint] = Field(default_factory=list)
    beats: list[Beat] = Field(default_factory=list)
    chords: list[Chord] = Field(default_factory=list)
    # 아래 세 칸은 이후 단계에서 채웁니다.
    midi: list[MidiFile] = Field(default_factory=list)
    scores: list[ScoreFile] = Field(default_factory=list)
    song_form: list[SongFormMarker] = Field(default_factory=list)
    processing: Processing = Field(default_factory=Processing)


class ProjectSummary(SchemaModel):
    id: str
    title: str
    created_at: datetime
    duration_sec: float
    processing: Processing

    @classmethod
    def from_project(cls, project: Project) -> ProjectSummary:
        return cls(
            id=project.id,
            title=project.title,
            created_at=project.created_at,
            duration_sec=project.audio.duration_sec,
            # 보내기를 기다리는 동안 작업이 값을 바꿔도 이 소식의 내용은 그대로여야 합니다.
            processing=project.processing.model_copy(),
        )
