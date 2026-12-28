# Copyright (c) 2026 anyplan75. All rights reserved.
"""기타, 베이스, 드럼을 Guitar Pro 5 파일로 만듭니다."""

from __future__ import annotations

from pathlib import Path

import guitarpro
from guitarpro import models as gp

from ..schema import (
    STEM_NAMES,
    MusicalKey,
    Performance,
    PerformedNote,
    SongFormMarker,
    StemId,
)
from ..timeline import Timeline
from ..transcription.fretboard import BASS, GUITAR
from .layout import Bar, Span, Symbol, section_bar, write_bars
from .spelling import key_fifths, unplayable_text

SUPPORTED: tuple[StemId, ...] = ("guitar", "bass", "drums")

_PROGRAMS: dict[StemId, int] = {"guitar": 27, "bass": 33, "drums": 0}
_CHANNELS: dict[StemId, tuple[int, int]] = {"guitar": (0, 1), "bass": (2, 3), "drums": (9, 9)}
_COLORS = {"guitar": gp.Color(255, 0, 0), "bass": gp.Color(0, 120, 255)}
# PyGuitarPro의 벤딩 값 1은 4분의 1음입니다. 반음은 2입니다.
_BEND_PER_SEMITONE = 2
_DRUM_LINES = 6
# 파일 형식에 문자표 표시가 없습니다. MuseScore는 트랙 이름을 UTF-8로 읽습니다.
# 곡 제목은 어떤 문자표로 적어도 MuseScore에서 한글이 깨집니다.
TEXT_ENCODING = "utf-8"
# 제목 칸은 255바이트이고 한글은 한 글자가 3바이트입니다.
_LONGEST_TITLE = 80


def write_guitar_pro(
    path: Path,
    title: str,
    performances: list[Performance],
    timeline: Timeline,
    span: Span,
    key: MusicalKey | None,
    sections: list[SongFormMarker],
) -> None:
    song = gp.Song(title=title[:_LONGEST_TITLE], tracks=[], measureHeaders=[])
    song.key = _key_signature(key)
    _add_headers(song, timeline, span)
    for marker in sections:
        song.measureHeaders[section_bar(marker, timeline, span)].marker = gp.Marker(marker.label)
    for number, performance in enumerate(performances, start=1):
        song.tracks.append(_track(song, number, performance, timeline, span))
    _mark_tempo(song, timeline, span)
    path.parent.mkdir(parents=True, exist_ok=True)
    guitarpro.write(song, str(path), version=(5, 1, 0), encoding=TEXT_ENCODING)


def _key_signature(key: MusicalKey | None) -> gp.KeySignature:
    minor = key is not None and key.mode == "minor"
    return gp.KeySignature((key_fifths(key), int(minor)))


def _add_headers(song: gp.Song, timeline: Timeline, span: Span) -> None:
    start = gp.Duration.quarterTime
    for number in range(1, span.count + 1):
        header = gp.MeasureHeader(number=number, start=start, keySignature=song.key)
        signature = timeline.signature(span.first + number - 1)
        header.timeSignature = gp.TimeSignature(
            numerator=signature.numerator,
            denominator=gp.Duration(value=signature.denominator),
        )
        song.addMeasureHeader(header)
        start = header.end


def _track(
    song: gp.Song, number: int, performance: Performance, timeline: Timeline, span: Span
) -> gp.Track:
    stem_id = performance.stem_id
    drums = stem_id == "drums"
    board = {"guitar": GUITAR, "bass": BASS}.get(stem_id)
    opens = board.strings if board else (0,) * _DRUM_LINES
    channel, effect_channel = _CHANNELS[stem_id]
    track = gp.Track(
        song,
        number=number,
        name=STEM_NAMES[stem_id],
        isPercussionTrack=drums,
        fretCount=24,
        strings=[gp.GuitarString(index, value) for index, value in enumerate(opens, start=1)],
        channel=gp.MidiChannel(channel, effect_channel, instrument=_PROGRAMS[stem_id]),
    )
    if stem_id in _COLORS:
        track.color = _COLORS[stem_id]
    leads_to = _next_links(performance.notes)
    bars = write_bars(
        performance.notes, timeline, span, one_voice=stem_id == "bass", percussive=drums
    )
    for measure, bar in zip(track.measures, bars, strict=True):
        _fill(measure.voices[0], bar, leads_to, drums, song.key.value[0])
    return track


def _next_links(notes: list[PerformedNote]) -> dict[int, str]:
    """Guitar Pro는 슬라이드와 해머온을 도착하는 음이 아니라 출발하는 음에 적습니다."""
    links: dict[int, str] = {}
    latest: dict[int | None, PerformedNote] = {}
    for note in notes:
        if note.link is not None and note.string in latest:
            links[latest[note.string].id] = note.link
        latest[note.string] = note
    return links


def _fill(voice: gp.Voice, bar: Bar, leads_to: dict[int, str], drums: bool, fifths: int) -> None:
    for symbol in bar:
        beat = gp.Beat(voice, status=gp.BeatStatus.normal, duration=_duration(symbol))
        notes = symbol.notes if drums else [note for note in symbol.notes if note.fret is not None]
        if not notes:
            beat.status = gp.BeatStatus.rest
        if not drums and not symbol.from_previous:
            beat.text = unplayable_text(symbol.notes, fifths)
        # 드럼은 줄이 의미가 없지만 한 줄에 한 음만 적을 수 있어 차례로 나눕니다.
        for line, note in enumerate(notes[:_DRUM_LINES], start=1):
            beat.notes.append(_note(beat, note, symbol, line, leads_to, drums))
        voice.beats.append(beat)


def _duration(symbol: Symbol) -> gp.Duration:
    tuplet = gp.Tuplet(3, 2) if symbol.is_triplet else gp.Tuplet()
    return gp.Duration(value=symbol.base, isDotted=symbol.is_dotted, tuplet=tuplet)


def _note(
    beat: gp.Beat,
    note: PerformedNote,
    symbol: Symbol,
    line: int,
    leads_to: dict[int, str],
    drums: bool,
) -> gp.Note:
    if drums:
        value, string = note.pitch, line
    else:
        assert note.fret is not None and note.string is not None
        value, string = note.fret, note.string + 1
    written = gp.Note(beat, value=value, string=string, velocity=_dynamic(note.velocity))
    written.type = gp.NoteType.tie if symbol.from_previous else gp.NoteType.normal
    effect = written.effect
    effect.vibrato = note.technique("vibrato") is not None
    effect.palmMute = note.technique("palm_mute") is not None
    effect.ghostNote = note.technique("ghost") is not None
    if not symbol.from_previous:
        effect.bend = _bend(note)
    if not symbol.into_next:
        link = leads_to.get(note.id)
        if link == "slide":
            effect.slides = [gp.SlideType.legatoSlideTo]
        effect.hammer = link in ("hammer_on", "pull_off")
    return written


def _dynamic(velocity: int) -> int:
    """Guitar Pro의 여덟 단계 셈여림 중 가까운 값으로 맞춥니다."""
    step = round((velocity - gp.Velocities.minVelocity) / gp.Velocities.velocityIncrement)
    return gp.Velocities.minVelocity + min(7, max(0, step)) * gp.Velocities.velocityIncrement


def _bend(note: PerformedNote) -> gp.BendEffect | None:
    moves = [item for item in note.techniques if item.kind in ("bend", "release")]
    if not moves:
        return None
    length = note.end_sec - note.start_sec
    points: list[gp.BendPoint] = []

    def add(time: float, semitones: float) -> None:
        ratio = min(1.0, max(0.0, (time - note.start_sec) / length))
        position = round(ratio * gp.BendEffect.maxPosition)
        value = round(semitones * _BEND_PER_SEMITONE)
        if points and points[-1].position == position:
            points[-1].value = value
        else:
            points.append(gp.BendPoint(position, value))

    height = 0.0
    add(note.start_sec, 0.0)
    for move in moves:
        add(move.start_sec, height)
        height = move.semitones
        add(move.end_sec, height)
    if points[-1].position < gp.BendEffect.maxPosition:
        points.append(gp.BendPoint(gp.BendEffect.maxPosition, points[-1].value))
    released = moves[-1].kind == "release"
    return gp.BendEffect(
        type=gp.BendType.bendRelease if released else gp.BendType.bend,
        value=max(point.value for point in points),
        points=points,
    )


def _mark_tempo(song: gp.Song, timeline: Timeline, span: Span) -> None:
    """마디마다 원곡의 빠르기를 적습니다. 정수만 쓸 수 있어 바뀔 때만 적습니다."""
    previous = None
    for index, measure in enumerate(song.tracks[0].measures):
        bar = span.first + index
        seconds = timeline.time_at(timeline.bar_start(bar + 1)) - timeline.time_at(
            timeline.bar_start(bar)
        )
        tempo = min(999, max(1, round(60 * float(timeline.bar_length(bar)) / seconds)))
        if previous is None:
            song.tempo = tempo
        elif abs(tempo - previous) > 1:
            change = gp.MixTableChange(tempo=gp.MixTableItem(value=tempo), hideTempo=True)
            measure.voices[0].beats[0].effect.mixTableChange = change
        else:
            continue
        previous = tempo
