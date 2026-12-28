# Copyright (c) 2026 anyplan75. All rights reserved.
"""화면에 그릴 악보 데이터. 내보내는 악보와 같은 방법으로 마디와 음표 길이를 정합니다."""

from __future__ import annotations

from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from fastapi import HTTPException
from pydantic import BaseModel

from .export.layout import (
    Staff,
    Symbol,
    bar_span,
    chord_place,
    section_bar,
    split_staves,
    write_staff,
)
from .export.spelling import key_fifths, unplayable_text
from .harmony import prefers_flats, transpose_chord, transpose_key
from .schema import STEM_NAMES, Chord, Performance, PerformedNote, Project, StemId
from .timeline import Timeline
from .transcription.fretboard import BASS, GUITAR, Fretboard, refinger

# 표준 조율에서 줄마다 옮기는 반음. 높은 줄부터 적습니다.
TUNINGS: dict[StemId, dict[str, tuple[int, ...]]] = {
    "guitar": {
        "standard": (0, 0, 0, 0, 0, 0),
        "half_down": (-1, -1, -1, -1, -1, -1),
        "whole_down": (-2, -2, -2, -2, -2, -2),
        "drop_d": (0, 0, 0, 0, 0, -2),
        "drop_c": (-2, -2, -2, -2, -2, -4),
        "dadgad": (-2, -2, 0, 0, 0, -2),
    },
    "bass": {
        "standard": (0, 0, 0, 0),
        "half_down": (-1, -1, -1, -1),
        "whole_down": (-2, -2, -2, -2),
        "drop_d": (0, 0, 0, -2),
        "drop_c": (-2, -2, -2, -4),
        # 낮은 B줄을 더한 5현
        "five": (0, 0, 0, 0),
    },
}
TuningName = Literal["standard", "half_down", "whole_down", "drop_d", "drop_c", "dadgad", "five"]
# 손 모양이 통째로 옮겨 가는 조율에서만 코드 이름이 바뀝니다.
_CHORD_SHIFT = {"half_down": -1, "whole_down": -2, "drop_c": -2}
_BOARDS: dict[StemId, Fretboard] = {"guitar": GUITAR, "bass": BASS}
_LOW_B = 23


class ViewNote(BaseModel):
    id: int
    pitch: int
    string: int | None
    # 카포를 0으로 센 프렛
    fret: int | None
    link: str | None
    bend: float
    release: bool
    vibrato: bool
    palm_mute: bool
    ghost: bool


class ViewSymbol(BaseModel):
    time_sec: float
    # 온음표 1, 4분음표 4
    base: int
    dotted: bool
    triplet: bool
    notes: list[ViewNote]
    from_previous: bool
    into_next: bool
    text: str | None


class ViewStaff(BaseModel):
    kind: str
    clef: str
    bars: list[list[ViewSymbol]]


class ViewPart(BaseModel):
    stem_id: StemId
    name: str
    # 개방현 미디 번호(높은 줄부터). 타브가 없으면 비어 있습니다.
    strings: list[int]
    capo: int
    unplayable: int
    note_count: int
    staves: list[ViewStaff]


class ViewBar(BaseModel):
    start_sec: float
    end_sec: float
    numerator: int
    denominator: int
    fifths: int
    minor: bool


class ViewChord(BaseModel):
    bar: int
    # 마디 처음부터의 위치(0~1)
    place: float
    time_sec: float
    symbol: str


class ViewSection(BaseModel):
    id: str
    bar: int
    label: str


class ScoreView(BaseModel):
    bars: list[ViewBar]
    chords: list[ViewChord]
    sections: list[ViewSection]
    parts: list[ViewPart]


@dataclass(frozen=True)
class Setup:
    """연주자 한 사람의 악기 상태. 소리 나는 음은 바꾸지 않습니다."""

    capo: int = 0
    tuning: str = "standard"


def view_score(project: Project, stems: list[StemId], capo: int, tuning: TuningName) -> ScoreView:
    """악기를 하나만 고르면 카포와 조율에 맞춘 운지와 코드로 돌려줍니다."""
    if project.analysis is None:
        raise HTTPException(409, "음원 분석이 끝난 뒤에 볼 수 있습니다.")
    setups: dict[StemId, Setup] = {}
    if len(stems) == 1 and stems[0] in TUNINGS:
        if tuning not in TUNINGS[stems[0]]:
            raise HTTPException(422, "이 악기에 없는 조율입니다.")
        setups[stems[0]] = Setup(capo, tuning)
    return build_score(project, stems, setups)


def build_score(project: Project, stems: list[StemId], setups: dict[StemId, Setup]) -> ScoreView:
    if project.analysis is None:
        raise ValueError("분석이 끝나지 않은 곡입니다.")
    timeline = Timeline(
        project.beats, project.meters or project.analysis.time_signature, project.analysis.bpm
    )
    # 악기를 바꿔 보아도 마디 번호가 같도록 곡 전체의 음표로 범위를 정합니다.
    span = bar_span(project.performances, timeline)
    fifths = key_fifths(project.analysis.key)
    bars = []
    for index in range(span.count):
        number = span.first + index
        signature = timeline.signature(number)
        bars.append(
            ViewBar(
                start_sec=round(timeline.time_at(timeline.bar_start(number)), 4),
                end_sec=round(timeline.time_at(timeline.bar_start(number + 1)), 4),
                numerator=signature.numerator,
                denominator=signature.denominator,
                fifths=fifths,
                minor=project.analysis.key.mode == "minor",
            )
        )
    parts = []
    for performance in project.performances:
        if performance.stem_id not in stems or not performance.notes:
            continue
        setup = setups.get(performance.stem_id, Setup())
        board = fretboard(performance.stem_id, setup)
        notes = performance.notes
        if board is not None and setup != Setup():
            notes = refinger(notes, board)
            performance = performance.model_copy(update={"notes": notes})
        staves = []
        for staff in split_staves(performance):
            written = write_staff(performance, staff, timeline, span)
            staves.append(_view_staff(staff, written, timeline, span.first, fifths, performance))
        parts.append(
            ViewPart(
                stem_id=performance.stem_id,
                name=STEM_NAMES[performance.stem_id],
                strings=list(board.strings) if board else [],
                capo=setup.capo,
                unplayable=sum(item.fret is None for item in notes) if board else 0,
                note_count=len(notes),
                staves=staves,
            )
        )
    only = setups.get(stems[0], Setup()) if len(stems) == 1 else Setup()
    chords = []
    for chord in _shapes(project, only):
        bar, offset = chord_place(chord, timeline, span)
        if bar < span.count:
            length = timeline.bar_length(span.first + bar)
            chords.append(
                ViewChord(
                    bar=bar,
                    place=float(offset / length),
                    time_sec=chord.start_sec,
                    symbol=chord.symbol,
                )
            )
    sections = [
        ViewSection(id=marker.id, bar=section_bar(marker, timeline, span), label=marker.label)
        for marker in project.song_form
    ]
    return ScoreView(bars=bars, chords=chords, sections=sections, parts=parts)


def fretboard(stem_id: StemId, setup: Setup) -> Fretboard | None:
    """카포를 끼우면 카포 자리가 0프렛인 짧은 지판이 됩니다."""
    base = _BOARDS.get(stem_id)
    if base is None:
        return None
    shifts = TUNINGS[stem_id][setup.tuning]
    strings = [pitch + shift for pitch, shift in zip(base.strings, shifts, strict=True)]
    if setup.tuning == "five":
        strings.append(_LOW_B)
    return Fretboard(tuple(pitch + setup.capo for pitch in strings), base.frets - setup.capo)


def _shapes(project: Project, setup: Setup) -> list[Chord]:
    """실제로 잡는 손 모양의 코드 이름."""
    assert project.analysis is not None
    shift = -(setup.capo + _CHORD_SHIFT.get(setup.tuning, 0))
    if shift == 0:
        return project.chords
    flats = prefers_flats(transpose_key(project.analysis.key, shift))
    return [
        chord.model_copy(update={"symbol": transpose_chord(chord.symbol, shift, flats)})
        for chord in project.chords
    ]


def _view_staff(
    staff: Staff,
    bars: list[list[Symbol]],
    timeline: Timeline,
    first: int,
    fifths: int,
    performance: Performance,
) -> ViewStaff:
    fretted = performance.stem_id in _BOARDS

    def view(symbol: Symbol, start: Fraction) -> ViewSymbol:
        return ViewSymbol(
            time_sec=round(timeline.time_at(start + symbol.start), 4),
            base=symbol.base,
            dotted=symbol.is_dotted,
            triplet=symbol.is_triplet,
            notes=[_view_note(item) for item in symbol.notes],
            from_previous=symbol.from_previous,
            into_next=symbol.into_next,
            text=unplayable_text(symbol.notes, fifths)
            if fretted and not symbol.from_previous
            else None,
        )

    return ViewStaff(
        kind=staff.kind,
        clef=staff.clef,
        bars=[
            [view(symbol, timeline.bar_start(first + index)) for symbol in bar]
            for index, bar in enumerate(bars)
        ],
    )


def _view_note(note: PerformedNote) -> ViewNote:
    bends = [item.semitones for item in note.techniques if item.kind == "bend"]
    return ViewNote(
        id=note.id,
        pitch=note.pitch,
        string=note.string,
        fret=note.fret,
        link=note.link,
        bend=max(bends, default=0.0),
        release=note.technique("release") is not None,
        vibrato=note.technique("vibrato") is not None,
        palm_mute=note.technique("palm_mute") is not None,
        ghost=note.technique("ghost") is not None,
    )
