# Copyright (c) 2026 anyplan75. All rights reserved.
"""건반 모듈: 양손 보표를 나누고, 소리의 잔향에서 서스테인 페달을 찾습니다."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import librosa
import numpy as np

from .audio import RATE, StemAudio
from .notes import Note, Part, PedalPress, group_onsets
from .pitch import RawNote, detect_notes, remove_harmonics

LOWEST, HIGHEST = 21, 108

_HOP = 256
# 건반을 누를 때마다 해머가 줄을 때리므로, 그 음의 소리가 커지지 않았다면 잔향을 잘못 잡은 것입니다.
_HAMMER_RISE_DB = 3.0
# 기본음이 다른 음보다 이만큼 작으면 여러 배음이 만든 가짜 저음입니다.
_MISSING_BASE_DB = 32.0
_RING_DROP_DB = 24.0
_DOUBLE_HIT_SEC = 0.11
_DAMPER_DROP_DB = 9.0
_DAMPER_FRAMES = 8
# 새 저음이 나오기 직전에 짧게 잡히는 약한 저음은 때린 소리가 없는 가짜입니다.
_WEAK_LOW_PITCH = 48
_WEAK_STRENGTH = 0.5
_LOW_ATTACK_DB = 6.0
# 다음 음이 나온 뒤에도 이만큼 더 울려야 페달의 근거로 봅니다.
_OVER_RING_SEC = 0.15
# 두 묶음만 울릴 때는 손가락으로 이어 친 것과 헷갈리므로 더 오래 울려야 합니다.
_LONG_OVER_RING_SEC = 0.35
_PARTIALS = (0, 12, 19, 24, 28)

_HAND_SPAN = 14
_MIDDLE = 60


def transcribe(path: Path, audio: StemAudio) -> Part:
    raw = detect_notes(path, LOWEST, HIGHEST)
    if not raw:
        return Part([])
    loudness = _PitchLoudness(raw, audio)
    raw = [note for note in raw if loudness.is_struck(note) and not _is_false_low(note, audio)]
    raw = _merge_double_hits(remove_harmonics(raw, loudness.is_struck))
    rings = [loudness.ring(note, raw) for note in raw]
    pedal = find_pedal(raw, rings)
    notes = [
        Note(
            item.start, _key_release(item, ring.end, pedal), item.pitch, audio.velocity(item.start)
        )
        for item, ring in zip(raw, rings, strict=True)
    ]
    split_hands(notes)
    return Part(notes, pedal)


@dataclass(frozen=True)
class Ring:
    """음이 울린 끝. damped가 거짓이면 다른 음에 가려 끝을 확인하지 못한 것입니다."""

    end: float
    damped: bool


def _is_false_low(note: RawNote, audio: StemAudio) -> bool:
    return (
        note.pitch <= _WEAK_LOW_PITCH
        and note.strength < _WEAK_STRENGTH
        and audio.attack_rise(note.start) < _LOW_ATTACK_DB
    )


def _merge_double_hits(notes: list[RawNote]) -> list[RawNote]:
    """한 번 친 음이 앞의 짧은 조각과 본음으로 나뉘어 잡힌 것을 하나로 봅니다."""
    return [
        note
        for note in notes
        if not any(
            other.pitch == note.pitch
            and 0 < other.start - note.start <= _DOUBLE_HIT_SEC
            and other.strength >= note.strength
            for other in notes
        )
    ]


class _PitchLoudness:
    """음높이별 크기(dB)의 시간 변화."""

    def __init__(self, notes: list[RawNote], audio: StemAudio) -> None:
        self._lowest = min(note.pitch for note in notes)
        highest = max(note.pitch for note in notes)
        self._level = librosa.amplitude_to_db(
            np.abs(
                librosa.cqt(
                    audio.samples,
                    sr=RATE,
                    hop_length=_HOP,
                    fmin=float(librosa.midi_to_hz(self._lowest)),
                    n_bins=highest - self._lowest + 1,
                    filter_scale=0.6,
                )
            ),
            amin=1e-6,
        )

    def is_struck(self, note: RawNote) -> bool:
        row = self._level[note.pitch - self._lowest]
        first = round(note.start * RATE / _HOP)
        peak = float(row[first : first + 12].max())
        before = row[max(0, first - 8) : max(1, first - 1)]
        around = float(self._level[:, first : first + 12].max())
        # 아주 낮은 현은 원래 기본음이 약합니다.
        allowance = _MISSING_BASE_DB if note.pitch >= 36 else _MISSING_BASE_DB + 10
        return peak - float(before.min()) >= _HAMMER_RISE_DB and peak >= around - allowance

    def ring(self, note: RawNote, notes: list[RawNote]) -> Ring:
        """이 음의 기본음이 실제로 언제까지 울리는지 잽니다."""
        row = self._level[note.pitch - self._lowest]
        first = round(note.start * RATE / _HOP)
        # 나중에 친 음의 배음이 이 음과 겹치면 그 뒤로는 누가 울리는지 알 수 없습니다.
        blocked = min(
            (
                other.start
                for other in notes
                if other.start > note.start + 0.03 and note.pitch - other.pitch in _PARTIALS
            ),
            default=len(row) * _HOP / RATE,
        )
        last = min(len(row), round(blocked * RATE / _HOP))
        peak = float(row[first : first + 10].max())
        body = row[first + 6 : last]
        damped = body < peak - _RING_DROP_DB
        # 다른 음의 배음이 깔려 있어도, 댐퍼가 줄을 막는 순간에는 소리가 갑자기 작아집니다.
        damped[_DAMPER_FRAMES:] |= body[_DAMPER_FRAMES:] < body[:-_DAMPER_FRAMES] - _DAMPER_DROP_DB
        silent = np.flatnonzero(damped)
        end = first + 6 + int(silent[0]) if len(silent) else last
        return Ring(max(end * _HOP / RATE, note.start + 0.05), len(silent) > 0)


def find_pedal(notes: list[RawNote], rings: list[Ring]) -> list[PedalPress]:
    """앞서 친 음 여러 묶음이 새 음 뒤에도 계속 울리는 구간을 페달로 봅니다.

    왼손 화음을 누른 채 오른손이 멜로디를 치면 한 묶음만 울리므로 페달로 보지 않습니다.
    """
    groups: list[tuple[float, float]] = []
    order = sorted(range(len(notes)), key=lambda index: notes[index].start)
    index = 0
    while index < len(order):
        start = notes[order[index]].start
        ends = []
        while index < len(order) and notes[order[index]].start - start <= 0.05:
            ends.append(rings[order[index]].end)
            index += 1
        groups.append((start, float(np.median(ends))))

    lifts = _damper_moments(notes, rings)
    presses: list[PedalPress] = []
    for position in range(2, len(groups)):
        now = groups[position][0]
        ringing = [group for group in groups[:position] if group[1] >= now + _OVER_RING_SEC]
        long = [group for group in ringing if group[1] >= now + _LONG_OVER_RING_SEC]
        if len(ringing) < 3 and len(long) < 2:
            continue
        begin = ringing[0][0] + 0.03
        release = float(np.median([end for _, end in ringing]))
        lifted = [lift for lift in lifts if lift > now]
        if lifted:
            release = min(release, lifted[0])
        confidence = round(min(1.0, 0.25 * len(ringing)), 2)
        last = presses[-1] if presses else None
        if last is not None and begin < last.end:
            if not any(last.start < lift <= now + 0.05 for lift in lifts):
                # 같은 페달을 밟고 있는 동안 음이 더해진 경우입니다.
                presses[-1] = PedalPress(
                    last.start, max(last.end, release), max(last.confidence, confidence)
                )
                continue
            lift = max(lift for lift in lifts if last.start < lift <= now + 0.05)
            presses[-1] = PedalPress(last.start, min(last.end, lift), last.confidence)
            begin = max(begin, lift + 0.03)
        if release > begin + 0.1:
            presses.append(PedalPress(begin, release, confidence))
    return presses


def _damper_moments(notes: list[RawNote], rings: list[Ring]) -> list[float]:
    """따로 친 음들이 한꺼번에 멎은 순간. 페달을 뗀 때입니다."""
    ends = sorted(
        (ring.end, note.start) for note, ring in zip(notes, rings, strict=True) if ring.damped
    )
    moments: list[float] = []
    for index, (end, _) in enumerate(ends):
        together = [start for other, start in ends[index:] if other - end <= 0.08]
        apart = len(together) >= 2 and max(together) - min(together) > 0.1
        if apart and (not moments or end - moments[-1] > 0.15):
            moments.append(end)
    return moments


def _key_release(note: RawNote, ring: float, pedal: list[PedalPress]) -> float:
    held = any(press.start <= note.start + 0.05 and note.end <= press.end for press in pedal)
    # 페달을 밟은 동안에는 손을 뗀 시각이 들리지 않으므로 Basic Pitch의 추정을 그대로 씁니다.
    return note.end if held else max(note.start + 0.05, min(note.end, ring))


def split_hands(notes: list[Note]) -> None:
    """손이 적게 움직이고 한 손에 닿는 범위가 되도록 왼손과 오른손을 나눕니다."""
    groups = [sorted(group, key=lambda note: note.pitch) for group in group_onsets(notes)]
    if not groups:
        return
    # 상태는 (왼손 중심, 오른손 중심)이고, 화음마다 아래에서 몇 개를 왼손이 칠지 고릅니다.
    states: dict[tuple[float, float], tuple[float, list[int]]] = {(48.0, 67.0): (0.0, [])}
    for group in groups:
        reached: dict[tuple[float, float], tuple[float, list[int]]] = {}
        for (left, right), (total, choices) in states.items():
            for count in range(len(group) + 1):
                cost = total
                centers = [left, right]
                for hand, part in enumerate((group[:count], group[count:])):
                    if not part:
                        continue
                    center = (part[0].pitch + part[-1].pitch) / 2
                    span = part[-1].pitch - part[0].pitch
                    cost += 0.5 * abs(center - centers[hand]) + 3 * max(0, span - _HAND_SPAN)
                    cost += 4 * max(0, len(part) - 5)
                    wrong_side = center - _MIDDLE if hand == 0 else _MIDDLE - center
                    cost += 0.35 * max(0.0, wrong_side)
                    centers[hand] = center
                key = (centers[0], centers[1])
                if key not in reached or cost < reached[key][0]:
                    reached[key] = (cost, [*choices, count])
        best = sorted(reached.items(), key=lambda item: item[1][0])[:40]
        states = dict(best)
    _, counts = min(states.values(), key=lambda item: item[0])
    for group, count in zip(groups, counts, strict=True):
        for index, note in enumerate(group):
            note.hand = "left" if index < count else "right"
