# Copyright (c) 2026 anyplan75. All rights reserved.
"""정답을 아는 소리로 음표와 주법 찾기를 시험합니다.

주법마다 "있는 소리"와 "없는 소리"를 함께 넣어, 근거가 있을 때만 표시하는지 확인합니다.
"""

from __future__ import annotations

from collections import Counter
from pathlib import Path

import mido
import numpy as np
import pytest
from instruments import Tape

from app.export.midi import write_midi
from app.schema import Beat, Performance, StemId, TimeSignature
from app.timeline import Timeline
from app.transcription.audio import StemAudio
from app.transcription.stems import _MODULES, to_performance

BEATS = [Beat(time_sec=index * 0.5, position=index % 4 + 1) for index in range(41)]
TIMELINE = Timeline(BEATS, TimeSignature(numerator=4, denominator=4), 120.0)


def transcribe(stem_id: StemId, tape: Tape, folder: Path) -> Performance:
    path = tape.save(folder / f"{stem_id}.wav")
    return to_performance(stem_id, _MODULES[stem_id](path, StemAudio.load(path)))


def midi_messages(performance: Performance, folder: Path, kind: str) -> list[mido.Message]:
    path = folder / "result.mid"
    write_midi(path, [performance], TIMELINE, None)
    return [item for item in mido.MidiFile(path) if item.type == kind]


def ramp(start: float, end: float, height: float):
    return lambda time: height * np.clip((time - start) / (end - start), 0, 1)


def vibrato(time: np.ndarray) -> np.ndarray:
    return np.where(time > 0.25, 0.4 * np.sin(2 * np.pi * 5.5 * (time - 0.25)), 0.0)


GUITAR_LINE = (64, 67, 69, 71, 66, 62)


def guitar(curves: dict[int, object], folder: Path) -> Performance:
    tape = Tape(8)
    for index, pitch in enumerate(GUITAR_LINE):
        tape.string(pitch, 0.5 + index, 0.9, curve=curves.get(index))
    return transcribe("guitar", tape, folder)


def test_plain_guitar_has_no_techniques(tmp_path: Path) -> None:
    played = guitar({}, tmp_path)
    assert [note.pitch for note in played.notes] == list(GUITAR_LINE)
    assert [note.techniques for note in played.notes] == [[]] * len(GUITAR_LINE)
    assert [item for item in midi_messages(played, tmp_path, "pitchwheel") if item.pitch] == []


def test_guitar_bend_and_vibrato_become_pitch_wheel(tmp_path: Path) -> None:
    played = guitar({1: ramp(0.15, 0.35, 2), 3: vibrato, 4: ramp(0.15, 0.3, 1)}, tmp_path)
    assert [note.pitch for note in played.notes] == list(GUITAR_LINE)

    kinds = [{item.kind for item in note.techniques} for note in played.notes]
    assert kinds == [set(), {"bend"}, set(), {"vibrato"}, {"bend"}, set()]
    bends = [note.technique("bend") for note in played.notes]
    assert bends[1].semitones == pytest.approx(2, abs=0.2)
    assert bends[4].semitones == pytest.approx(1, abs=0.2)
    assert all(0 < item.confidence <= 1 for note in played.notes for item in note.techniques)

    wheel = [item.pitch for item in midi_messages(played, tmp_path, "pitchwheel")]
    # 피치 벤드 폭은 12반음입니다.
    assert max(wheel) / 8192 * 12 == pytest.approx(2, abs=0.25)
    assert min(wheel) < 0


def test_guitar_slide_is_one_pluck(tmp_path: Path) -> None:
    def steps(time: np.ndarray) -> np.ndarray:
        return np.clip(np.ceil((time - 0.4) / 0.03), 0, 5)

    played = guitar({5: steps}, tmp_path)
    assert [note.pitch for note in played.notes] == [*GUITAR_LINE, GUITAR_LINE[-1] + 5]
    first, second = played.notes[-2:]
    assert second.link == "slide"
    assert first.string == second.string
    assert len([item for item in midi_messages(played, tmp_path, "note_on") if item.velocity]) == 6


CHORDS = [(48, 60, 64, 67), (43, 59, 62, 67), (45, 60, 64, 69), (41, 60, 65, 69)]


def piano(ring: float, folder: Path) -> Performance:
    """화음을 한 음씩 굴립니다. ring이 길면 페달처럼 다음 화음 직전까지 울립니다."""
    tape = Tape(9)
    for index, pitches in enumerate(CHORDS):
        start = 0.5 + index * 2
        for step in range(8):
            at = step * 0.25
            seconds = 1.95 - at if ring > 1 else ring
            order = (0, 1, 2, 3, 2, 3, 1, 2)
            if ring > 1 and step >= 4:
                continue
            tape.string(pitches[order[step]], start + at, seconds, 0.2, decay=0.5, brightness=0.4)
    return transcribe("piano", tape, folder)


def test_ringing_piano_gets_sustain_pedal(tmp_path: Path) -> None:
    played = piano(2.0, tmp_path)
    assert len(played.pedal) >= 3
    sustain = [
        item.value
        for item in midi_messages(played, tmp_path, "control_change")
        if item.control == 64
    ]
    assert sustain.count(127) == len(played.pedal)
    assert sustain.count(0) >= len(played.pedal)


def test_dry_piano_has_no_pedal_and_two_hands(tmp_path: Path) -> None:
    played = piano(0.2, tmp_path)
    assert played.pedal == []
    assert not [
        item for item in midi_messages(played, tmp_path, "control_change") if item.control == 64
    ]
    hands = {note.pitch: note.hand for note in played.notes}
    assert {hands[pitch] for pitch in (48, 43, 45, 41)} == {"left"}
    assert {hands[pitch] for pitch in (64, 67, 69)} == {"right"}


def test_drums_use_general_midi_numbers_and_dynamics(tmp_path: Path) -> None:
    tape = Tape(9)
    tape.crash(0.5)
    tape.kick(0.5)
    for bar in range(1, 4):
        start = 0.5 + bar * 2
        for beat in range(4):
            loud = 0.8 if beat == 0 else 0.4
            (tape.kick if beat % 2 == 0 else tape.snare)(start + beat * 0.5, loud)
            tape.hat(start + beat * 0.5 + 0.25)
    played = transcribe("drums", tape, tmp_path)

    counts = Counter(note.pitch for note in played.notes)
    assert (counts[36], counts[38], counts[42], counts[49]) == (7, 6, 12, 1)
    kicks = [note.velocity for note in played.notes if note.pitch == 36 and note.start_sec > 2]
    assert min(kicks[::2]) > max(kicks[1::2])
    assert {item.channel for item in midi_messages(played, tmp_path, "note_on")} == {9}


def test_bass_is_one_voice_and_keeps_ghost_notes(tmp_path: Path) -> None:
    tape = Tape(9)
    line = (40, 43, 45, 38, 40, 47, 45, 43)
    for index, pitch in enumerate(line):
        tape.string(pitch, 0.5 + index, 0.6, 0.5, decay=0.8)
        if index % 2:
            tape.string(pitch, 0.5 + index + 0.75, 0.07, 0.12, decay=20)
    played = transcribe("bass", tape, tmp_path)

    loud = [note for note in played.notes if not note.technique("ghost")]
    ghosts = [note for note in played.notes if note.technique("ghost")]
    assert [note.pitch for note in loud] == list(line)
    assert [round(note.start_sec % 1, 1) for note in ghosts] == [0.2] * len(ghosts)
    assert len(ghosts) >= 3
    assert max(note.velocity for note in ghosts) < min(note.velocity for note in loud)
    ends = [note.end_sec for note in played.notes]
    assert all(end <= after.start_sec + 1e-3 for end, after in zip(ends, played.notes[1:]))
