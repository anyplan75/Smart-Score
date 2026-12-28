# Copyright (c) 2026 anyplan75. All rights reserved.
"""드럼 모듈: 타격 순간의 주파수 대역과 잦아드는 속도로 악기를 가려 GM 번호를 붙입니다."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy.signal import find_peaks

from .audio import StemAudio, level_to_velocity
from .notes import Note, Part

KICK, SNARE, CLOSED_HAT, OPEN_HAT, CRASH, RIDE = 36, 38, 42, 46, 49, 51
LOW_TOM, MID_LOW_TOM, MID_HIGH_TOM, HIGH_TOM = 41, 45, 47, 50

DRUM_NAMES = {
    KICK: "킥",
    SNARE: "스네어",
    CLOSED_HAT: "클로즈 하이햇",
    OPEN_HAT: "오픈 하이햇",
    CRASH: "크래시",
    RIDE: "라이드",
    LOW_TOM: "로우 탐",
    MID_LOW_TOM: "미들 로우 탐",
    MID_HIGH_TOM: "미들 하이 탐",
    HIGH_TOM: "하이 탐",
}

# (이름, 시작 주파수, 끝 주파수)
_BANDS = {
    "sub": (35, 110),
    "body": (110, 250),
    "low_mid": (250, 700),
    "mid": (700, 2000),
    "noise": (2000, 5000),
    "bright": (5000, 8000),
    "air": (8000, 11_025),
}
# 대역마다 가장 큰 소리에서 이만큼 작으면 옆 악기가 새어 든 소리로 봅니다.
_BLEED_DB = 30.0
_NOTE_SEC = 0.1
_ONSET_GAP = 6
# 같은 악기가 이보다 짧은 간격으로 다시 나오면 한 번의 타격이 둘로 보인 것입니다.
_SAME_HIT_SEC = 0.05
_LATE_LOW = 18
_LAG_80, _LAG_115, _LAG_160, _LAG_320 = 14, 20, 28, 55


@dataclass(frozen=True)
class _Hit:
    frame: int
    # 다음 타격까지 남은 프레임. 잦아드는 속도는 이 안에서만 잴 수 있습니다.
    room: int
    # 대역별로 타격이 새로 더한 소리(dB)
    gain: dict[str, float]


def transcribe(audio: StemAudio) -> Part:
    bands = {name: audio.band_db(*edges) for name, edges in _BANDS.items()}
    onsets = _find_onsets(bands)
    hits = [
        _Hit(
            frame,
            (onsets[index + 1] if index + 1 < len(onsets) else frame + 400) - frame,
            {name: _added_level(level, frame) for name, level in bands.items()},
        )
        for index, frame in enumerate(onsets)
    ]
    if not hits:
        return Part([])

    ceiling = {name: float(np.percentile([hit.gain[name] for hit in hits], 95)) for name in _BANDS}
    notes: list[Note] = []
    latest: dict[int, float] = {}
    for hit in hits:
        start = audio.time(hit.frame)
        for number, band in _classify(hit, bands, ceiling):
            if start - latest.get(number, -1.0) < _SAME_HIT_SEC:
                continue
            latest[number] = start
            velocity = level_to_velocity(ceiling[band] - hit.gain[band])
            notes.append(Note(start, start + _NOTE_SEC, number, velocity))
    return Part(notes)


def _find_onsets(bands: dict[str, np.ndarray]) -> list[int]:
    lag = 4
    novelty = np.zeros(len(bands["sub"]))
    for level in bands.values():
        # 아주 작은 소리의 변화가 크게 보이지 않게 바닥을 둡니다.
        floored = np.maximum(level, level.max() - 45)
        rise = np.zeros_like(floored)
        rise[lag:] = np.maximum(0, floored[lag:] - floored[:-lag])
        novelty += rise
    peaks, _ = find_peaks(novelty, height=22, distance=_ONSET_GAP, prominence=14)
    # 변화가 가장 큰 순간은 실제 타격보다 조금 늦으므로 절반쯤 올라온 순간으로 당깁니다.
    return [int(peak) - 1 for peak in peaks]


def _added_level(level: np.ndarray, frame: int) -> float:
    after = float(level[frame : frame + 8].max())
    before = level[max(0, frame - 9) : max(1, frame - 3)]
    added = 10 ** (after / 10) - 10 ** (float(np.median(before)) / 10)
    return float(10 * np.log10(max(added, 1e-10)))


def _drop(level: np.ndarray, frame: int, lag: int) -> float:
    peak = level[frame : frame + 9].max()
    later = level[frame + lag - 2 : frame + lag + 2]
    return float(peak - later.max()) if len(later) else 60.0


def _classify(
    hit: _Hit, bands: dict[str, np.ndarray], ceiling: dict[str, float]
) -> list[tuple[int, str]]:
    gain = hit.gain
    present = {name: gain[name] >= ceiling[name] - _BLEED_DB for name in _BANDS}
    found: list[tuple[int, str]] = []

    body_drop = _drop(bands["body"], hit.frame, min(_LAG_160, max(_LAG_80, hit.room - 4)))
    long_body = body_drop <= (18 if hit.room > _LAG_160 else 13)
    tom = (
        present["body"]
        and gain["body"] >= ceiling["body"] - 16
        and long_body
        and gain["body"] >= gain["sub"] - 2
        and gain["body"] >= gain["noise"] + 3
    )
    if tom:
        return [(_tom_number(gain["sub"] - gain["low_mid"]), "body")]

    low_heavy = (
        present["sub"]
        and gain["sub"] >= gain["body"] - 6
        and gain["sub"] >= gain["low_mid"] - 2
        and gain["sub"] >= gain["bright"]
    )
    if low_heavy or _is_falling_kick(hit, bands["sub"], body_drop):
        found.append((KICK, "sub"))

    drum_snare = gain["body"] >= gain["low_mid"] - 9
    clap = _drop(bands["bright"], hit.frame, min(_LAG_160, hit.room)) >= 12
    if (
        present["low_mid"]
        and gain["low_mid"] >= gain["air"] + 3
        and gain["low_mid"] >= gain["sub"] - 11
        and gain["noise"] >= gain["low_mid"] - 18
        and (drum_snare or clap)
    ):
        found.append((SNARE, "low_mid"))

    cymbal = _cymbal(hit, bands, ceiling, [number for number, _ in found])
    if cymbal is not None:
        found.append((cymbal, "bright"))
    return found


def _is_falling_kick(hit: _Hit, sub: np.ndarray, body_drop: float) -> bool:
    """전자 드럼처럼 높은 음에서 낮은 음으로 떨어지는 킥은 가장 낮은 소리가 조금 늦게 커집니다."""
    gain = hit.gain
    late = float(sub[hit.frame : hit.frame + min(_LATE_LOW, hit.room)].max())
    return (
        body_drop >= 18
        and late >= gain["body"] - 8
        and late >= gain["low_mid"] - 6
        and gain["noise"] <= gain["low_mid"] - 18
    )


def _tom_number(depth: float) -> int:
    if depth > 3:
        return LOW_TOM
    if depth > -2:
        return MID_LOW_TOM
    return MID_HIGH_TOM if depth > -8 else HIGH_TOM


def _cymbal(
    hit: _Hit, bands: dict[str, np.ndarray], ceiling: dict[str, float], drums: list[int]
) -> int | None:
    with_drum, with_snare = bool(drums), SNARE in drums
    gain, bright = hit.gain, bands["bright"]
    long_ring = hit.room > _LAG_160 and _drop(bright, hit.frame, _LAG_160) <= 8
    if long_ring and gain["bright"] >= ceiling["bright"] - 24:
        # 크래시는 낮은 소리까지 넓게 울리고 오래갑니다.
        wide = with_drum or gain["low_mid"] >= gain["bright"] - 2
        if wide and _drop(bright, hit.frame, min(_LAG_320, hit.room - 4)) <= 10:
            return CRASH

    # 스네어 줄 소리에도 높은 소리가 많아, 스네어와 겹치면 기준을 높입니다.
    needed = -9.5 if with_snare else -14.0
    if gain["air"] < ceiling["air"] - 22 or gain["air"] - gain["noise"] < needed:
        return None
    if hit.room >= _LAG_160:
        lag, limit = _LAG_160, 16.0
    elif hit.room >= _LAG_115:
        lag, limit = _LAG_115, 12.0
    else:
        lag, limit = _LAG_80, 8.0 if with_drum else 10.0
    if _drop(bright, hit.frame, min(lag, max(8, hit.room - 3))) > limit:
        return CLOSED_HAT
    if not with_drum and gain["low_mid"] <= gain["bright"] - 10:
        return RIDE
    return OPEN_HAT
