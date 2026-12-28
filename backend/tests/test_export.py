# Copyright (c) 2026 anyplan75. All rights reserved.
"""내보낸 미디, Guitar Pro, MusicXML, PDF를 다시 읽어 확인합니다."""

from __future__ import annotations

from pathlib import Path

import guitarpro
import mido
import music21
import pypdfium2
import pytest

from app.export import engrave as engraving
from app.export import export_all
from app.export.engrave import find_musescore
from app.export.spelling import note_name
from app.schema import (
    Analysis,
    AudioSource,
    Beat,
    Chord,
    MusicalKey,
    NoteTechnique,
    PedalPress,
    Performance,
    PerformedNote,
    Project,
    SongFormMarker,
    TimeSignature,
)
from app.transcription.fretboard import GUITAR

BEAT = 0.52
FIRST = 0.4


def at(beat: float) -> float:
    return round(FIRST + beat * BEAT, 4)


def note(number: int, beat: float, beats: float, pitch: int, **extra: object) -> PerformedNote:
    return PerformedNote(
        id=number,
        start_sec=at(beat),
        end_sec=at(beat + beats) - 0.01,
        pitch=pitch,
        velocity=extra.pop("velocity", 90),
        **extra,
    )


def technique(kind: str, beat: float, semitones: float = 0) -> NoteTechnique:
    return NoteTechnique(
        kind=kind, start_sec=at(beat), end_sec=at(beat) + 0.1, confidence=0.9, semitones=semitones
    )


def build(title: str = "우리 노래", per_bar: int = 4, unit: int = 4) -> Project:
    guitar = [
        note(1, 0, 1, 64, string=0, fret=0),
        note(
            2, 1, 1, 67, string=0, fret=3,
            techniques=[technique("bend", 1.2, 2)],
            pitch_curve=[(at(1), 0.0), (at(1.2), 0.0), (at(1.5), 2.0)],
        ),
        note(3, 2, 0.5, 62, string=1, fret=3),
        note(4, 2.5, 0.5, 67, string=1, fret=8, link="slide", techniques=[technique("slide", 2.5)]),
        note(5, 3, 0.5, 64, string=0, fret=0),
        note(
            6, 3.5, 0.5, 67, string=0, fret=3, link="hammer_on",
            techniques=[technique("hammer_on", 3.5)],
        ),
        note(7, 4, 1, 40, string=5, fret=0, techniques=[technique("palm_mute", 4)]),
        note(8, 5, 1, 69, string=0, fret=5, techniques=[technique("vibrato", 5.2, 0.3)]),
    ]  # fmt: skip
    piano = [
        note(index + 1, beat, 1, pitch, hand="left" if pitch < 60 else "right")
        for index, (beat, pitch) in enumerate([(0, 48), (0, 64), (1, 67), (2, 60), (3, 63)])
    ]
    drums = [
        note(index + 1, beat, 0.2, pitch, velocity=velocity)
        for index, (beat, pitch, velocity) in enumerate(
            [(0, 36, 110), (0, 49, 100), (1, 38, 100), (1.5, 42, 40), (2, 36, 60), (3, 46, 90)]
        )
    ]
    bass = [
        note(1, 0, 1, 40, string=3, fret=12),
        note(
            2, 1.5, 0.25, 40, string=3, fret=12, velocity=30, techniques=[technique("ghost", 1.5)]
        ),
    ]
    return Project(
        id="a" * 32,
        title=title,
        audio=AudioSource(
            path="source/original.wav",
            original_name="a.wav",
            format="wav",
            duration_sec=20,
            sample_rate=44_100,
            channels=2,
            size_bytes=1,
        ),
        analysis=Analysis(
            bpm=60 / BEAT,
            time_signature=TimeSignature(numerator=per_bar, denominator=unit),
            key=MusicalKey(tonic="C", mode="major", confidence=0.9),
        ),
        beats=[Beat(time_sec=at(index), position=index % per_bar + 1) for index in range(17)],
        chords=[
            Chord(start_sec=at(0), end_sec=at(4), symbol="C"),
            Chord(start_sec=at(4), end_sec=at(8), symbol="F#m"),
        ],
        song_form=[
            SongFormMarker(id="a", time_sec=at(0), label="Intro"),
            SongFormMarker(id="b", time_sec=at(per_bar), label="Chorus"),
        ],
        performances=[
            Performance(stem_id="vocals", empty_reason="악기 소리가 없음"),
            Performance(stem_id="drums", notes=drums),
            Performance(stem_id="bass", notes=bass),
            Performance(stem_id="guitar", notes=guitar),
            Performance(
                stem_id="piano",
                notes=piano,
                pedal=[PedalPress(start_sec=at(0.1), end_sec=at(3.9), confidence=0.9)],
            ),
        ],
    )


@pytest.fixture(scope="module")
def exported(tmp_path_factory: pytest.TempPathFactory):
    folder = tmp_path_factory.mktemp("song")
    project = build()
    midi, scores = export_all(folder, project, lambda ratio, message: None)
    files = {file.id: file for file in [*midi, *scores]}
    return folder, project, files


def test_every_listed_file_exists_or_has_a_reason(exported) -> None:
    folder, _, files = exported
    for file in files.values():
        if file.path is None:
            assert file.reason
        else:
            assert file.reason is None
            assert (folder / file.path).stat().st_size > 0
    assert files["midi-vocals"].reason == files["pdf-vocals"].reason == "악기 소리가 없음"


def test_midi_sounds_at_the_original_times(exported) -> None:
    folder, project, files = exported
    for performance in project.performances:
        if not performance.notes:
            continue
        now, starts = 0.0, []
        for message in mido.MidiFile(folder / files[f"midi-{performance.stem_id}"].path):
            now += message.time
            if message.type == "note_on" and message.velocity:
                starts.append(now)
        # 슬라이드로 이어진 음은 새로 치지 않고 음높이만 옮깁니다.
        expected = [item.start_sec for item in performance.notes if item.link != "slide"]
        assert starts == pytest.approx(expected, abs=0.002)


def test_merged_midi_has_expression_and_drum_map(exported) -> None:
    folder, _, files = exported
    merged = files["midi-all"]
    messages = list(mido.MidiFile(folder / merged.path))
    wheel = [item.pitch for item in messages if item.type == "pitchwheel" and item.pitch]
    sustain = [item for item in messages if item.type == "control_change" and item.control == 64]
    drums = [item for item in messages if item.type == "note_on" and item.channel == 9]
    assert merged.pitch_bend_count == len(wheel) > 0
    assert merged.sustain_count == 1
    assert [item.value for item in sustain] == [127, 0]
    assert merged.drum_counts == {36: 2, 38: 1, 42: 1, 46: 1, 49: 1}
    assert [item.velocity for item in drums if item.velocity and item.note == 36] == [110, 60]


def test_guitar_pro_file(exported) -> None:
    folder, project, files = exported
    song = guitarpro.parse(str(folder / files["gp5"].path), encoding="utf-8")
    assert song.title == project.title
    assert [track.name for track in song.tracks] == ["드럼", "베이스", "기타"]
    marks = [header.marker.title if header.marker else None for header in song.measureHeaders]
    assert marks == ["Intro", "Chorus"]
    track = song.tracks[2]
    assert [string.value for string in track.strings] == list(GUITAR.strings)
    notes = [
        item
        for measure in track.measures
        for beat in measure.voices[0].beats
        for item in beat.notes
        if item.type == guitarpro.NoteType.normal
    ]
    assert [track.strings[item.string - 1].value + item.value for item in notes] == [
        item.pitch for item in project.performances[3].notes
    ]
    # 값 1이 4분의 1음이므로 온음 벤딩은 4입니다.
    assert [item.effect.bend.value if item.effect.bend else 0 for item in notes[:3]] == [0, 4, 0]
    assert notes[2].effect.slides
    assert notes[4].effect.hammer
    assert notes[6].effect.palmMute
    assert notes[7].effect.vibrato


def test_musicxml_file(exported) -> None:
    folder, project, files = exported
    path = folder / files["musicxml"].path
    score = music21.converter.parse(str(path))
    assert score.metadata.bestTitle == project.title
    names = [part.partName for part in score.parts]
    assert names == ["드럼", "베이스", "베이스", "기타", "기타", "피아노", "피아노"]
    for part in score.parts:
        for measure in part.getElementsByClass("Measure"):
            assert measure.duration.quarterLength == 4
    guitar = [
        item.pitch.midi
        for item in score.parts[3].recurse().notes
        if isinstance(item, music21.note.Note)
    ]
    assert guitar == [item.pitch for item in project.performances[3].notes]
    chords = [item.figure for item in score.recurse().getElementsByClass("ChordSymbol")]
    assert chords == ["C", "F#m"]
    marks = score.recurse().getElementsByClass("RehearsalMark")
    assert [(item.measureNumber, item.content) for item in marks] == [(1, "Intro"), (2, "Chorus")]
    text = path.read_text(encoding="utf-8")
    for mark in ("<bend-alter>2</bend-alter>", "P.M.", "vib.", "<midi-unpitched>37<", "<slide"):
        assert mark in text
    assert "Music21" not in "".join(text.split("<part-list>")[0].split("<encoding>")[0])


@pytest.mark.parametrize(("per_bar", "unit"), [(3, 4), (6, 8), (5, 4), (7, 8)])
def test_other_meters_fill_every_bar(tmp_path: Path, per_bar: int, unit: int, monkeypatch) -> None:
    monkeypatch.setattr(engraving, "find_musescore", lambda: None)
    project = build(per_bar=per_bar, unit=unit)
    _, scores = export_all(tmp_path, project, lambda ratio, message: None)
    paths = {file.format: file.path for file in scores if file.stem_id is None}
    for part in music21.converter.parse(str(tmp_path / paths["musicxml"])).parts:
        for measure in part.getElementsByClass("Measure"):
            assert measure.duration.quarterLength == pytest.approx(per_bar * 4 / unit)
    song = guitarpro.parse(str(tmp_path / paths["gp5"]), encoding="utf-8")
    assert song.measureHeaders[0].timeSignature.numerator == per_bar


@pytest.mark.skipif(find_musescore() is None, reason="MuseScore가 설치되어 있지 않음")
def test_pdf_pages_have_music(exported) -> None:
    folder, _, files = exported
    printed = [file for file in files.values() if file.path and file.path.endswith(".pdf")]
    assert [file.id for file in printed] == [
        "pdf-all", "pdf-drums", "pdf-bass", "pdf-guitar", "pdf-piano",
    ]  # fmt: skip
    for file in printed:
        page = pypdfium2.PdfDocument(folder / file.path)[0]
        gray = page.render(scale=1).to_pil().convert("L")
        assert sum(gray.histogram()[:128]) > 2000


def test_without_musescore_only_pdf_is_missing(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(engraving, "find_musescore", lambda: None)
    midi, scores = export_all(tmp_path, build(), lambda ratio, message: None)
    assert midi[0].path
    for file in scores:
        if file.format != "pdf":
            assert file.path
        elif file.stem_id != "vocals":
            assert file.reason == (
                "PDF를 만들려면 MuseScore 4를 설치해 주세요. 설치 파일에는 MuseScore가 들어 있지 않습니다."
            )


def test_song_without_notes(tmp_path: Path) -> None:
    project = build()
    project.performances = [
        Performance(stem_id=item.stem_id, empty_reason="악기 소리가 없음")
        for item in project.performances
    ]
    midi, scores = export_all(tmp_path, project, lambda ratio, message: None)
    assert all(file.path is None and file.reason for file in [*midi, *scores])


def test_note_names_follow_the_key() -> None:
    assert note_name(70, 0) == ("Bb", 4)
    assert note_name(70, 5) == ("A#", 4)
    assert note_name(63, -3) == ("Eb", 4)
    assert note_name(71, -7) == ("Cb", 5)
    assert note_name(60, 7) == ("B#", 3)
    for fifths in range(-7, 8):
        for pitch in range(21, 109):
            name, octave = note_name(pitch, fifths)
            sounding = music21.pitch.Pitch(name.replace("b", "-"), octave=octave)
            assert sounding.midi == pitch
