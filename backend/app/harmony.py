# Copyright (c) 2026 anyplan75. All rights reserved.
"""조와 코드 이름을 읽고 이조합니다."""

from __future__ import annotations

import re

from .schema import MusicalKey

NO_CHORD = "N.C."

_NATURAL = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_SHARPS = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_FLATS = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
# 조표가 가장 적은 조 이름
_MAJOR_KEYS = ("C", "Db", "D", "Eb", "E", "F", "Gb", "G", "Ab", "A", "Bb", "B")
_MINOR_KEYS = ("C", "C#", "D", "Eb", "E", "F", "F#", "G", "G#", "A", "Bb", "B")
_FLAT_KEYS = {
    ("F", "major"), ("Bb", "major"), ("Eb", "major"), ("Ab", "major"), ("Db", "major"),
    ("Gb", "major"), ("D", "minor"), ("G", "minor"), ("C", "minor"), ("F", "minor"),
    ("Bb", "minor"), ("Eb", "minor"),
}  # fmt: skip

# 쓸 수 있는 코드 종류와 MusicXML 표기
CHORD_KINDS = {
    "": "major", "m": "minor", "7": "dominant-seventh", "maj7": "major-seventh",
    "m7": "minor-seventh", "mMaj7": "minor-major-seventh", "6": "major-sixth",
    "m6": "minor-sixth", "9": "dominant-ninth", "maj9": "major-ninth", "m9": "minor-ninth",
    "11": "dominant-11th", "m11": "minor-11th", "13": "dominant-13th",
    "sus2": "suspended-second", "sus4": "suspended-fourth", "7sus4": "suspended-fourth-seventh",
    "dim": "diminished", "dim7": "diminished-seventh", "m7b5": "half-diminished-seventh",
    "aug": "augmented", "7#5": "augmented-seventh", "5": "power", "add9": "major-added-ninth",
    "madd9": "minor-added-ninth",
}  # fmt: skip
_ALIASES = {
    "M": "", "maj": "", "min": "m", "-": "m", "M7": "maj7", "min7": "m7", "-7": "m7",
    "M9": "maj9", "sus": "sus4", "7sus": "7sus4", "+": "aug", "°": "dim", "o": "dim",
    "°7": "dim7", "o7": "dim7", "ø": "m7b5", "ø7": "m7b5", "2": "add9", "aug7": "7#5",
    "mM7": "mMaj7",
}  # fmt: skip
_CHORD = re.compile(r"([A-G])([#b]?)([^/]*)(?:/([A-G])([#b]?))?")


class UnknownChord(ValueError):
    """사용자에게 보여 줄 한국어 이유를 담습니다."""


def split_chord(symbol: str) -> tuple[str, str, str | None] | None:
    """코드를 (뿌리음, 종류, 베이스음)으로 나눕니다. 코드가 없다는 표시면 null입니다."""
    if symbol == NO_CHORD:
        return None
    match = _CHORD.fullmatch(symbol)
    if match is None:
        raise UnknownChord(f"읽을 수 없는 코드입니다: {symbol}")
    kind = _ALIASES.get(match[3], match[3])
    if kind not in CHORD_KINDS:
        raise UnknownChord(f"읽을 수 없는 코드입니다: {symbol}")
    return match[1] + match[2], kind, match[4] + match[5] if match[4] else None


def tidy_chord(text: str) -> str:
    """사람이 친 코드를 정해진 표기로 바꿉니다."""
    text = text.strip().replace("♯", "#").replace("♭", "b").replace("△", "maj")
    if text.upper().replace(".", "") in ("NC", ""):
        return NO_CHORD
    root, kind, bass = split_chord(text[0].upper() + text[1:]) or ("", "", None)
    return root + kind + (f"/{bass}" if bass else "")


def transpose_chord(symbol: str, semitones: int, use_flats: bool) -> str:
    parts = split_chord(symbol)
    if parts is None or semitones == 0:
        return symbol
    root, kind, bass = parts
    moved = _shift(root, semitones, use_flats) + kind
    return moved + (f"/{_shift(bass, semitones, use_flats)}" if bass else "")


def transpose_key(key: MusicalKey, semitones: int) -> MusicalKey:
    if semitones == 0:
        return key
    names = _MAJOR_KEYS if key.mode == "major" else _MINOR_KEYS
    tonic = names[(_pitch_class(key.tonic) + semitones) % 12]
    # 올림표 조에서 옮겨 왔으면 같은 소리인 F#으로 적어야 읽기 쉽습니다.
    if tonic == "Gb" and not prefers_flats(key):
        tonic = "F#"
    return key.model_copy(update={"tonic": tonic})


def prefers_flats(key: MusicalKey) -> bool:
    return (key.tonic, key.mode) in _FLAT_KEYS


def _shift(name: str, semitones: int, use_flats: bool) -> str:
    return (_FLATS if use_flats else _SHARPS)[(_pitch_class(name) + semitones) % 12]


def _pitch_class(name: str) -> int:
    return (_NATURAL[name[0]] + name.count("#") - name.count("b")) % 12
