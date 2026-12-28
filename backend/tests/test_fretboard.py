# Copyright (c) 2026 anyplan75. All rights reserved.
"""운지 규칙 시험."""

from __future__ import annotations

import random

from app.transcription.fretboard import GUITAR, assign_positions, hand_travel
from app.transcription.notes import Note, Technique


def line(*pitches: int) -> list[Note]:
    return [
        Note(index * 0.25, index * 0.25 + 0.24, pitch, 90) for index, pitch in enumerate(pitches)
    ]


def test_every_position_sounds_the_right_pitch() -> None:
    random.seed(3)
    for _ in range(20):
        notes = [
            Note(step * 0.3, step * 0.3 + 0.28, pitch, 90)
            for step in range(30)
            for pitch in random.sample(range(40, 84), random.choice((1, 1, 2, 3)))
        ]
        placed = assign_positions(notes, GUITAR)
        assert placed
        for note in placed:
            assert 0 <= note.string < 6
            assert 0 <= note.fret <= GUITAR.frets
            assert GUITAR.strings[note.string] + note.fret == note.pitch
        for start in {note.start for note in placed}:
            together = [note for note in placed if note.start == start]
            assert len({note.string for note in together}) == len(together)
            pressed = [note.fret for note in together if note.fret]
            assert not pressed or max(pressed) - min(pressed) <= 4


def test_hand_moves_less_than_nearest_to_nut() -> None:
    random.seed(5)
    chosen = simple = 0
    for _ in range(20):
        pitches = [random.randint(55, 80)]
        for _ in range(40):
            pitches.append(min(84, max(50, pitches[-1] + random.choice((-5, -3, -2, 2, 3, 5)))))
        chosen += hand_travel(assign_positions(line(*pitches), GUITAR))
        nearest = line(*pitches)
        for note in nearest:
            # 비교 대상: 음마다 가장 낮은 프렛만 고르는 단순한 방법
            note.fret, note.string = min(
                (note.pitch - open_pitch, string)
                for string, open_pitch in enumerate(GUITAR.strings)
                if note.pitch >= open_pitch
            )
        simple += hand_travel(nearest)
    assert chosen < simple * 0.7


def test_open_chord_uses_open_strings() -> None:
    chord = [Note(0, 1, pitch, 90) for pitch in (40, 47, 52, 56, 59, 64)]
    placed = {note.string: note.fret for note in assign_positions(chord, GUITAR)}
    assert placed == {5: 0, 4: 2, 3: 2, 2: 1, 1: 0, 0: 0}


def test_slide_stays_on_one_string_and_bend_is_not_open() -> None:
    first, second, bent = line(62, 67, 64)
    second.start = first.end
    second.link = "slide"
    second.techniques = [Technique("slide", second.start, second.start + 0.1, 0.9)]
    bent.techniques = [Technique("bend", bent.start, bent.start + 0.1, 0.9, 2.0)]
    placed = assign_positions([first, second, bent], GUITAR)
    assert placed[0].string == placed[1].string
    assert placed[1].link == "slide"
    assert placed[2].fret > 0


def test_notes_outside_the_guitar_are_left_out() -> None:
    assert [note.pitch for note in assign_positions(line(30, 60, 100), GUITAR)] == [60]
