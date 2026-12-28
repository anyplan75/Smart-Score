# Copyright (c) 2026 anyplan75. All rights reserved.
"""원래 분석 결과에 사용자의 수정 내용을 적용합니다.

항상 원본에서 다시 계산하므로 이조와 수정을 여러 번 되풀이해도 오차가 쌓이지 않습니다.
"""

from __future__ import annotations

import itertools
from collections.abc import Callable

from .drum_map import DRUM_NAMES
from .harmony import UnknownChord, prefers_flats, tidy_chord, transpose_chord, transpose_key
from .schema import (
    Beat,
    Chord,
    Edits,
    MeterPoint,
    MusicalKey,
    NoteEdit,
    Original,
    Performance,
    PerformedNote,
    Project,
    TimeSignature,
)
from .tempo import average_bpm, build_tempo_map
from .transcription.fretboard import BASS, GUITAR, refinger

_BOARDS = {"guitar": GUITAR, "bass": BASS}
_ALL_DELETED = "음표를 모두 지움"


class InvalidEdit(ValueError):
    """사용자에게 보여 줄 한국어 이유를 담습니다."""


def original_of(project: Project) -> Original:
    if project.original is not None:
        return project.original
    if project.analysis is None:
        raise ValueError("분석이 끝나지 않은 곡입니다.")
    return Original(
        analysis=project.analysis,
        tempo_map=project.tempo_map,
        beats=project.beats,
        chords=project.chords,
        performances=project.performances,
        song_form=project.song_form,
    )


def check_edits(original: Original, edits: Edits) -> None:
    """적용할 수 없는 수정이면 이유를 알립니다."""
    notes = {(item.stem_id, note.id): note for item in original.performances for note in item.notes}
    for edit in edits.notes:
        note = notes.get((edit.stem_id, edit.note_id))
        if note is None:
            raise InvalidEdit("고치려는 음표가 없습니다. 곡을 다시 열어 주세요.")
        pitch = note.pitch + edit.semitones
        if edit.stem_id == "drums" and pitch not in DRUM_NAMES:
            raise InvalidEdit("드럼에 없는 소리입니다.")
        if not 0 <= pitch <= 127:
            raise InvalidEdit("음이 너무 높거나 낮습니다.")
    for edit in edits.chords:
        if edit.index >= len(original.chords):
            raise InvalidEdit("고치려는 코드가 없습니다. 곡을 다시 열어 주세요.")
        try:
            tidy_chord(edit.symbol)
        except UnknownChord as error:
            raise InvalidEdit(str(error)) from None
    if (edits.numerator is None) != (edits.denominator is None):
        raise InvalidEdit("박자가 올바르지 않습니다.")


def apply_edits(project: Project, original: Original, edits: Edits) -> None:
    """원본에 수정을 적용해 곡의 위쪽 항목을 채웁니다."""
    untouched = edits.model_copy(update={"revision": 0}) == Edits()
    project.edits = edits
    if untouched:
        # 고친 것이 없으면 원본을 두 벌 저장하지 않습니다.
        project.original = None
        project.analysis = original.analysis
        project.tempo_map, project.beats = original.tempo_map, original.beats
        project.meters, project.chords = [], original.chords
        project.performances, project.song_form = original.performances, original.song_form
        return

    project.original = original
    offset = edits.offset_ms / 1000
    duration = project.audio.duration_sec
    beats, meters = _beats(original, edits, duration)
    project.beats = [
        Beat(time_sec=round(beat.time_sec + offset, 4), position=beat.position) for beat in beats
    ]
    project.meters = [
        meter.model_copy(update={"time_sec": round(meter.time_sec + offset, 4)}) for meter in meters
    ]
    tempo_map, bpm = original.tempo_map, original.analysis.bpm
    if beats != original.beats:
        tempo_map = build_tempo_map(beats)
        bpm = average_bpm([beat.time_sec for beat in beats])
    project.tempo_map = [
        point.model_copy(update={"time_sec": round(point.time_sec + offset, 4)})
        for point in tempo_map
    ]
    key = transpose_key(original.analysis.key, edits.transpose)
    project.analysis = original.analysis.model_copy(
        update={
            "bpm": bpm,
            "time_signature": TimeSignature(
                numerator=meters[0].numerator, denominator=meters[0].denominator
            ),
            "key": key,
        }
    )
    project.chords = _chords(original, edits, key, offset)
    project.performances = [_performance(item, edits, offset) for item in original.performances]
    project.song_form = [
        marker.model_copy(update={"time_sec": round(marker.time_sec + offset, 4)})
        for marker in (original.song_form if edits.song_form is None else edits.song_form)
    ]


def _beats(
    original: Original, edits: Edits, duration: float
) -> tuple[list[Beat], list[MeterPoint]]:
    times = [beat.time_sec for beat in original.beats]
    anchor = next((i for i, beat in enumerate(original.beats) if beat.position == 1), 0)

    scale = edits.beat_scale
    while scale > 1:
        halves = [(a + b) / 2 for a, b in itertools.pairwise(times)]
        merged = [time for pair in zip(times, halves, strict=False) for time in pair]
        times, anchor = [*merged, times[-1]], anchor * 2
        scale /= 2
    while scale < 1 and len(times) >= 4:
        times, anchor = times[anchor % 2 :: 2], anchor // 2
        scale *= 2

    if edits.bpm is not None:
        period = 60 / edits.bpm
        start = times[anchor] if edits.first_beat_sec is None else edits.first_beat_sec
        before = int(start // period)
        times = [
            start + index * period
            for index in range(-before, int((duration - start) // period) + 1)
        ]
        anchor = before
    elif edits.first_beat_sec is not None:
        anchor = _nearest(times, edits.first_beat_sec)
        shift = edits.first_beat_sec - times[anchor]
        times = [time + shift for time in times]

    base = original.analysis.time_signature
    first = MeterPoint(
        time_sec=0.0,
        numerator=edits.numerator or base.numerator,
        denominator=edits.denominator or base.denominator,
    )
    meters = [first]
    changes = {
        _nearest(times, change.time_sec): change
        for change in sorted(edits.meter_changes, key=lambda item: item.time_sec)
    }
    beats: list[Beat] = []
    begin, count = anchor, first.numerator
    for index, time in enumerate(times):
        change = changes.get(index)
        if change is not None:
            begin, count = index, change.numerator
            meters.append(
                MeterPoint(
                    time_sec=round(time, 4),
                    numerator=change.numerator,
                    denominator=change.denominator,
                )
            )
        beats.append(Beat(time_sec=round(time, 4), position=(index - begin) % count + 1))
    return beats, meters


def _nearest(times: list[float], target: float) -> int:
    return min(range(len(times)), key=lambda index: abs(times[index] - target))


def _chords(original: Original, edits: Edits, key: MusicalKey, offset: float) -> list[Chord]:
    renamed = {edit.index: edit for edit in edits.chords}
    flats = prefers_flats(key)
    chords = []
    for index, chord in enumerate(original.chords):
        edit = renamed.get(index)
        name, shift = chord.symbol, edits.transpose
        if edit is not None:
            name, shift = tidy_chord(edit.symbol), edits.transpose - edit.transpose
        chords.append(
            Chord(
                start_sec=round(chord.start_sec + offset, 4),
                end_sec=round(chord.end_sec + offset, 4),
                symbol=transpose_chord(name, shift, flats),
            )
        )
    return chords


def _performance(source: Performance, edits: Edits, offset: float) -> Performance:
    changes = {edit.note_id: edit for edit in edits.notes if edit.stem_id == source.stem_id}
    semitones = 0 if source.stem_id == "drums" else edits.transpose
    if not changes and not semitones and not offset:
        return source
    move = _mover(changes, semitones, offset)
    linked_to = _linked_from(source.notes)
    notes = []
    for note in source.notes:
        change = changes.get(note.id)
        if change is not None and change.deleted:
            continue
        moved = move(note)
        # 이어 치던 앞 음이 없어지거나 옮겨졌으면 새로 튕긴 음으로 봅니다.
        if note.link and (change or linked_to.get(note.id) in changes):
            moved.techniques = [item for item in moved.techniques if item.kind != note.link]
            moved.link = None
        notes.append(moved)
    notes.sort(key=lambda note: (note.start_sec, note.pitch))
    board = _BOARDS.get(source.stem_id)
    if board is not None and (changes or semitones):
        notes = refinger(notes, board)
    pedal = [
        press.model_copy(
            update={
                "start_sec": round(press.start_sec + offset, 4),
                "end_sec": round(press.end_sec + offset, 4),
            }
        )
        for press in source.pedal
    ]
    reason = source.empty_reason if notes or not source.notes else _ALL_DELETED
    return Performance(stem_id=source.stem_id, notes=notes, pedal=pedal, empty_reason=reason)


def _mover(
    changes: dict[int, NoteEdit], semitones: int, offset: float
) -> Callable[[PerformedNote], PerformedNote]:
    def move(note: PerformedNote) -> PerformedNote:
        change = changes.get(note.id)
        shift = offset + (change.seconds if change else 0.0)
        pitch = note.pitch + semitones + (change.semitones if change else 0)
        # 곡이 시작하기 전으로는 옮길 수 없습니다.
        shift = max(shift, -note.start_sec)
        return note.model_copy(
            update={
                "start_sec": round(note.start_sec + shift, 4),
                "end_sec": round(note.end_sec + shift, 4),
                "pitch": min(127, max(0, pitch)),
                "pitch_curve": [(round(t + shift, 4), value) for t, value in note.pitch_curve],
                "techniques": [
                    item.model_copy(
                        update={
                            "start_sec": round(item.start_sec + shift, 4),
                            "end_sec": round(item.end_sec + shift, 4),
                        }
                    )
                    for item in note.techniques
                ],
            }
        )

    return move


def _linked_from(notes: list[PerformedNote]) -> dict[int, int]:
    """이어 치는 음마다 바로 앞에서 튕긴 음의 번호."""
    latest: dict[int | None, int] = {}
    origins: dict[int, int] = {}
    for note in notes:
        if note.link is not None and note.string in latest:
            origins[note.id] = latest[note.string]
        latest[note.string] = note.id
    return origins
