# Copyright (c) 2026 anyplan75. All rights reserved.
"""실제 연주 시각을 악보의 음표 길이로 맞춥니다. MusicXML과 Guitar Pro가 함께 씁니다."""

from __future__ import annotations

from bisect import bisect_right
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from typing import Literal

from ..schema import Chord, Performance, PerformedNote, SongFormMarker
from ..timeline import Timeline

_QUARTER = Fraction(1)
_SIXTEENTH = Fraction(1, 4)
_THIRTY_SECOND = Fraction(1, 8)
_TRIPLET = Fraction(1, 3)

# 점음표까지 포함한 음표 길이(4분음표 기준)
_PLAIN = [Fraction(n, 8) for n in (32, 24, 16, 12, 8, 6, 4, 3, 2, 1)]

# 이보다 짧은 화음 시차는 한꺼번에 친 것으로 적습니다.
_CHORD_SEC = 0.05
# 다음 음까지의 빈틈이 이보다 작으면 쉼표 없이 이어 적습니다.
_SMALL_GAP = Fraction(1, 2)
# 음역이 이 두 음을 모두 넘으면 높은음자리와 낮은음자리에 나누어 적습니다.
_LOW, _MIDDLE_C, _HIGH = 48, 60, 72


@dataclass(frozen=True)
class Symbol:
    """음표나 쉼표 하나. notes가 비어 있으면 쉼표입니다."""

    # 마디 처음부터의 위치와 길이(4분음표 기준)
    start: Fraction
    length: Fraction
    notes: tuple[PerformedNote, ...] = ()
    from_previous: bool = False
    into_next: bool = False

    @property
    def is_triplet(self) -> bool:
        return self.length.denominator % 3 == 0

    @property
    def written(self) -> Fraction:
        """셋잇단표를 떼고 본 음표 길이."""
        return self.length * Fraction(3, 2) if self.is_triplet else self.length

    @property
    def is_dotted(self) -> bool:
        return self.written.numerator == 3

    @property
    def base(self) -> int:
        """온음표는 1, 4분음표는 4, 32분음표는 32."""
        plain = self.written / Fraction(3, 2) if self.is_dotted else self.written
        return int(4 / plain)


Bar = list[Symbol]


@dataclass(frozen=True)
class Staff:
    """오선이나 타브 하나에 적을 음표."""

    # staff는 큰 악보 하나, right와 left는 양손, tab은 타브, drums는 타악기 보표입니다.
    kind: Literal["staff", "right", "left", "tab", "drums"]
    clef: Literal["treble", "bass", "treble8vb", "bass8vb", "tab", "percussion"]
    notes: list[PerformedNote]


@dataclass(frozen=True)
class Span:
    """악보가 담는 마디 범위. 첫 박보다 앞선 음이 있으면 first가 음수입니다."""

    first: int
    count: int


def bar_span(performances: Iterable[Performance], timeline: Timeline) -> Span:
    notes = [note for item in performances for note in item.notes]
    if not notes:
        return Span(0, 1)
    begin = timeline.quarter_at(min(note.start_sec for note in notes))
    finish = timeline.quarter_at(max(note.start_sec for note in notes))
    first = min(0, timeline.bar_at(begin + 0.2))
    last = max(first, timeline.bar_at(finish + 0.05))
    return Span(first, last - first + 1)


def chord_place(chord: Chord, timeline: Timeline, span: Span) -> tuple[int, Fraction]:
    """코드를 적을 (악보의 마디 순서, 마디 안의 위치). 가장 가까운 박에 맞춥니다."""
    quarter = max(timeline.quarter_at(chord.start_sec), float(timeline.bar_start(span.first)))
    bar = timeline.bar_at(quarter)
    beat = timeline.beat_length(bar)
    offset = round((quarter - float(timeline.bar_start(bar))) / float(beat)) * beat
    if offset >= timeline.bar_length(bar):
        return bar + 1 - span.first, Fraction(0)
    return bar - span.first, offset


def section_bar(marker: SongFormMarker, timeline: Timeline, span: Span) -> int:
    """구간이 시작하는 악보의 마디 순서"""
    # 박에 맞춘 구간의 시작이 반올림 때문에 앞 마디로 가지 않게 조금 뒤를 봅니다.
    bar = timeline.bar_at(timeline.quarter_at(marker.time_sec) + 0.1) - span.first
    return min(max(bar, 0), span.count - 1)


def split_staves(performance: Performance) -> list[Staff]:
    """악기에 맞는 보표로 나눕니다."""
    notes = performance.notes
    match performance.stem_id:
        case "piano":
            return [
                Staff("right", "treble", [item for item in notes if item.hand != "left"]),
                Staff("left", "bass", [item for item in notes if item.hand == "left"]),
            ]
        case "guitar":
            return [Staff("staff", "treble8vb", notes), Staff("tab", "tab", notes)]
        case "bass":
            return [Staff("staff", "bass8vb", notes), Staff("tab", "tab", notes)]
        case "drums":
            return [Staff("drums", "percussion", notes)]
    pitches = sorted(item.pitch for item in notes)
    if performance.stem_id == "other" and pitches[0] < _LOW and pitches[-1] > _HIGH:
        return [
            Staff("right", "treble", [item for item in notes if item.pitch >= _MIDDLE_C]),
            Staff("left", "bass", [item for item in notes if item.pitch < _MIDDLE_C]),
        ]
    is_low = pitches[len(notes) // 2] < _MIDDLE_C - 3
    return [Staff("staff", "bass" if is_low else "treble", notes)]


def write_staff(
    performance: Performance, staff: Staff, timeline: Timeline, span: Span
) -> list[Bar]:
    return write_bars(
        staff.notes,
        timeline,
        span,
        one_voice=performance.stem_id in ("bass", "vocals"),
        percussive=performance.stem_id == "drums",
    )


@dataclass
class _Group:
    onset: float
    end: float
    notes: list[PerformedNote]


@dataclass(frozen=True)
class _Cell:
    """음표를 끊어 읽는 단위(대개 한 박). 위치는 악보 처음부터 셉니다."""

    index: int
    start: Fraction
    end: Fraction
    bar: int
    bar_start: Fraction
    bar_end: Fraction

    @property
    def length(self) -> Fraction:
        return self.end - self.start


class _Ruler:
    """악보 처음을 0으로 둔 마디와 박의 눈금."""

    def __init__(self, timeline: Timeline, span: Span) -> None:
        self.origin = timeline.bar_start(span.first)
        self.total = timeline.bar_start(span.first + span.count) - self.origin
        self.cells: list[_Cell] = []
        for bar in range(span.count):
            number = span.first + bar
            start = timeline.bar_start(number) - self.origin
            finish = timeline.bar_start(number + 1) - self.origin
            step = _cell_length(timeline, number)
            place = start
            while place < finish:
                end = min(finish, place + step)
                self.cells.append(_Cell(len(self.cells), place, end, bar, start, finish))
                place = end
        self._starts = [cell.start for cell in self.cells]

    def cell(self, position: float | Fraction) -> _Cell:
        return self.cells[max(0, bisect_right(self._starts, position) - 1)]


def write_bars(
    notes: list[PerformedNote],
    timeline: Timeline,
    span: Span,
    *,
    one_voice: bool = False,
    percussive: bool = False,
) -> list[Bar]:
    """음표를 마디로 나눕니다.

    one_voice: 한 번에 한 음만 내는 악기라 겹친 음을 화음으로 적지 않습니다.
    percussive: 울리는 길이가 의미 없는 악기라 박 안에서 다음 타격까지로 적습니다.
    """
    ruler = _Ruler(timeline, span)
    groups = _onset_groups(notes, timeline, float(ruler.origin))
    grids = _choose_grids(groups, ruler)

    slots: dict[Fraction, _Group] = {}
    for group in groups:
        start = min(max(Fraction(0), _snap(group.onset, grids, ruler)), ruler.total - _SIXTEENTH)
        if start not in slots:
            slots[start] = group
        elif one_voice:
            if group.end - group.onset > slots[start].end - slots[start].onset:
                slots[start] = group
        else:
            _merge(slots[start], group)

    bars: list[Bar] = [[] for _ in range(span.count)]
    starts = sorted(slots)
    if not starts or starts[0] > 0:
        _place(bars, Fraction(0), starts[0] if starts else ruler.total, (), grids, ruler)
    for index, start in enumerate(starts):
        group = slots[start]
        limit = starts[index + 1] if index + 1 < len(starts) else ruler.total
        end = _written_end(group, start, limit, grids, ruler, percussive)
        _place(bars, start, end, tuple(group.notes), grids, ruler)
        if end < limit:
            _place(bars, end, limit, (), grids, ruler)
    return bars


def _cell_length(timeline: Timeline, bar: int) -> Fraction:
    signature = timeline.signature(bar)
    if signature.denominator == 8 and signature.numerator % 3 == 0:
        return Fraction(3, 2)
    # 7/8처럼 마디가 4분음표로 나누어떨어지지 않으면 8분음표를 한 박으로 봅니다.
    if timeline.bar_length(bar) % 1 == 0:
        return _QUARTER
    return min(_QUARTER, timeline.beat_length(bar))


def _onset_groups(notes: list[PerformedNote], timeline: Timeline, origin: float) -> list[_Group]:
    groups: list[_Group] = []
    began = 0.0
    for note in sorted(notes, key=lambda item: (item.start_sec, item.pitch)):
        end = timeline.quarter_at(note.end_sec) - origin
        if groups and note.start_sec - began <= _CHORD_SEC:
            groups[-1].notes.append(note)
            groups[-1].end = max(groups[-1].end, end)
            continue
        began = note.start_sec
        groups.append(_Group(timeline.quarter_at(note.start_sec) - origin, end, [note]))
    return groups


def _choose_grids(groups: list[_Group], ruler: _Ruler) -> dict[int, Fraction]:
    """박마다 16분음표, 셋잇단음표, 32분음표 중 연주와 가장 가까운 눈금을 고릅니다."""
    inside: dict[int, list[float]] = defaultdict(list)
    for group in groups:
        inside[ruler.cell(group.onset).index].append(group.onset)
    grids: dict[int, Fraction] = {}
    for index, onsets in inside.items():
        cell = ruler.cells[index]
        offsets = [onset - float(cell.start) for onset in onsets]
        plain = _error(offsets, _SIXTEENTH)
        crowded = len({round(offset * 4) for offset in offsets}) < len(offsets)
        grid = _SIXTEENTH
        if cell.length == _QUARTER and _error(offsets, _TRIPLET) < 0.5 * plain and plain > 0.05:
            # 박 처음만 친 경우까지 셋잇단으로 적지 않게, 박 사이의 음이 있어야 합니다.
            grid = _TRIPLET
        elif crowded and len({round(offset * 8) for offset in offsets}) == len(offsets):
            grid = _THIRTY_SECOND
        grids[index] = grid
    return grids


def _error(offsets: list[float], grid: Fraction) -> float:
    step = float(grid)
    return sum(abs(offset - round(offset / step) * step) for offset in offsets) / len(offsets)


def _snap(position: float, grids: dict[int, Fraction], ruler: _Ruler) -> Fraction:
    cell = ruler.cell(position)
    grid = grids.get(cell.index, _SIXTEENTH)
    steps = round((position - float(cell.start)) / float(grid))
    # 악보가 끝난 뒤의 시각은 그대로 두어, 마지막 음의 길이를 잴 수 있게 합니다.
    if position > ruler.total:
        return cell.start + steps * grid
    return min(cell.start + steps * grid, cell.end)


def _merge(target: _Group, other: _Group) -> None:
    kept = {(note.pitch, note.string) for note in target.notes}
    strings = {note.string for note in target.notes if note.string is not None}
    for note in other.notes:
        # 한 줄에서는 두 음을 함께 적을 수 없습니다.
        if (note.pitch, note.string) not in kept and note.string not in strings:
            target.notes.append(note)
    target.end = max(target.end, other.end)


def _written_end(
    group: _Group,
    start: Fraction,
    limit: Fraction,
    grids: dict[int, Fraction],
    ruler: _Ruler,
    percussive: bool,
) -> Fraction:
    cell = ruler.cell(start)
    if percussive:
        return min(limit, cell.end)
    step = grids.get(cell.index, _SIXTEENTH)
    end = min(limit, max(_snap(group.end, grids, ruler), start + step))
    if limit - end < _SMALL_GAP and group.end - group.onset >= 0.5 * float(limit - start):
        return limit
    return end


def _place(
    bars: list[Bar],
    start: Fraction,
    end: Fraction,
    notes: tuple[PerformedNote, ...],
    grids: dict[int, Fraction],
    ruler: _Ruler,
) -> None:
    """마디와 박을 넘는 길이를 붙임줄로 이은 음표들로 나눕니다."""
    pieces: list[tuple[Fraction, Fraction, _Cell]] = []
    position = start
    while position < end:
        cell = ruler.cell(position)
        length = _longest(position, min(end, cell.bar_end), cell, grids, ruler)
        pieces.append((position, length, cell))
        position += length
    for index, (position, length, cell) in enumerate(pieces):
        bars[cell.bar].append(
            Symbol(
                position - cell.bar_start,
                length,
                notes,
                from_previous=bool(notes) and index > 0,
                into_next=bool(notes) and index < len(pieces) - 1,
            )
        )


def _longest(
    position: Fraction,
    end: Fraction,
    cell: _Cell,
    grids: dict[int, Fraction],
    ruler: _Ruler,
) -> Fraction:
    inner = position - cell.start
    cell_end = min(end, cell.end)
    room = end - position

    if inner == 0:
        for length in _PLAIN:
            if length > room or length < cell.length:
                continue
            whole_cells = length % cell.length == 0
            tail = grids.get(ruler.cell(position + length).index)
            dotted_beat = cell.length == _QUARTER and length == Fraction(3, 2) and tail != _TRIPLET
            if (whole_cells or dotted_beat) and (length < 4 or position == cell.bar_start):
                return length
    if grids.get(cell.index) == _TRIPLET:
        return min(_TRIPLET * 2, cell_end - position)
    for length in _PLAIN:
        if length <= cell_end - position and _readable(inner, length):
            return length
    return cell_end - position


def _readable(inner: Fraction, length: Fraction) -> bool:
    """박의 중간에서 시작하는 음표는 8분음표 자리를 넘을 때 나누어 적습니다."""
    step = length if length.numerator == 1 or length.denominator == 1 else length / 3
    return inner % min(step, _SIXTEENTH if length > _SIXTEENTH else step) == 0
