# Copyright (c) 2026 anyplan75. All rights reserved.
"""연주 내용을 표준 미디 파일로 만듭니다.

빠르기표를 원곡의 박에 맞추므로, 미디의 마디와 원곡의 마디가 맞고 음표는 원곡과 같은
시각에 울립니다.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import mido
import numpy as np

from ..schema import STEM_NAMES, MusicalKey, Performance, PerformedNote, StemId, TimeSignature
from ..timeline import Timeline

TICKS_PER_QUARTER = 480
_SIXTEENTH = TICKS_PER_QUARTER // 4

# 벤딩이 다른 줄의 음까지 끌어올리지 않게 기타는 줄마다 채널을 따로 씁니다.
GUITAR_CHANNELS = range(6)
CHANNELS: dict[StemId, int] = {"bass": 6, "piano": 7, "vocals": 8, "drums": 9, "other": 10}
# 칠 수 있는 줄이 없는 기타 음도 소리는 나야 하므로 따로 둡니다.
_UNPLACED_GUITAR = 11
PROGRAMS: dict[StemId, int] = {"vocals": 53, "bass": 33, "guitar": 27, "piano": 0, "other": 48}

BEND_RANGE = 12
_BEND_STEP = 12
_SUSTAIN = 64

# 같은 순간의 메시지 순서: 앞 음을 끝내고, 음높이를 맞춘 뒤, 새 음을 냅니다.
_OFF, _CONTROL, _ON = 0, 1, 2


@dataclass
class _Events:
    items: list[tuple[int, int, mido.Message]] = field(default_factory=list)

    def add(self, tick: int, order: int, message: mido.Message) -> None:
        self.items.append((max(0, tick), order, message))

    def to_track(self, name: str, setup: list[mido.Message]) -> mido.MidiTrack:
        track = mido.MidiTrack([mido.MetaMessage("track_name", name=name), *setup])
        now = 0
        for tick, _, message in sorted(self.items, key=lambda item: item[:2]):
            track.append(message.copy(time=tick - now))
            now = tick
        return track


class TempoGrid:
    """마디마다 빠르기를 맞춰 초를 틱으로 바꿉니다. 틱 0은 원곡의 0초입니다."""

    def __init__(self, timeline: Timeline, end: float) -> None:
        self.pickup = 0
        downbeat = timeline.time_at(0)
        # 첫 마디보다 앞선 시간은 16분음표 단위의 못갖춘마디로 적습니다.
        if downbeat > 0.005:
            self.pickup = max(
                1, round((timeline.quarter_at(downbeat) - timeline.quarter_at(0)) * 4)
            )
        times, ticks = [0.0], [0]
        if self.pickup:
            times.append(downbeat)
            ticks.append(self.pickup * _SIXTEENTH)
        bar = 1
        while times[-1] < end or len(times) < 2:
            quarter = timeline.bar_start(bar)
            times.append(timeline.time_at(quarter))
            ticks.append(self.pickup * _SIXTEENTH + round(quarter * TICKS_PER_QUARTER))
            bar += 1
        self._bars = bar
        self._times, self._ticks = np.array(times), np.array(ticks)

    def tick(self, time: float) -> int:
        return round(float(np.interp(time, self._times, self._ticks)))

    def conductor_track(self, timeline: Timeline, key: MusicalKey | None) -> mido.MidiTrack:
        events = _Events()
        whole = round(timeline.bar_length(-1) * 4)
        if self.pickup % whole:
            events.add(0, 0, _time_signature(_shorten(self.pickup % whole, 16)))
        first = timeline.signature(0)
        events.add(self.pickup % whole * _SIXTEENTH, 0, _time_signature(first))
        for bar in range(1, self._bars):
            if timeline.signature(bar) != timeline.signature(bar - 1):
                tick = self.pickup * _SIXTEENTH + round(timeline.bar_start(bar) * TICKS_PER_QUARTER)
                events.add(tick, 0, _time_signature(timeline.signature(bar)))
        if key is not None:
            name = key.tonic + ("m" if key.mode == "minor" else "")
            events.add(0, 0, mido.MetaMessage("key_signature", key=_midi_key(name)))
        previous = None
        for index in range(len(self._ticks) - 1):
            quarters = (self._ticks[index + 1] - self._ticks[index]) / TICKS_PER_QUARTER
            seconds = self._times[index + 1] - self._times[index]
            tempo = int(np.clip(round(seconds / quarters * 1e6), 1, 0xFFFFFF))
            if tempo != previous:
                events.add(int(self._ticks[index]), 0, mido.MetaMessage("set_tempo", tempo=tempo))
            previous = tempo
        return events.to_track("빠르기", [])


def write_midi(
    path: Path, performances: list[Performance], timeline: Timeline, key: MusicalKey | None
) -> dict[str, int | dict[int, int]]:
    """파일을 쓰고, 실제로 들어간 메시지 수를 돌려줍니다."""
    end = max(note.end_sec for item in performances for note in item.notes) + 1
    grid = TempoGrid(timeline, end)
    # 트랙 이름의 한글은 UTF-8로 적습니다.
    file = mido.MidiFile(type=1, ticks_per_beat=TICKS_PER_QUARTER, charset="utf-8")
    file.tracks.append(grid.conductor_track(timeline, key))
    for performance in performances:
        file.tracks.append(instrument_track(performance, grid))
    path.parent.mkdir(parents=True, exist_ok=True)
    file.save(str(path))
    return _count(file)


def _count(file: mido.MidiFile) -> dict[str, int | dict[int, int]]:
    messages = [message for track in file.tracks for message in track]
    hits: dict[int, int] = {}
    for message in messages:
        if message.type == "note_on" and message.channel == CHANNELS["drums"]:
            hits[message.note] = hits.get(message.note, 0) + 1
    return {
        "note_count": sum(message.type == "note_on" for message in messages),
        "pitch_bend_count": sum(
            message.type == "pitchwheel" and message.pitch != 0 for message in messages
        ),
        "sustain_count": sum(
            message.type == "control_change" and message.control == _SUSTAIN and message.value >= 64
            for message in messages
        ),
        "drum_counts": dict(sorted(hits.items())),
    }


class SampleGrid:
    """틱 하나를 소리 표본 하나로 봅니다. 소리를 만들 때 써서 시각을 반올림하지 않습니다."""

    def __init__(self, rate: int) -> None:
        self._rate = rate

    def tick(self, time: float) -> int:
        return round(time * self._rate)


def instrument_track(performance: Performance, grid: TempoGrid | SampleGrid) -> mido.MidiTrack:
    stem_id = performance.stem_id
    events = _Events()
    setup: list[mido.Message] = []
    if stem_id == "guitar":
        unplaced = [note for note in performance.notes if note.string is None]
        for channel in (*GUITAR_CHANNELS, *([_UNPLACED_GUITAR] if unplaced else [])):
            setup += _bend_range(channel)
            setup.append(mido.Message("program_change", channel=channel, program=PROGRAMS[stem_id]))
        for string in GUITAR_CHANNELS:
            _add_string(events, [note for note in performance.notes if note.string == string], grid)
        _add_notes(events, unplaced, _UNPLACED_GUITAR, grid)
    else:
        channel = CHANNELS[stem_id]
        if stem_id != "drums":
            setup.append(mido.Message("program_change", channel=channel, program=PROGRAMS[stem_id]))
        _add_notes(events, performance.notes, channel, grid)
    for press in performance.pedal:
        for time, value in ((press.start_sec, 127), (press.end_sec, 0)):
            message = mido.Message(
                "control_change", channel=CHANNELS[stem_id], control=_SUSTAIN, value=value
            )
            events.add(grid.tick(time), _CONTROL, message)
    return events.to_track(STEM_NAMES[stem_id], setup)


def _bend_range(channel: int) -> list[mido.Message]:
    # 음원마다 기본 벤딩 폭이 달라 폭을 정해 두는 표준 메시지(RPN 0)를 먼저 보냅니다.
    values = ((101, 0), (100, 0), (6, BEND_RANGE), (38, 0), (101, 127), (100, 127))
    return [
        mido.Message("control_change", channel=channel, control=control, value=value)
        for control, value in values
    ]


def _add_notes(
    events: _Events, notes: list[PerformedNote], channel: int, grid: TempoGrid | SampleGrid
) -> None:
    following: dict[int, float] = {}
    for note in sorted(notes, key=lambda item: item.start_sec, reverse=True):
        # 같은 건반을 다시 치기 전에 앞 음을 끝내야 새 음이 잘리지 않습니다.
        end = min(note.end_sec, following.get(note.pitch, note.end_sec))
        following[note.pitch] = note.start_sec
        _add_note(events, channel, note.pitch, note.velocity, note.start_sec, end, grid)


def _add_note(
    events: _Events,
    channel: int,
    pitch: int,
    velocity: int,
    start: float,
    end: float,
    grid: TempoGrid | SampleGrid,
) -> None:
    first = grid.tick(start)
    last = max(first + 1, grid.tick(end))
    events.add(first, _ON, mido.Message("note_on", channel=channel, note=pitch, velocity=velocity))
    events.add(last, _OFF, mido.Message("note_off", channel=channel, note=pitch, velocity=0))


def _add_string(events: _Events, notes: list[PerformedNote], grid: TempoGrid | SampleGrid) -> None:
    """한 줄의 음을 채널 하나에 적습니다. 슬라이드로 이은 음은 다시 튕기지 않고 음높이만 옮깁니다."""
    notes = sorted(notes, key=lambda note: note.start_sec)
    wheel = 0
    index = 0
    while index < len(notes):
        chain = [notes[index]]
        while (
            index + len(chain) < len(notes)
            and notes[index + len(chain)].link == "slide"
            and _fits_bend(chain[0], notes[index + len(chain)])
        ):
            chain.append(notes[index + len(chain)])
        index += len(chain)
        limit = notes[index].start_sec if index < len(notes) else float("inf")

        first = chain[0]
        channel = first.string
        assert channel is not None
        start = grid.tick(first.start_sec)
        points = [
            (time, note.pitch - first.pitch + offset)
            for note in chain
            for time, offset in (note.pitch_curve or [(note.start_sec, 0.0)])
        ]
        initial = _wheel_value(points[0][1])
        if initial != wheel:
            events.add(start, _CONTROL, mido.Message("pitchwheel", channel=channel, pitch=initial))
            wheel = initial
        for time, offset in points:
            value = _wheel_value(offset)
            tick = grid.tick(time)
            if tick > start and abs(value - wheel) >= _BEND_STEP:
                events.add(tick, _CONTROL, mido.Message("pitchwheel", channel=channel, pitch=value))
                wheel = value
        end = min(chain[-1].end_sec, limit)
        _add_note(events, channel, first.pitch, first.velocity, first.start_sec, end, grid)


def _fits_bend(first: PerformedNote, note: PerformedNote) -> bool:
    highest = max((abs(offset) for _, offset in note.pitch_curve), default=0.0)
    return abs(note.pitch - first.pitch) + highest <= BEND_RANGE


def _wheel_value(semitones: float) -> int:
    # 5센트보다 작은 흔들림은 측정 오차라 0으로 둡니다.
    if abs(semitones) < 0.05:
        return 0
    return int(np.clip(round(semitones / BEND_RANGE * 8192), -8192, 8191))


def _time_signature(sign: TimeSignature) -> mido.MetaMessage:
    return mido.MetaMessage(
        "time_signature", numerator=sign.numerator, denominator=sign.denominator
    )


def _shorten(numerator: int, denominator: int) -> TimeSignature:
    while numerator % 2 == 0 and denominator > 4:
        numerator, denominator = numerator // 2, denominator // 2
    return TimeSignature(numerator=numerator, denominator=denominator)


def _midi_key(name: str) -> str:
    # 미디 조표에는 올림표나 내림표가 8개 이상인 조가 없어 같은 소리의 조로 적습니다.
    same = {"D#": "Eb", "G#": "Ab", "A#": "Bb", "Dbm": "C#m", "Gbm": "F#m", "Cbm": "Bm"}
    return same.get(name, name)
