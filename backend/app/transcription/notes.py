# Copyright (c) 2026 anyplan75. All rights reserved.
"""악기 모듈이 함께 쓰는 음표 자료형."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from ..schema import LinkKind, TechniqueKind


@dataclass(frozen=True)
class Technique:
    kind: TechniqueKind
    start: float
    end: float
    # 0~1. 소리에서 얻은 근거가 얼마나 뚜렷한지
    confidence: float
    # 벤딩으로 올라간 폭이나 비브라토의 깊이(반음)
    semitones: float = 0.0


@dataclass
class Note:
    start: float
    end: float
    pitch: int
    velocity: int
    # (시각, pitch에서 벗어난 반음). 비어 있으면 음높이가 변하지 않습니다.
    curve: list[tuple[float, float]] = field(default_factory=list)
    techniques: list[Technique] = field(default_factory=list)
    link: LinkKind | None = None
    # 0이 가장 높은 줄
    string: int | None = None
    fret: int | None = None
    hand: Literal["left", "right"] | None = None

    @property
    def duration(self) -> float:
        return self.end - self.start

    def technique(self, kind: TechniqueKind) -> Technique | None:
        return next((item for item in self.techniques if item.kind == kind), None)


@dataclass(frozen=True)
class PedalPress:
    start: float
    end: float
    confidence: float


@dataclass
class Part:
    notes: list[Note]
    pedal: list[PedalPress] = field(default_factory=list)


def group_onsets(notes: list[Note], tolerance: float = 0.05) -> list[list[Note]]:
    """거의 동시에 시작하는 음(화음)을 묶습니다."""
    groups: list[list[Note]] = []
    for note in sorted(notes, key=lambda item: (item.start, item.pitch)):
        if groups and note.start - groups[-1][0].start <= tolerance:
            groups[-1].append(note)
        else:
            groups.append([note])
    return groups
