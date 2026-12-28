# Copyright (c) 2026 anyplan75. All rights reserved.
"""모든 곡 데이터를 담는 표준 스키마(project.json).

파일 경로는 윈도우에서도 그대로 쓸 수 있게 곡 폴더 기준의 상대 경로와 `/`로 적습니다.
"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

SCHEMA_VERSION = 2

StemId = Literal["vocals", "drums", "bass", "guitar", "piano", "other"]

STEM_NAMES: dict[StemId, str] = {
    "vocals": "보컬",
    "drums": "드럼",
    "bass": "베이스",
    "guitar": "기타",
    "piano": "피아노",
    "other": "그 외",
}

TechniqueKind = Literal[
    "bend", "release", "slide", "vibrato", "hammer_on", "pull_off", "palm_mute", "ghost"
]
LinkKind = Literal["slide", "hammer_on", "pull_off"]

ProcessingStatus = Literal["queued", "separating", "analyzing", "completed", "failed"]

UNFINISHED_STATUSES: frozenset[str] = frozenset({"queued", "separating", "analyzing"})
UNFINISHED_TRANSCRIPTION: frozenset[str] = frozenset({"queued", "running"})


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


class NoteTechnique(SchemaModel):
    kind: TechniqueKind
    start_sec: float
    end_sec: float
    # 소리에서 얻은 근거가 얼마나 뚜렷한지(0~1)
    confidence: float
    # 벤딩으로 올라간 폭이나 비브라토의 깊이(반음)
    semitones: float = 0.0


class PerformedNote(SchemaModel):
    """음표 하나. 시각은 원곡 기준의 실제 초입니다.

    악보, 타브, 미디는 모두 이 값에서 만듭니다. 음높이 곡선은 `pitch`에서 벗어난 반음으로
    적어, 음을 옮기거나 이조해도 그대로 쓸 수 있습니다.
    """

    id: int
    start_sec: float
    end_sec: float
    pitch: int = Field(ge=0, le=127)
    velocity: int = Field(ge=1, le=127)
    # (시각, 벗어난 반음). 비어 있으면 음높이가 변하지 않습니다.
    pitch_curve: list[tuple[float, float]] = Field(default_factory=list)
    techniques: list[NoteTechnique] = Field(default_factory=list)
    # 앞 음에서 새로 튕기지 않고 이어지는 방법
    link: LinkKind | None = None
    # 0이 가장 높은 줄
    string: int | None = None
    fret: int | None = None
    hand: Literal["left", "right"] | None = None

    def technique(self, kind: TechniqueKind) -> NoteTechnique | None:
        return next((item for item in self.techniques if item.kind == kind), None)


class PedalPress(SchemaModel):
    start_sec: float
    end_sec: float
    confidence: float


class Performance(SchemaModel):
    """악기 하나의 연주 내용."""

    stem_id: StemId
    notes: list[PerformedNote] = Field(default_factory=list)
    pedal: list[PedalPress] = Field(default_factory=list)
    # 음표가 없다면 그 이유
    empty_reason: str | None = None


class ExportedFile(SchemaModel):
    id: str
    name: str
    # 전체를 담은 파일이면 null
    stem_id: StemId | None = None
    # 만들지 못했다면 path가 null이고 reason에 이유가 있습니다.
    path: str | None = None
    reason: str | None = None


class MidiFile(ExportedFile):
    note_count: int = 0
    # 0이 아닌 피치 벤드 메시지 수
    pitch_bend_count: int = 0
    # 페달을 밟은 횟수(CC64)
    sustain_count: int = 0
    # GM 드럼 번호별 타격 수
    drum_counts: dict[int, int] = Field(default_factory=dict)


class ScoreFile(ExportedFile):
    format: Literal["gp5", "musicxml", "pdf"]


class SongFormMarker(SchemaModel):
    # 이름이나 위치를 고쳐도 바뀌지 않아, 다른 제품의 큐가 이 구간을 가리킬 수 있습니다.
    id: str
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


class Transcription(SchemaModel):
    """미디와 악보 만들기의 진행 상태. 믹서는 이 작업이 끝나지 않아도 쓸 수 있습니다."""

    status: Literal["none", "queued", "running", "completed", "failed"] = "none"
    progress: int = Field(default=0, ge=0, le=100)
    message: str = ""
    error: str | None = None
    seconds: float | None = None


class Project(SchemaModel):
    # 버전 1 파일은 그 뒤에 늘어난 칸이 기본값으로 채워집니다.
    schema_version: Literal[1, 2] = SCHEMA_VERSION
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
    performances: list[Performance] = Field(default_factory=list)
    midi: list[MidiFile] = Field(default_factory=list)
    scores: list[ScoreFile] = Field(default_factory=list)
    # 3단계에서 채웁니다.
    song_form: list[SongFormMarker] = Field(default_factory=list)
    processing: Processing = Field(default_factory=Processing)
    transcription: Transcription = Field(default_factory=Transcription)


class ProjectSummary(SchemaModel):
    id: str
    title: str
    created_at: datetime
    duration_sec: float
    processing: Processing
    transcription: Transcription

    @classmethod
    def from_project(cls, project: Project) -> ProjectSummary:
        return cls(
            id=project.id,
            title=project.title,
            created_at=project.created_at,
            duration_sec=project.audio.duration_sec,
            # 보내기를 기다리는 동안 작업이 값을 바꿔도 이 소식의 내용은 그대로여야 합니다.
            processing=project.processing.model_copy(),
            transcription=project.transcription.model_copy(),
        )
