# Copyright (c) 2026 anyplan75. All rights reserved.
"""이조, 박자와 음표 고치기, 되돌리기, 카포와 조율 시험."""

from __future__ import annotations

import pytest

from app.edits import InvalidEdit, apply_edits, check_edits, original_of
from app.harmony import tidy_chord
from app.schema import (
    Analysis,
    AudioSource,
    Beat,
    Chord,
    ChordEdit,
    Edits,
    MeterChange,
    MusicalKey,
    NoteEdit,
    Performance,
    PerformedNote,
    Project,
    SongFormMarker,
    TimeSignature,
)
from app.score_view import Setup, build_score
from app.timeline import Timeline


def note(number: int, start: float, pitch: int, **extra: object) -> PerformedNote:
    return PerformedNote(
        id=number, start_sec=start, end_sec=start + 0.4, pitch=pitch, velocity=90, **extra
    )


def song(per_bar: int = 4, unit: int = 4, count: int = 33) -> Project:
    return Project(
        id="a" * 32,
        title="곡",
        audio=AudioSource(
            path="source/original.wav",
            original_name="곡.wav",
            format="wav",
            duration_sec=17,
            sample_rate=44_100,
            channels=2,
            size_bytes=1,
        ),
        analysis=Analysis(
            bpm=120,
            time_signature=TimeSignature(numerator=per_bar, denominator=unit),
            key=MusicalKey(tonic="C", mode="major", confidence=0.9),
        ),
        beats=[Beat(time_sec=0.5 + i * 0.5, position=i % per_bar + 1) for i in range(count)],
        chords=[
            Chord(start_sec=0.5, end_sec=2.5, symbol="C"),
            Chord(start_sec=2.5, end_sec=4.5, symbol="Am/E"),
            Chord(start_sec=4.5, end_sec=16.5, symbol="N.C."),
        ],
        performances=[
            Performance(
                stem_id="guitar",
                notes=[
                    note(1, 0.5, 40, string=5, fret=0),
                    note(2, 1.0, 60, string=1, fret=1),
                    note(3, 1.5, 62, string=1, fret=3, link="slide"),
                ],
            ),
            Performance(stem_id="piano", notes=[note(1, 0.5, 60), note(2, 3.0, 64)]),
            Performance(stem_id="drums", notes=[note(1, 0.5, 36), note(2, 1.0, 38)]),
        ],
        song_form=[SongFormMarker(id="s1", time_sec=4.5, label="Verse")],
    )


def edited(project: Project, **values: object) -> Project:
    original = original_of(project)
    edits = Edits(**values)
    check_edits(original, edits)
    apply_edits(project, original, edits)
    return project


def pitches(project: Project, stem: str) -> dict[int, int]:
    part = next(item for item in project.performances if item.stem_id == stem)
    return {item.id: item.pitch for item in part.notes}


@pytest.mark.parametrize("semitones", [2, 6, -6])
def test_transpose_moves_everything_but_drums_and_comes_back(semitones: int) -> None:
    project, before = song(), song()
    edited(project, transpose=semitones)
    for stem in ("guitar", "piano"):
        expected = {k: v + semitones for k, v in pitches(before, stem).items()}
        assert pitches(project, stem) == expected
    assert pitches(project, "drums") == pitches(before, "drums")
    symbols = {2: ("D", "Bm/F#", "N.C."), 6: ("F#", "D#m/A#", "N.C.")}
    symbols[-6] = symbols[6]
    assert tuple(chord.symbol for chord in project.chords) == symbols[semitones]
    # 여러 번 오간 뒤 0으로 돌리면 처음과 똑같아야 합니다.
    for step in (5, -3, 1, 0):
        edited(project, transpose=step)
    assert project.original is None
    assert project.performances == before.performances
    assert project.chords == before.chords
    assert project.analysis == before.analysis


def test_note_below_the_lowest_string_stays_without_fingering() -> None:
    project = edited(song(), transpose=-2)
    guitar = project.performances[0]
    lowest = next(item for item in guitar.notes if item.id == 1)
    assert (lowest.pitch, lowest.string, lowest.fret) == (38, None, None)
    view = build_score(project, ["guitar"], {})
    assert view.parts[0].unplayable == 1
    texts = [s.text for bar in view.parts[0].staves[1].bars for s in bar if s.text]
    assert texts == ["연주 불가 D2"]
    # 6번 줄을 내리면 같은 음을 칠 수 있습니다.
    dropped = build_score(project, ["guitar"], {"guitar": Setup(0, "drop_d")})
    assert dropped.parts[0].unplayable == 0


def test_capo_changes_fingering_and_chord_names_only() -> None:
    project = song()
    plain = build_score(project, ["guitar"], {})
    capo = build_score(project, ["guitar"], {"guitar": Setup(2, "standard")})

    def notes(view):
        return [n for bar in view.parts[0].staves[1].bars for s in bar for n in s.notes]

    assert [n.pitch for n in notes(capo)] == [n.pitch for n in notes(plain)]
    for item in notes(capo):
        if item.fret is not None:
            assert capo.parts[0].strings[item.string] + item.fret == item.pitch
    assert [chord.symbol for chord in capo.chords] == ["Bb", "Gm/D"]
    assert [chord.symbol for chord in plain.chords] == ["C", "Am/E"]
    down = build_score(project, ["guitar"], {"guitar": Setup(0, "half_down")})
    assert down.chords[0].symbol in ("C#", "Db")


def test_note_edits_apply_on_top_of_transpose() -> None:
    project = edited(
        song(),
        transpose=2,
        notes=[
            NoteEdit(stem_id="piano", note_id=1, semitones=1, seconds=0.25),
            NoteEdit(stem_id="piano", note_id=2, deleted=True),
            NoteEdit(stem_id="guitar", note_id=2, seconds=0.1),
        ],
    )
    piano = project.performances[1].notes
    assert [(item.id, item.start_sec, item.end_sec, item.pitch) for item in piano] == [
        (1, 0.75, 1.15, 63)
    ]
    # 앞 음이 옮겨 갔으므로 슬라이드로 잇지 않고 새로 튕깁니다.
    assert next(item for item in project.performances[0].notes if item.id == 3).link is None


def test_offset_moves_everything_together() -> None:
    project = edited(song(), offset_ms=120)
    assert project.beats[0].time_sec == pytest.approx(0.62)
    assert project.chords[0].start_sec == pytest.approx(0.62)
    assert project.performances[1].notes[0].start_sec == pytest.approx(0.62)
    assert project.song_form[0].time_sec == pytest.approx(4.62)


def test_meter_and_tempo_edits_never_move_notes() -> None:
    before = song(per_bar=6, unit=8)
    project = edited(song(per_bar=6, unit=8), numerator=3, denominator=4)
    assert [beat.position for beat in project.beats[:7]] == [1, 2, 3, 1, 2, 3, 1]
    assert [beat.time_sec for beat in project.beats] == [beat.time_sec for beat in before.beats]
    assert project.performances == before.performances

    double = edited(song(), beat_scale=2)
    assert double.analysis.bpm == pytest.approx(240, abs=0.5)
    assert double.beats[1].time_sec == pytest.approx(0.75)
    half = edited(song(), beat_scale=0.5)
    assert half.analysis.bpm == pytest.approx(60, abs=0.5)
    fixed = edited(song(), bpm=100, first_beat_sec=1.7)
    assert [b.position for b in fixed.beats if abs(b.time_sec - 1.7) < 1e-6] == [1]
    assert fixed.beats[0].time_sec >= 0
    assert fixed.analysis.bpm == pytest.approx(100, abs=0.1)
    for item in (double, half, fixed):
        assert item.performances == song().performances


def test_meter_can_change_midway() -> None:
    project = edited(song(), meter_changes=[MeterChange(time_sec=5.52, numerator=3, denominator=4)])
    timeline = Timeline(project.beats, project.meters, project.analysis.bpm)
    lengths = [(timeline.signature(bar).numerator, timeline.bar_length(bar)) for bar in range(5)]
    assert lengths == [(4, 4), (4, 4), (2, 2), (3, 3), (3, 3)]
    view = build_score(project, ["piano"], {})
    assert [bar.numerator for bar in view.bars] == [4, 4][: len(view.bars)]


def test_chord_name_follows_the_key_it_was_written_in() -> None:
    written = [ChordEdit(index=1, symbol="F#m7", transpose=2)]
    assert edited(song(), transpose=2, chords=written).chords[1].symbol == "F#m7"
    assert edited(song(), transpose=0, chords=written).chords[1].symbol == "Em7"
    assert tidy_chord("b♭min7") == "Bbm7"
    with pytest.raises(InvalidEdit, match="읽을 수 없는 코드"):
        edited(song(), chords=[ChordEdit(index=0, symbol="가나다")])


def test_wrong_edits_are_rejected() -> None:
    with pytest.raises(InvalidEdit, match="음표가 없습니다"):
        edited(song(), notes=[NoteEdit(stem_id="piano", note_id=99, deleted=True)])
    with pytest.raises(InvalidEdit, match="드럼에 없는"):
        edited(song(), notes=[NoteEdit(stem_id="drums", note_id=1, semitones=1)])
