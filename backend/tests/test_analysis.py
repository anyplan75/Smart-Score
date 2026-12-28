# Copyright (c) 2026 anyplan75. All rights reserved.
"""박자와 코드 정리 규칙 시험."""

from __future__ import annotations

import pytest

from app.analysis import chord_symbol, snap_chords
from app.schema import Beat
from app.tempo import average_bpm, build_tempo_map


def make_beats(*sections: tuple[float, int], per_bar: int = 4) -> list[Beat]:
    """(BPM, 마디 수) 구간들로 박을 만듭니다. 실제처럼 10ms 단위로 반올림합니다."""
    beats, now = [], 0.0
    for bpm, bars in sections:
        for index in range(bars * per_bar):
            beats.append(Beat(time_sec=round(now, 2), position=index % per_bar + 1))
            now += 60 / bpm
    beats.append(Beat(time_sec=round(now, 2), position=1))
    return beats


@pytest.mark.parametrize("bpm", [68.0, 97.3, 128.0, 174.0])
def test_average_bpm_ignores_rounding(bpm: float) -> None:
    times = [beat.time_sec for beat in make_beats((bpm, 16))]
    assert average_bpm(times) == pytest.approx(bpm, abs=0.1)


def test_steady_song_has_one_tempo() -> None:
    tempo_map = build_tempo_map(make_beats((174, 60)))
    assert len(tempo_map) == 1
    assert tempo_map[0].bpm == pytest.approx(174, abs=0.2)


def test_tempo_change_is_kept() -> None:
    tempo_map = build_tempo_map(make_beats((100, 8), (140, 8)))
    assert [round(point.bpm) for point in tempo_map] == [100, 140]
    assert tempo_map[1].time_sec == pytest.approx(19.2, abs=0.02)


@pytest.mark.parametrize(
    ("label", "use_flats", "expected"),
    [("C:maj", False, "C"), ("A#:min", True, "Bbm"), ("A#:min", False, "A#m"), ("N", True, "N.C.")],
)
def test_chord_symbol(label: str, use_flats: bool, expected: str) -> None:
    assert chord_symbol(label, use_flats) == expected


def test_chords_snap_to_beats_without_gaps() -> None:
    segments = [
        (0.0, 1.9, "C:maj"),
        (1.9, 2.1, "E:min"),
        (2.1, 4.2, "G:maj"),
        (4.2, 6.0, "G:maj"),
    ]
    chords = snap_chords(segments, [0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5, 4.0], False)
    assert [(chord.start_sec, chord.end_sec, chord.symbol) for chord in chords] == [
        (0.0, 2.0, "C"),
        (2.0, 6.0, "G"),
    ]
