# Copyright (c) 2026 anyplan75. All rights reserved.
"""기타 모듈: 벤딩, 슬라이드, 비브라토, 해머온·풀오프, 팜뮤트를 소리에서 찾습니다.

Basic Pitch는 벤딩이나 슬라이드를 여러 음으로 쪼갭니다. pYIN이 같은 음을 따라간 구간에서는
쪼개진 음을 새로 튕긴 곳 기준으로 다시 묶고, 그 안의 음높이 곡선을 보고 주법을 정합니다.
"""

from __future__ import annotations

import itertools
from dataclasses import dataclass
from pathlib import Path

import librosa
import numpy as np
from scipy.ndimage import median_filter, uniform_filter1d

from ..schema import LinkKind
from .audio import HOP, RATE, StemAudio
from .fretboard import GUITAR, assign_positions
from .notes import Note, Part, Technique, group_onsets
from .pitch import PitchTrack, RawNote, detect_notes, remove_harmonics, track_pitch

# 이보다 근거가 약한 주법은 넣지 않습니다.
MIN_CONFIDENCE = 0.5

_FRAME_SEC = HOP / RATE
# 새로 튕긴 음으로 보는 최소 음량 상승(dB)
_PICK_RISE_DB = 4.0
_TRACKED_RATIO = 0.55
# 슬라이드 중에는 음 검출이 잠시 끊기므로, 소리가 이어지면 이만큼 비어도 한 덩어리입니다.
_JOIN_GAP_SEC = 0.25
_SILENCE_DROP_DB = 12.0
_PLATEAU_SEC = 0.05
_FLAT_SLOPE = 5.0  # 초당 반음
# 음높이가 순간적으로 바뀐 것으로 보는 시간. 해머온은 짧고 벤딩과 슬라이드는 깁니다.
_JUMP_SEC = 0.022
# 새로 튕긴 직후에는 pYIN 창에 앞 음이 섞여 있어 건너뜁니다.
_SETTLE_SEC = 0.03
# 팜뮤트는 낮은 줄에서 쓰는 주법이라 이보다 높은 음에서는 판단하지 않습니다.
_HIGHEST_MUTE = 52
_LARGEST_BEND = 3.3
_SMALLEST_BEND = 0.4

# 손으로는 한 프레임(약 6ms) 사이에 이만큼 음높이를 바꿀 수 없습니다.
_IMPOSSIBLE_JUMP = 0.35
_FADING_SEC = 0.15


def transcribe(path: Path, audio: StemAudio) -> Part:
    raw = remove_harmonics(
        detect_notes(path, GUITAR.lowest, GUITAR.highest),
        lambda note: audio.attack_rise(note.start) >= _PICK_RISE_DB,
        low_ratio=1.4,
    )
    track = track_pitch(audio, GUITAR.lowest, GUITAR.highest)
    phrases, others = _split_phrases(raw, track, audio)
    attack = _AttackReference(audio, raw)

    notes = [note for phrase in phrases for note in _read_phrase(phrase, track, audio, attack)]
    notes += [
        Note(item.start, item.end, item.pitch, audio.velocity(item.start))
        for item in _join_repeats(others, audio)
    ]
    notes.sort(key=lambda note: (note.start, note.pitch))
    _mark_palm_mutes(notes, audio)
    return Part(assign_positions(notes, GUITAR))


class _AttackReference:
    """이 연주에서 새로 튕긴 음의 음량이 보통 얼마나 커지는지 기억합니다.

    디스토션처럼 눌린 소리는 튕겨도 음량이 거의 변하지 않아 해머온과 구분할 수 없습니다.
    그런 연주에서는 해머온·풀오프의 신뢰도가 낮아집니다.
    """

    def __init__(self, audio: StemAudio, notes: list[RawNote]) -> None:
        rises = [audio.attack_rise(note.start) for note in notes]
        self.typical = float(np.percentile(rises, 70)) if rises else 0.0

    def legato_confidence(self, rise: float) -> float:
        if self.typical <= 0:
            return 0.0
        clear_picking = min(1.0, self.typical / 7.0)
        quiet_change = float(np.clip(1 - max(0.0, rise) / (0.8 * self.typical), 0, 1))
        return clear_picking * quiet_change


def _split_phrases(
    raw: list[RawNote], track: PitchTrack, audio: StemAudio
) -> tuple[list[list[RawNote]], list[RawNote]]:
    """pYIN이 따라간 음은 이어지는 덩어리로 묶고, 화음 등 나머지는 따로 둡니다."""
    phrases: list[list[RawNote]] = []
    others: list[RawNote] = []
    for note in raw:
        if track.match(note) < _TRACKED_RATIO or _in_chord(note, raw):
            others.append(note)
        elif phrases and _keeps_ringing(phrases[-1], note, audio):
            phrases[-1].append(note)
        else:
            phrases.append([note])
    # 곡선을 따라가다 생긴 짧은 조각은 덩어리 안에서 이미 설명되므로 뺍니다.
    others = [
        note
        for note in others
        if note.end - note.start >= 0.12
        or not any(phrase[0].start <= note.start <= phrase[-1].end for phrase in phrases)
    ]
    return phrases, others


def _keeps_ringing(phrase: list[RawNote], note: RawNote, audio: StemAudio) -> bool:
    end = max(item.end for item in phrase)
    if note.start <= end:
        return True
    if note.start - end > _JOIN_GAP_SEC:
        return False
    gap = audio.level_db[audio.frame(end) : audio.frame(note.start) + 1]
    return bool(gap.min() > audio.peak_db(end - 0.05, end) - _SILENCE_DROP_DB)


def _in_chord(note: RawNote, notes: list[RawNote]) -> bool:
    length = note.end - note.start
    overlap = sum(
        max(0.0, min(note.end, other.end) - max(note.start, other.start))
        for other in notes
        if other is not note and other.strength >= 0.6 * note.strength
    )
    return overlap > 0.4 * length


def _join_repeats(notes: list[RawNote], audio: StemAudio) -> list[RawNote]:
    """새로 튕기지 않았는데 끊겨 잡힌 같은 음을 하나로 잇습니다."""
    joined: list[RawNote] = []
    latest: dict[int, RawNote] = {}
    for note in notes:
        previous = latest.get(note.pitch)
        if (
            previous is not None
            and note.start - previous.end <= 0.05
            and audio.attack_rise(note.start) < _PICK_RISE_DB
        ):
            previous.end = max(previous.end, note.end)
            continue
        joined.append(note)
        latest[note.pitch] = note
    return joined


def _read_phrase(
    phrase: list[RawNote], track: PitchTrack, audio: StemAudio, attack: _AttackReference
) -> list[Note]:
    notes: list[Note] = []
    end = max(note.end for note in phrase)
    picks = [phrase[0].start]
    for previous, note in itertools.pairwise(phrase):
        if note.start - picks[-1] < 0.06:
            continue
        rise = audio.attack_rise(note.start)
        same_pitch = note.pitch == previous.pitch
        if rise >= _PICK_RISE_DB or (same_pitch and rise >= _PICK_RISE_DB / 2):
            picks.append(note.start)
    for start, stop in zip(picks, [*picks[1:], end], strict=True):
        inside = [note for note in phrase if start - 0.02 <= note.start < stop - 0.02]
        finish = min(stop, max(note.end for note in inside)) if inside else stop
        previous_pitch = notes[-1].pitch if notes else None
        notes += _read_pluck(start, finish, inside, previous_pitch, track, audio, attack)
    return notes


@dataclass
class _Plateau:
    start: float
    end: float
    pitch: float


def _read_pluck(
    start: float,
    end: float,
    raw: list[RawNote],
    previous_pitch: int | None,
    track: PitchTrack,
    audio: StemAudio,
    attack: _AttackReference,
) -> list[Note]:
    """한 번 튕긴 소리의 음높이 곡선을 음과 주법으로 바꿉니다."""
    velocity = audio.velocity(start)
    simple = [Note(note.start, note.end, note.pitch, velocity) for note in raw]
    times, values = track.between(start, end)
    settled = times >= start + _SETTLE_SEC
    times, values = times[settled], values[settled]
    voiced = ~np.isnan(values)
    if voiced.sum() < 8:
        return simple

    curve = np.interp(times, times[voiced], values[voiced])
    curve = median_filter(curve, size=5, mode="nearest")
    vibratos = _find_vibrato(times, curve)
    # 비브라토 한 주기 길이로 평균을 내면 흔들림은 사라지고 중심 음높이만 남습니다.
    center = curve.copy()
    for item in vibratos:
        inside = (times >= item.start) & (times <= item.end)
        center[inside] = uniform_filter1d(curve, max(3, round(0.2 / _FRAME_SEC)))[inside]

    plateaus = _find_plateaus(times, center)
    if (
        len(plateaus) > 1
        and plateaus[0].end < start + 0.12
        and round(plateaus[0].pitch) == previous_pitch
        and _travel_time(times, curve, plateaus[0], plateaus[1]) <= _JUMP_SEC
    ):
        # 어택 순간에 남아 있던 앞 음입니다.
        plateaus.pop(0)
    if not plateaus:
        return simple

    notes = [Note(start, end, round(plateaus[0].pitch), velocity)]
    bent = 0.0
    for before, after in itertools.pairwise(plateaus):
        change = after.pitch - before.pitch
        gap = (times > before.end) & (times < after.start)
        # 음과 음 사이를 빈틈없이 따라갈 수 있었다면 줄을 밀어 올린 연속 변화입니다.
        smooth = float(voiced[gap].mean()) if gap.any() else 0.0
        length = _travel_time(times, curve, before, after)
        note = notes[-1]

        if length > _JUMP_SEC and _SMALLEST_BEND <= change <= _LARGEST_BEND and smooth >= 0.6:
            bent += change
            note.techniques.append(
                Technique("bend", before.end, after.start, round(smooth, 2), round(bent * 2) / 2)
            )
        elif length > _JUMP_SEC and bent > 0 and -bent - 0.5 <= change < 0 and smooth >= 0.6:
            bent = max(0.0, bent + change)
            note.techniques.append(
                Technique("release", before.end, after.start, round(smooth, 2), round(bent * 2) / 2)
            )
        elif abs(change) >= _SMALLEST_BEND:
            link, confidence = _classify_link(change, length, audio, attack, before, after)
            split = (before.end + after.start) / 2
            is_new = confidence < MIN_CONFIDENCE
            note.end = split
            following = Note(split, end, round(after.pitch), velocity)
            if not is_new:
                following.link = link
                following.techniques.append(
                    Technique(link, before.end, after.start, round(confidence, 2), round(change))
                )
            notes.append(following)
            bent = 0.0

    _attach_curves(notes, times, curve, vibratos)
    return notes


def _travel_time(times: np.ndarray, curve: np.ndarray, before: _Plateau, after: _Plateau) -> float:
    """음높이가 변화 폭의 20%에서 80%까지 가는 데 걸린 시간."""
    window = (times >= before.end - 0.03) & (times <= after.start + 0.03)
    ratio = (curve[window] - before.pitch) / (after.pitch - before.pitch)
    moving = np.flatnonzero((ratio > 0.2) & (ratio < 0.8))
    return (moving[-1] - moving[0] + 1) * _FRAME_SEC if len(moving) else 0.0


def _classify_link(
    change: float,
    length: float,
    audio: StemAudio,
    attack: _AttackReference,
    before: _Plateau,
    after: _Plateau,
) -> tuple[LinkKind, float]:
    rise = max(audio.attack_rise(time) for time in (before.end, (before.end + after.start) / 2))
    legato = attack.legato_confidence(rise)
    if length > _JUMP_SEC:
        # 여러 프렛을 지나가는 데 걸린 시간이 길수록 슬라이드가 확실합니다.
        glide = float(np.clip(length / 0.06, 0.5, 1))
        no_pick = float(np.clip(1 - max(0.0, rise - 2) / 8, 0, 1))
        return "slide", glide * no_pick
    if abs(change) > 5.5:
        # 한 손으로 닿기 어려운 간격이 순간적으로 바뀌면 새로 튕긴 음으로 봅니다.
        return ("hammer_on" if change > 0 else "pull_off"), 0.0
    return ("hammer_on" if change > 0 else "pull_off"), legato


def _find_plateaus(times: np.ndarray, center: np.ndarray) -> list[_Plateau]:
    """음높이가 머무는 구간을 찾습니다. 그 사이가 벤딩, 슬라이드 등의 이동 구간입니다."""
    slope = np.abs(np.gradient(uniform_filter1d(center, 3), _FRAME_SEC))
    flat = slope < _FLAT_SLOPE
    shortest = max(3, round(_PLATEAU_SEC / _FRAME_SEC))
    plateaus: list[_Plateau] = []
    first = None
    for index in range(len(flat) + 1):
        if index < len(flat) and flat[index]:
            first = index if first is None else first
            continue
        if first is not None and index - first >= shortest:
            pitch = float(np.median(center[first:index]))
            last = plateaus[-1] if plateaus else None
            if last is not None and abs(last.pitch - pitch) < _SMALLEST_BEND:
                last.end = float(times[index - 1])
            else:
                plateaus.append(_Plateau(float(times[first]), float(times[index - 1]), pitch))
        first = None
    return plateaus


def _find_vibrato(times: np.ndarray, curve: np.ndarray) -> list[Technique]:
    """4~8Hz로 고르게 흔들리는 구간을 찾습니다."""
    window = round(0.45 / _FRAME_SEC)
    if len(curve) < window:
        return []
    x = np.arange(window) * _FRAME_SEC
    drift = np.vander(x / x[-1], 3)
    # 완만한 변화와 사인파 하나로 곡선을 설명해 보고, 사인파가 설명하는 비율을 신뢰도로 씁니다.
    waves = [
        np.column_stack([drift, np.sin(2 * np.pi * rate * x), np.cos(2 * np.pi * rate * x)])
        for rate in np.arange(4.0, 8.6, 0.25)
    ]
    found: list[tuple[float, float, float, float]] = []
    for first in range(0, len(curve) - window + 1, round(0.05 / _FRAME_SEC)):
        part = curve[first : first + window]
        flat = part - drift @ np.linalg.lstsq(drift, part, rcond=None)[0]
        spread = float((flat**2).sum())
        if not 0.07 <= np.sqrt(spread / window) <= 0.9:
            continue
        fits = [np.linalg.lstsq(wave, part, rcond=None)[0] for wave in waves]
        errors = [
            float(((part - wave @ fit) ** 2).sum()) for wave, fit in zip(waves, fits, strict=True)
        ]
        best = int(np.argmin(errors))
        purity = 1 - errors[best] / spread
        depth = float(np.hypot(*fits[best][-2:]))
        if purity >= 0.75 and depth >= 0.1:
            found.append((times[first], times[first + window - 1], depth, purity))
    merged: list[list[tuple[float, float, float, float]]] = []
    for item in found:
        if merged and item[0] <= merged[-1][-1][1]:
            merged[-1].append(item)
        else:
            merged.append([item])
    # 벤딩 한 번이 우연히 흔들림처럼 보이는 것을 막으려고 두 창 이상 이어진 것만 씁니다.
    return [
        Technique(
            "vibrato",
            float(items[0][0]),
            float(items[-1][1]),
            round(float(np.mean([item[3] for item in items])), 2),
            round(float(np.median([item[2] for item in items])), 2),
        )
        for items in merged
        if len(items) >= 2 and _count_swings(times, curve, items[0][0], items[-1][1]) >= 5
    ]


def _count_swings(times: np.ndarray, curve: np.ndarray, start: float, end: float) -> int:
    """중심보다 뚜렷이 높고 낮음을 번갈아 오간 횟수. 벤딩 한 번은 몇 번 되지 않습니다."""
    offset = curve - uniform_filter1d(curve, round(0.2 / _FRAME_SEC))
    offset = offset[(times >= start) & (times <= end)]
    limit = 0.5 * np.percentile(np.abs(offset), 90)
    sides = np.sign(offset[np.abs(offset) > limit])
    return int((np.diff(sides) != 0).sum()) + 1 if len(sides) else 0


def _attach_curves(
    notes: list[Note], times: np.ndarray, curve: np.ndarray, vibratos: list[Technique]
) -> None:
    for note in notes:
        for item in vibratos:
            if item.start < note.end - 0.15 and item.end > note.start + 0.15:
                note.techniques.append(item)
    moving = any(note.technique("bend") or note.technique("vibrato") for note in notes)
    if not moving and not any(note.link == "slide" for note in notes):
        return
    for index, note in enumerate(notes):
        following = notes[index + 1] if index + 1 < len(notes) else None
        slides_out = following is not None and following.link == "slide"
        slides_in = note.link == "slide"
        if not (note.technique("bend") or note.technique("vibrato") or slides_out or slides_in):
            continue
        inside = (times >= note.start) & (times <= note.end)
        moments, values = times[inside], curve[inside]
        if not slides_out:
            kept = _steady_length(moments, values)
            moments, values = moments[:kept], values[:kept]
        note.curve = [
            (float(time), round(float(value - note.pitch), 3))
            for time, value in zip(moments, values, strict=True)
        ]


def _steady_length(times: np.ndarray, values: np.ndarray) -> int:
    """음이 사라지는 순간 음높이를 잘못 읽은 부분을 뺀 길이."""
    jumps = np.flatnonzero(np.abs(np.diff(values)) > _IMPOSSIBLE_JUMP) + 1
    ending = [index for index in jumps if times[index] > times[-1] - _FADING_SEC]
    return int(ending[0]) if ending else len(values)


def _mark_palm_mutes(notes: list[Note], audio: StemAudio) -> None:
    """소리가 둔하고 곧바로 잦아드는 음을 팜뮤트로 추정합니다."""
    level = audio.level_db
    for group in group_onsets(notes):
        if any(note.link for note in group) or group[0].pitch > _HIGHEST_MUTE:
            continue
        first = audio.frame(group[0].start - 0.01)
        peak = first + int(level[first : first + 14].argmax())
        if peak + 28 >= len(level):
            continue
        drop = float(level[peak] - level[peak + 17 : peak + 20].mean())
        power = audio.spectrum[:, peak + 6 : peak + 14].mean(axis=1) ** 2
        centroid = float((audio.frequencies * power).sum() / max(power.sum(), 1e-12))
        lowest_hz = float(librosa.midi_to_hz(min(note.pitch for note in group)))
        dull = float(np.clip((3.2 - centroid / lowest_hz) / 1.2, 0, 1))
        fading = float(np.clip((drop - 3.2) / 2.2, 0, 1))
        confidence = round(float(np.sqrt(dull * fading)), 2)
        if confidence >= MIN_CONFIDENCE:
            for note in group:
                note.techniques.append(Technique("palm_mute", note.start, note.end, confidence))
