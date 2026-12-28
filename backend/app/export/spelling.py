# Copyright (c) 2026 anyplan75. All rights reserved.
"""조성에 맞는 음이름."""

from __future__ import annotations

from collections.abc import Iterable

from ..schema import MusicalKey, PerformedNote

# 완전5도 간격으로 늘어놓은 음이름. C가 0번이고 내림표는 왼쪽, 올림표는 오른쪽입니다.
_FIFTHS_LINE = (
    "Fb", "Cb", "Gb", "Db", "Ab", "Eb", "Bb", "F", "C", "G", "D", "A", "E", "B",
    "F#", "C#", "G#", "D#", "A#", "E#", "B#",
)  # fmt: skip
_FLATTEST = -8
_SHARPEST = 12
_NATURAL_PITCH = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}

# 장조 으뜸음마다 조표의 수. 양수는 올림표, 음수는 내림표입니다.
_MAJOR_FIFTHS = {
    "C": 0, "G": 1, "D": 2, "A": 3, "E": 4, "B": 5, "F#": 6, "C#": 7,
    "F": -1, "Bb": -2, "Eb": -3, "Ab": -4, "Db": -5, "Gb": -6, "Cb": -7,
    # 조표가 8개를 넘는 조는 같은 소리의 쉬운 조로 적습니다.
    "D#": -3, "G#": -4, "A#": -2,
}  # fmt: skip


def key_fifths(key: MusicalKey | None) -> int:
    if key is None:
        return 0
    if key.mode == "major":
        return _MAJOR_FIFTHS[key.tonic]
    fifths = _MAJOR_FIFTHS[key.tonic] - 3
    return fifths + 12 if fifths < -6 else fifths


def note_name(pitch: int, fifths: int) -> tuple[str, int]:
    """미디 번호를 (음이름, 옥타브)로 바꿉니다. 조표에 가까운 이름을 고릅니다."""
    # 조표의 음 7개에 왼쪽 2개, 오른쪽 3개를 더하면 12음이 하나씩 정해집니다.
    first = min(max(fifths - 3, _FLATTEST), _SHARPEST - 11)
    place = first + (pitch * 7 - first) % 12
    name = _FIFTHS_LINE[place - _FLATTEST]
    shift = name.count("#") - name.count("b")
    return name, (pitch - shift - _NATURAL_PITCH[name[0]]) // 12 - 1


def unplayable_text(notes: Iterable[PerformedNote], fifths: int) -> str | None:
    """타브에 적을 수 없는 음을 알리는 글자."""
    names = [
        "".join(map(str, note_name(note.pitch, fifths))) for note in notes if note.fret is None
    ]
    return "연주 불가 " + " ".join(names) if names else None
