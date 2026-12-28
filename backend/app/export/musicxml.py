# Copyright (c) 2026 anyplan75. All rights reserved.
"""오선보와 타브 악보를 MusicXML로 만듭니다."""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from fractions import Fraction
from pathlib import Path

from music21 import (
    articulations,
    bar,
    chord,
    clef,
    duration,
    expressions,
    harmony,
    instrument,
    interval,
    key,
    layout,
    metadata,
    meter,
    note,
    percussion,
    pitch,
    spanner,
    stream,
    tempo,
    tie,
)

from ..schema import STEM_NAMES, Chord, MusicalKey, Performance, PerformedNote, StemId
from ..timeline import Timeline
from ..transcription.drums import DRUM_NAMES
from ..transcription.fretboard import BASS, GUITAR, Fretboard
from .layout import Bar, Span, Symbol, write_bars
from .midi import PROGRAMS
from .spelling import key_fifths, note_name

_NO_CHORD = "N.C."

# GM 드럼 번호마다 오선에서의 자리와 머리 모양
_DRUM_PLACES = {
    36: ("F", 4, "normal"),
    38: ("C", 5, "normal"),
    41: ("A", 4, "normal"),
    45: ("B", 4, "normal"),
    47: ("D", 5, "normal"),
    50: ("E", 5, "normal"),
    42: ("G", 5, "x"),
    46: ("G", 5, "circle-x"),
    49: ("A", 5, "x"),
    51: ("F", 5, "x"),
}
# 음역이 이 두 음을 모두 넘으면 높은음자리와 낮은음자리에 나누어 적습니다.
_LOW, _MIDDLE_C, _HIGH = 48, 60, 72
_LINK_WORDS = {"hammer_on": "H", "pull_off": "P"}
_BOARDS: dict[StemId, Fretboard] = {"guitar": GUITAR, "bass": BASS}


def write_musicxml(
    path: Path,
    title: str,
    performances: list[Performance],
    timeline: Timeline,
    span: Span,
    signature_key: MusicalKey | None,
    chords: list[Chord],
) -> None:
    writer = _ScoreWriter(timeline, span, signature_key)
    score = stream.Score()
    score.metadata = metadata.Metadata(title=title)
    top = True
    for performance in performances:
        staves = writer.staves(performance)
        if top:
            writer.add_chords(staves[0], chords)
            writer.add_tempo(staves[0])
            top = False
        for staff in staves:
            score.insert(0, staff)
        if len(staves) > 1:
            symbol = "bracket" if performance.stem_id in _BOARDS else "brace"
            name = STEM_NAMES[performance.stem_id]
            score.insert(0, layout.StaffGroup(staves, name=name, symbol=symbol))
    path.parent.mkdir(parents=True, exist_ok=True)
    # 마디와 붙임줄은 이미 나누어 두었으므로 music21이 다시 고치지 않게 합니다.
    score.write("musicxml", fp=str(path), makeNotation=False)
    _finish(path, [item.stem_id for item in performances])


class _ScoreWriter:
    def __init__(self, timeline: Timeline, span: Span, signature_key: MusicalKey | None) -> None:
        self._timeline = timeline
        self._span = span
        self._fifths = key_fifths(signature_key)

    def staves(self, performance: Performance) -> list[stream.Part]:
        stem_id = performance.stem_id
        notes = performance.notes
        if stem_id == "piano":
            right = [item for item in notes if item.hand != "left"]
            left = [item for item in notes if item.hand == "left"]
            return [
                self._staff(stem_id, right, clef.TrebleClef(), "right"),
                self._staff(stem_id, left, clef.BassClef(), "left"),
            ]
        if stem_id == "guitar":
            return [
                self._staff(stem_id, notes, clef.Treble8vbClef(), "staff"),
                self._staff(stem_id, notes, clef.TabClef(), "tab"),
            ]
        if stem_id == "bass":
            return [
                self._staff(stem_id, notes, clef.Bass8vbClef(), "staff"),
                self._staff(stem_id, notes, clef.TabClef(), "tab"),
            ]
        if stem_id == "drums":
            return [self._staff(stem_id, notes, clef.PercussionClef(), "drums")]
        pitches = sorted(item.pitch for item in notes)
        if stem_id == "other" and pitches[0] < _LOW and pitches[-1] > _HIGH:
            high = [item for item in notes if item.pitch >= _MIDDLE_C]
            low = [item for item in notes if item.pitch < _MIDDLE_C]
            return [
                self._staff(stem_id, high, clef.TrebleClef(), "right"),
                self._staff(stem_id, low, clef.BassClef(), "left"),
            ]
        is_low = pitches[len(notes) // 2] < _MIDDLE_C - 3
        return [
            self._staff(stem_id, notes, clef.BassClef() if is_low else clef.TrebleClef(), "staff")
        ]

    def _staff(
        self, stem_id: StemId, notes: list[PerformedNote], sign: clef.Clef, kind: str
    ) -> stream.Part:
        single = kind == "staff" and stem_id not in ("guitar", "bass") or kind == "drums"
        part = (stream.Part if single else stream.PartStaff)(id=f"{stem_id}-{kind}")
        part.partName = STEM_NAMES[stem_id]
        sound = instrument.Instrument(instrumentName=STEM_NAMES[stem_id])
        sound.midiProgram = PROGRAMS.get(stem_id, 0)
        part.insert(0, sound)
        bars = write_bars(
            notes,
            self._timeline,
            self._span,
            one_voice=stem_id in ("bass", "vocals"),
            percussive=stem_id == "drums",
        )
        signature = self._timeline.signature
        joined = _Joiner(part, notes, tab=kind == "tab")
        for index, symbols in enumerate(bars):
            measure = stream.Measure(number=index + 1)
            if index == 0:
                measure.insert(0, sign)
                if kind != "drums":
                    measure.insert(0, key.KeySignature(self._fifths))
                measure.insert(
                    0, meter.TimeSignature(f"{signature.numerator}/{signature.denominator}")
                )
            for item in self._write_bar(symbols, kind, joined):
                measure.insert(item[0], item[1])
            if index == len(bars) - 1:
                measure.rightBarline = bar.Barline("final")
            part.append(measure)
        joined.close()
        if kind != "drums":
            _show_accidentals(part, self._fifths)
        if kind != "tab":
            for measure in part.getElementsByClass(stream.Measure):
                measure.makeBeams(inPlace=True)
        return part

    def _write_bar(self, symbols: Bar, kind: str, joined: _Joiner) -> list[tuple]:
        if len(symbols) == 1 and not symbols[0].notes or not any(s.notes for s in symbols):
            rest = note.Rest(quarterLength=self._timeline.bar)
            rest.fullMeasure = True
            return [(0, rest)]
        written = []
        for symbol in symbols:
            element = self._element(symbol, kind)
            written.append((symbol.start, element))
            if symbol.notes and kind != "drums":
                words = joined.add(symbol, element)
                written.extend((symbol.start, _word(text)) for text in words)
        return written

    def _element(self, symbol: Symbol, kind: str) -> note.GeneralNote:
        length = _duration(symbol)
        if not symbol.notes:
            return note.Rest(duration=length)
        items = [self._note(item, kind) for item in symbol.notes]
        if len(items) == 1:
            element = items[0]
        elif kind == "drums":
            element = percussion.PercussionChord(items)
        else:
            element = chord.Chord(items)
        if kind == "tab":
            # 길이는 위의 오선이 보여 주므로 타브에는 숫자만 적습니다.
            for item in (element, *items):
                item.stemDirection = "noStem"
        element.duration = length
        if symbol.from_previous or symbol.into_next:
            both = symbol.from_previous and symbol.into_next
            kind_of_tie = "continue" if both else ("stop" if symbol.from_previous else "start")
            for item in items:
                item.tie = tie.Tie(kind_of_tie)
        return element

    def _note(self, item: PerformedNote, kind: str) -> note.Note | note.Unpitched:
        if kind == "drums":
            step, octave, head = _DRUM_PLACES[item.pitch]
            hit = note.Unpitched(displayName=f"{step}{octave}")
            hit.notehead = head
            return hit
        name, octave = note_name(item.pitch, self._fifths)
        written = note.Note(pitch.Pitch(name.replace("b", "-"), octave=octave))
        if item.technique("ghost"):
            written.noteheadParenthesis = True
        if kind == "tab":
            assert item.string is not None and item.fret is not None
            written.articulations = [
                articulations.StringIndication(item.string + 1),
                articulations.FretIndication(item.fret),
            ]
        return written

    def add_chords(self, staff: stream.Part, chords: list[Chord]) -> None:
        measures = list(staff.getElementsByClass(stream.Measure))
        taken: dict[tuple[int, Fraction], harmony.Harmony] = {}
        for item in chords:
            quarter = self._timeline.quarter_at(item.start_sec) - float(
                self._span.first * self._timeline.bar
            )
            beat = max(0, round(quarter / float(self._timeline.beat))) * self._timeline.beat
            index = int(beat // self._timeline.bar)
            if index < len(measures):
                taken[index, beat % self._timeline.bar] = _harmony(item.symbol)
        for (index, offset), symbol in taken.items():
            measures[index].insert(offset, symbol)

    def add_tempo(self, staff: stream.Part) -> None:
        beats = float(self._timeline.bar)
        seconds = self._timeline.time_at(beats * 4) - self._timeline.time_at(0)
        mark = tempo.MetronomeMark(number=round(60 * beats * 4 / seconds))
        staff.getElementsByClass(stream.Measure).first().insert(0, mark)


class _Joiner:
    """슬라이드, 해머온, 풀오프처럼 두 음에 걸치는 표시와 타브의 주법 표시를 붙입니다."""

    def __init__(self, part: stream.Part, notes: list[PerformedNote], tab: bool) -> None:
        self._part = part
        self._tab = tab
        self._before: dict[int, int] = {}
        latest: dict[int | None, int] = {}
        for item in notes:
            if item.link is not None and item.string in latest:
                self._before[item.id] = latest[item.string]
            latest[item.string] = item.id
        self._last: dict[int, note.Note] = {}
        self._muted = False

    def add(self, symbol: Symbol, element: note.GeneralNote) -> list[str]:
        """음표에 표시를 붙이고, 음표 위에 적을 글자를 돌려줍니다."""
        parts = element.notes if isinstance(element, chord.Chord) else (element,)
        by_pitch = {part.pitch.midi: part for part in parts}
        words: list[str] = []
        for item in symbol.notes:
            if not symbol.from_previous:
                self._link(item, element)
                if self._tab:
                    _add_bend(item, by_pitch[item.pitch])
                    words += self._words(item)
            self._last[item.id] = element
        if self._tab and not symbol.from_previous:
            muted = any(item.technique("palm_mute") for item in symbol.notes)
            if muted and not self._muted:
                words.append("P.M.")
            self._muted = muted
        return list(dict.fromkeys(words))

    def _link(self, item: PerformedNote, element: note.GeneralNote) -> None:
        origin = self._last.get(self._before.get(item.id, -1))
        if origin is None:
            return
        if item.link == "slide":
            line = spanner.Glissando(origin, element)
            line.lineType = "solid"
            line.slideType = "continuous"
            self._part.insert(0, line)
        else:
            self._part.insert(0, spanner.Slur(origin, element))

    def _words(self, item: PerformedNote) -> list[str]:
        words = []
        if item.id in self._before and item.link in _LINK_WORDS:
            words.append(_LINK_WORDS[item.link])
        if item.technique("vibrato"):
            words.append("vib.")
        return words

    def close(self) -> None:
        self._last.clear()


def _add_bend(item: PerformedNote, written: note.Note) -> None:
    bends = [technique for technique in item.techniques if technique.kind == "bend"]
    if not bends:
        return
    mark = articulations.FretBend()
    mark.bendAlter = interval.Interval(max(1, round(max(bend.semitones for bend in bends))))
    if item.technique("release"):
        mark.release = 0
    written.articulations.append(mark)


def _word(text: str) -> expressions.TextExpression:
    word = expressions.TextExpression(text)
    word.placement = "above"
    word.style.fontSize = 9
    return word


def _duration(symbol: Symbol) -> duration.Duration:
    length = duration.Duration(symbol.written)
    if symbol.is_triplet:
        length.appendTuplet(duration.Tuplet(3, 2, "eighth"))
    return length


def _harmony(symbol: str) -> harmony.Harmony:
    if symbol == _NO_CHORD:
        return harmony.NoChord(_NO_CHORD)
    match = re.fullmatch(r"([A-G])([#b]?)(.*)", symbol)
    if match is None:
        raise ValueError(f"읽을 수 없는 코드입니다: {symbol}")
    root = match[1] + match[2].replace("b", "-")
    return harmony.ChordSymbol(root + match[3])


def _show_accidentals(part: stream.Part, fifths: int) -> None:
    """조표와 다른 음, 한 마디 안에서 바뀐 음에만 임시표를 보입니다."""
    signature = key.KeySignature(fifths)
    altered = {item.step: item.accidental.name for item in signature.alteredPitches}
    for measure in part.getElementsByClass(stream.Measure):
        current: dict[tuple[str, int], str] = {}
        for element in measure.notes:
            if isinstance(element, harmony.Harmony):
                continue
            for item in element.pitches:
                place = (item.step, item.octave)
                name = item.accidental.name if item.accidental else "natural"
                expected = current.get(place, altered.get(item.step, "natural"))
                tied = element.tie is not None and element.tie.type != "start"
                if name != expected and not tied:
                    if item.accidental is None:
                        item.accidental = pitch.Accidental("natural")
                    item.accidental.displayStatus = True
                elif item.accidental is not None:
                    item.accidental.displayStatus = False
                current[place] = name


def _finish(path: Path, stems: list[StemId]) -> None:
    """music21이 적지 못하는 타브 줄 수와 조율, 드럼 소리 번호를 채웁니다."""
    tree = ET.parse(path)
    root = tree.getroot()
    # 작곡가를 비워 두면 music21이 자기 이름을 적습니다.
    identification = root.find("identification")
    assert identification is not None
    for creator in identification.findall("creator"):
        identification.remove(creator)
    headers = root.findall("part-list/score-part")
    for part, header, stem_id in zip(root.findall("part"), headers, stems, strict=True):
        if stem_id == "drums":
            _name_drum_sounds(part, header)
        elif stem_id in _BOARDS:
            _describe_board(part, _BOARDS[stem_id])
    ET.indent(tree)
    tree.write(path, encoding="utf-8", xml_declaration=True)


def _describe_board(part: ET.Element, board: Fretboard) -> None:
    attributes = part.find("measure/attributes")
    assert attributes is not None
    details = ET.SubElement(attributes, "staff-details", number="2")
    ET.SubElement(details, "staff-lines").text = str(len(board.strings))
    for line, open_pitch in enumerate(reversed(board.strings), start=1):
        tuning = ET.SubElement(details, "staff-tuning", line=str(line))
        name, octave = note_name(open_pitch, 0)
        ET.SubElement(tuning, "tuning-step").text = name[0]
        ET.SubElement(tuning, "tuning-octave").text = str(octave)


def _name_drum_sounds(part: ET.Element, header: ET.Element) -> None:
    for tag in ("score-instrument", "midi-instrument"):
        for item in header.findall(tag):
            header.remove(item)
    by_place = {place: pitch_ for pitch_, place in _DRUM_PLACES.items()}
    ids = {}
    for number in _DRUM_PLACES:
        ids[number] = f"{header.get('id')}-I{number}"
        sound = ET.SubElement(header, "score-instrument", id=ids[number])
        ET.SubElement(sound, "instrument-name").text = DRUM_NAMES[number]
    for number, identity in ids.items():
        sound = ET.SubElement(header, "midi-instrument", id=identity)
        ET.SubElement(sound, "midi-channel").text = "10"
        # MusicXML은 미디 번호를 1부터 셉니다.
        ET.SubElement(sound, "midi-unpitched").text = str(number + 1)
    for item in part.iter("note"):
        place = item.find("unpitched")
        if place is None:
            continue
        head = item.findtext("notehead") or "normal"
        key_ = (place.findtext("display-step"), int(place.findtext("display-octave")), head)
        after = [index for index, child in enumerate(item) if child.tag in ("duration", "tie")]
        item.insert(after[-1] + 1, ET.Element("instrument", id=ids[by_place[key_]]))
