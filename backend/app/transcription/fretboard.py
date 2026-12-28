# Copyright (c) 2026 anyplan75. All rights reserved.
"""동적 계획법으로 손 이동이 가장 적은 운지를 고릅니다."""

from __future__ import annotations

import itertools
from dataclasses import dataclass

from ..schema import PerformedNote
from .notes import Note, Technique, group_onsets


@dataclass(frozen=True)
class Fretboard:
    # 높은 줄부터 적은 개방현 미디 번호
    strings: tuple[int, ...]
    frets: int

    @property
    def lowest(self) -> int:
        return min(self.strings)

    @property
    def highest(self) -> int:
        return max(self.strings) + self.frets


GUITAR = Fretboard((64, 59, 55, 50, 45, 40), 22)
BASS = Fretboard((43, 38, 33, 28), 22)

_REACH = 4
_CANDIDATES = 60

# 비용의 단위는 "프렛 한 칸 이동"입니다.
_SPAN_COST = 0.4
_HIGH_FRET_COST = 0.08
_CUT_COST = 1.5
_STRING_COST = 0.15
_BROKEN_LINK_COST = 30.0
_OPEN_BEND_COST = 30.0


@dataclass(frozen=True)
class _Grip:
    """화음 하나를 잡는 방법. places는 음마다 (줄, 프렛)입니다."""

    places: tuple[tuple[int, int], ...]
    # 검지 위치. 모두 개방현이면 손이 어디 있어도 되므로 None입니다.
    hand: int | None
    cost: float


def assign_positions(notes: list[Note], board: Fretboard) -> list[Note]:
    """각 음의 줄과 프렛을 정합니다. 칠 수 없는 음은 약한 것부터 뺍니다."""
    groups: list[list[Note]] = []
    grips: list[list[_Grip]] = []
    for group in group_onsets(notes):
        playable, options = _playable(group, board)
        if options:
            groups.append(playable)
            grips.append(options)
    if not groups:
        return []

    # 상태: (운지 번호, 지금 손 위치). 손 위치가 정해지지 않은 개방현 구간도 이어서 셉니다.
    best: list[dict[tuple[int, int | None], tuple[float, tuple[int, int | None] | None]]] = [
        {(index, grip.hand): (grip.cost, None) for index, grip in enumerate(grips[0])}
    ]
    for step in range(1, len(groups)):
        reached: dict[tuple[int, int | None], tuple[float, tuple[int, int | None] | None]] = {}
        for index, grip in enumerate(grips[step]):
            for (before, hand), (total, _) in best[-1].items():
                cost = total + grip.cost
                cost += _move_cost(
                    groups[step - 1], grips[step - 1][before], groups[step], grip, hand
                )
                key = (index, hand if grip.hand is None else grip.hand)
                if key not in reached or cost < reached[key][0]:
                    reached[key] = (cost, (before, hand))
        best.append(reached)

    state = min(best[-1], key=lambda key: best[-1][key][0])
    for step in range(len(groups) - 1, -1, -1):
        for note, (string, fret) in zip(groups[step], grips[step][state[0]].places, strict=True):
            note.string, note.fret = string, fret
        previous = best[step][state][1]
        if previous is not None:
            state = previous

    placed = [note for group in groups for note in group]
    _drop_broken_links(placed)
    _stop_reused_strings(placed)
    return placed


def refinger(notes: list[PerformedNote], board: Fretboard) -> list[PerformedNote]:
    """이조나 카포로 바뀐 음의 운지를 다시 고릅니다. 칠 수 없는 음은 줄과 프렛을 비워 둡니다."""
    working = [
        Note(
            start=note.start_sec,
            end=note.end_sec,
            pitch=note.pitch,
            velocity=note.velocity,
            techniques=[
                Technique(item.kind, item.start_sec, item.end_sec, item.confidence, item.semitones)
                for item in note.techniques
            ],
            link=note.link,
        )
        for note in notes
    ]
    assign_positions(working, board)
    result = []
    for note, placed in zip(notes, working, strict=True):
        change: dict[str, object] = {"string": placed.string, "fret": placed.fret}
        if note.link and (placed.link is None or placed.string is None):
            change["link"] = None
            change["techniques"] = [item for item in note.techniques if item.kind != note.link]
        result.append(note.model_copy(update=change))
    return result


def _playable(group: list[Note], board: Fretboard) -> tuple[list[Note], list[_Grip]]:
    group = [note for note in group if board.lowest <= note.pitch <= board.highest]
    unique: dict[int, Note] = {}
    for note in group:
        if note.pitch not in unique or note.velocity > unique[note.pitch].velocity:
            unique[note.pitch] = note
    group = sorted(unique.values(), key=lambda note: note.pitch)
    while group:
        options = _grips(group, board)
        if options:
            return group, options
        # 손이 닿지 않으면 화음의 뼈대인 가장 낮은 음과 높은 음은 남기고 약한 안쪽 음을 뺍니다.
        inner = group[1:-1] or group
        group.remove(min(inner, key=lambda note: (note.velocity, note.duration)))
    return [], []


def _grips(group: list[Note], board: Fretboard) -> list[_Grip]:
    choices = [
        [
            (string, note.pitch - open_pitch)
            for string, open_pitch in enumerate(board.strings)
            if 0 <= note.pitch - open_pitch <= board.frets
        ]
        for note in group
    ]
    options: list[_Grip] = []
    for places in itertools.product(*choices):
        if len({string for string, _ in places}) < len(places):
            continue
        pressed = [fret for _, fret in places if fret > 0]
        span = max(pressed) - min(pressed) if pressed else 0
        if span > _REACH:
            continue
        cost = _SPAN_COST * span + _HIGH_FRET_COST * sum(pressed)
        for note, (_, fret) in zip(group, places, strict=True):
            if fret == 0 and (note.technique("bend") or note.technique("vibrato")):
                cost += _OPEN_BEND_COST
        options.append(_Grip(places, min(pressed) if pressed else None, cost))
    return sorted(options, key=lambda grip: grip.cost)[:_CANDIDATES]


def _move_cost(
    before: list[Note], old: _Grip, after: list[Note], new: _Grip, hand: int | None
) -> float:
    cost = 0.0
    if new.hand is not None and hand is not None:
        # 네 손가락이 닿는 범위 안에서는 손을 옮기지 않아도 되지만, 그래도 가까운 쪽을 고릅니다.
        cost += abs(new.hand - hand)
    used = {string: (note, fret) for note, (string, fret) in zip(before, old.places, strict=True)}
    for note, (string, fret) in zip(after, new.places, strict=True):
        if note.link is not None:
            # 이어지는 음은 앞 음과 같은 줄에 있어야 하고, 개방현으로는 슬라이드할 수 없습니다.
            linked = string in used and used[string][1] != fret
            opened = note.link == "slide" and (fret == 0 or used.get(string, (None, 1))[1] == 0)
            if not linked or opened:
                cost += _BROKEN_LINK_COST
        elif string in used and used[string][0].end > note.start + 0.08:
            cost += _CUT_COST
    if len(before) == len(after) == 1:
        cost += _STRING_COST * abs(old.places[0][0] - new.places[0][0])
    return cost


def _drop_broken_links(notes: list[Note]) -> None:
    """같은 줄로 이을 수 없게 된 음은 새로 튕긴 음으로 바꿉니다."""
    latest: dict[int, Note] = {}
    for note in notes:
        assert note.string is not None
        previous = latest.get(note.string)
        if note.link and (previous is None or abs(previous.end - note.start) > 0.02):
            note.techniques = [item for item in note.techniques if item.kind != note.link]
            note.link = None
        latest[note.string] = note


def _stop_reused_strings(notes: list[Note]) -> None:
    """한 줄에서는 한 음만 울리므로, 같은 줄을 다시 치면 앞 음을 끝냅니다."""
    latest: dict[int, Note] = {}
    for note in notes:
        assert note.string is not None
        previous = latest.get(note.string)
        if previous is not None and previous.end > note.start:
            previous.end = max(previous.start + 0.02, note.start)
        latest[note.string] = note


def hand_travel(notes: list[Note]) -> int:
    """검지가 움직인 프렛 수의 합."""
    travel = 0
    hand = None
    for group in group_onsets(notes):
        pressed = [note.fret for note in group if note.fret]
        if not pressed:
            continue
        if hand is not None:
            travel += abs(min(pressed) - hand)
        hand = min(pressed)
    return travel
