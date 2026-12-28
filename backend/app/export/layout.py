# Copyright (c) 2026 anyplan75. All rights reserved.
"""실제 연주 시각을 악보의 음표 길이로 맞춥니다. MusicXML과 Guitar Pro가 함께 씁니다."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction

from ..schema import Performance, PerformedNote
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
    bar = float(timeline.bar)
    first = min(0, math.floor((begin + 0.2) / bar))
    last = max(first, math.floor((finish + 0.05) / bar))
    return Span(first, last - first + 1)


@dataclass
class _Group:
    onset: float
    end: float
    notes: list[PerformedNote]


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
    cell = _cell_length(timeline)
    origin = span.first * timeline.bar
    total = span.count * timeline.bar
    groups = _onset_groups(notes, timeline, float(origin))
    grids = _choose_grids(groups, cell)

    slots: dict[Fraction, _Group] = {}
    for group in groups:
        start = min(max(Fraction(0), _snap(group.onset, grids, cell)), total - _SIXTEENTH)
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
        _place(bars, Fraction(0), starts[0] if starts else total, (), timeline, grids, cell)
    for index, start in enumerate(starts):
        group = slots[start]
        limit = starts[index + 1] if index + 1 < len(starts) else total
        end = _written_end(group, start, limit, grids, cell, percussive)
        _place(bars, start, end, tuple(group.notes), timeline, grids, cell)
        if end < limit:
            _place(bars, end, limit, (), timeline, grids, cell)
    return bars


def _cell_length(timeline: Timeline) -> Fraction:
    signature = timeline.signature
    if signature.denominator == 8 and signature.numerator % 3 == 0:
        return Fraction(3, 2)
    # 7/8처럼 마디가 4분음표로 나누어떨어지지 않으면 8분음표를 한 박으로 봅니다.
    return _QUARTER if timeline.bar % 1 == 0 else timeline.beat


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


def _choose_grids(groups: list[_Group], cell: Fraction) -> dict[int, Fraction]:
    """박마다 16분음표, 셋잇단음표, 32분음표 중 연주와 가장 가까운 눈금을 고릅니다."""
    inside: dict[int, list[float]] = defaultdict(list)
    for group in groups:
        inside[math.floor(group.onset / float(cell))].append(group.onset)
    grids: dict[int, Fraction] = {}
    for index, onsets in inside.items():
        offsets = [onset - index * float(cell) for onset in onsets]
        plain = _error(offsets, _SIXTEENTH)
        crowded = len({round(offset * 4) for offset in offsets}) < len(offsets)
        grid = _SIXTEENTH
        if cell == _QUARTER and _error(offsets, _TRIPLET) < 0.5 * plain and plain > 0.05:
            # 박 처음만 친 경우까지 셋잇단으로 적지 않게, 박 사이의 음이 있어야 합니다.
            grid = _TRIPLET
        elif crowded and len({round(offset * 8) for offset in offsets}) == len(offsets):
            grid = _THIRTY_SECOND
        grids[index] = grid
    return grids


def _error(offsets: list[float], grid: Fraction) -> float:
    step = float(grid)
    return sum(abs(offset - round(offset / step) * step) for offset in offsets) / len(offsets)


def _snap(position: float, grids: dict[int, Fraction], cell: Fraction) -> Fraction:
    index = math.floor(position / float(cell))
    grid = grids.get(index, _SIXTEENTH)
    base = index * cell
    return min(base + round((position - float(base)) / float(grid)) * grid, base + cell)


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
    cell: Fraction,
    percussive: bool,
) -> Fraction:
    if percussive:
        return min(limit, (start // cell + 1) * cell)
    step = grids.get(int(start // cell), _SIXTEENTH)
    end = min(limit, max(_snap(group.end, grids, cell), start + step))
    if limit - end < _SMALL_GAP and group.end - group.onset >= 0.5 * float(limit - start):
        return limit
    return end


def _place(
    bars: list[Bar],
    start: Fraction,
    end: Fraction,
    notes: tuple[PerformedNote, ...],
    timeline: Timeline,
    grids: dict[int, Fraction],
    cell: Fraction,
) -> None:
    """마디와 박을 넘는 길이를 붙임줄로 이은 음표들로 나눕니다."""
    pieces: list[tuple[Fraction, Fraction]] = []
    position = start
    while position < end:
        bar_end = (position // timeline.bar + 1) * timeline.bar
        length = _longest(position, min(end, bar_end), timeline, grids, cell)
        pieces.append((position, length))
        position += length
    for index, (position, length) in enumerate(pieces):
        bar = int(position // timeline.bar)
        bars[bar].append(
            Symbol(
                position - bar * timeline.bar,
                length,
                notes,
                from_previous=bool(notes) and index > 0,
                into_next=bool(notes) and index < len(pieces) - 1,
            )
        )


def _longest(
    position: Fraction,
    end: Fraction,
    timeline: Timeline,
    grids: dict[int, Fraction],
    cell: Fraction,
) -> Fraction:
    # 박의 위치는 마디 처음부터 셉니다.
    offset = position % timeline.bar
    inner = offset % cell
    index = int(position // cell)
    cell_end = min(end, position - inner + cell)
    room = end - position
    triplet = grids.get(index) == _TRIPLET

    if inner == 0:
        for length in _PLAIN:
            if length > room or length < cell:
                continue
            whole_cells = length % cell == 0
            tail = grids.get(int((position + length) // cell))
            dotted_beat = cell == _QUARTER and length == Fraction(3, 2) and tail != _TRIPLET
            if (whole_cells or dotted_beat) and (length < 4 or offset == 0):
                return length
    if triplet:
        return min(_TRIPLET * 2, cell_end - position)
    for length in _PLAIN:
        if length <= cell_end - position and _readable(inner, length):
            return length
    return cell_end - position


def _readable(inner: Fraction, length: Fraction) -> bool:
    """박의 중간에서 시작하는 음표는 8분음표 자리를 넘을 때 나누어 적습니다."""
    step = length if length.numerator == 1 or length.denominator == 1 else length / 3
    return inner % min(step, _SIXTEENTH if length > _SIXTEENTH else step) == 0
