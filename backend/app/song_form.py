# Copyright (c) 2026 anyplan75. All rights reserved.
"""곡의 구간(Intro, Verse, Chorus 등)을 추정합니다.

마디마다 화음과 악기별 소리 크기를 재고, 앞뒤가 크게 달라지는 마디에서 나눈 뒤 서로 닮은 구간을
묶습니다. 이름은 되풀이되는 횟수와 소리 크기로 짐작한 값이라 화면에서 고칠 수 있습니다.
"""

from __future__ import annotations

import itertools
import uuid
from pathlib import Path

import librosa
import numpy as np

from .schema import Beat, SongFormMarker, Stem

# 화면과 음성 안내가 함께 쓰는 구간 이름
SECTION_NAMES = (
    "Intro", "Verse", "Pre-Chorus", "Chorus", "Post-Chorus", "Bridge", "Interlude", "Solo",
    "Instrumental", "Breakdown", "Hook", "Tag", "Vamp", "Ending", "Outro",
)  # fmt: skip

_RATE = 22_050
_HOP = 1024
# 구간은 이보다 짧게 나누지 않습니다(마디).
_SHORTEST = 4
_KERNEL = 4
# 이보다 긴 첫 구간과 마지막 구간은 전주나 후주로 보지 않습니다(마디).
_LONGEST_EDGE = 8
_SAME_SECTION = 0.82


def estimate_song_form(
    folder: Path, source: str, stems: list[Stem], beats: list[Beat], duration: float
) -> list[SongFormMarker]:
    bars = [beat.time_sec for beat in beats if beat.position == 1]
    if len(bars) < 2:
        return []
    edges = [*bars, max(duration, bars[-1] + 0.5)]
    harmony = _harmony(folder / source, edges)
    levels = np.array([_levels(folder / stem.path, edges) for stem in stems]).T
    starts = _boundaries(harmony, levels)
    voice = next((i for i, stem in enumerate(stems) if stem.id == "vocals"), None)
    labels = _names(starts, harmony, levels, voice)
    return [
        SongFormMarker(id=uuid.uuid4().hex[:12], time_sec=round(bars[start], 4), label=label)
        for start, label in zip(starts, labels, strict=True)
    ]


def _harmony(path: Path, edges: list[float]) -> np.ndarray:
    samples, _ = librosa.load(str(path), sr=_RATE, mono=True)
    chroma = librosa.feature.chroma_cqt(y=samples, sr=_RATE, hop_length=_HOP)
    rows = []
    for start, end in itertools.pairwise(edges):
        # 마디 안의 화음 진행까지 비교하도록 앞뒤 반마디를 따로 잽니다.
        middle = (start + end) / 2
        halves = [_slice(chroma, a, b) for a, b in ((start, middle), (middle, end))]
        rows.append(np.concatenate(halves))
    return np.array(rows)


def _slice(chroma: np.ndarray, start: float, end: float) -> np.ndarray:
    first, last = (int(time * _RATE / _HOP) for time in (start, end))
    part = chroma[:, first : max(last, first + 1)]
    mean = part.mean(axis=1) if part.shape[1] else np.zeros(12)
    return mean / (np.linalg.norm(mean) + 1e-9)


def _levels(path: Path, edges: list[float]) -> np.ndarray:
    """마디별 소리 크기를 그 악기의 가장 큰 마디에 견주어 0~1로 나타냅니다."""
    samples, _ = librosa.load(str(path), sr=_RATE, mono=True)
    powers = []
    for start, end in itertools.pairwise(edges):
        part = samples[int(start * _RATE) : int(end * _RATE)]
        powers.append(float(np.mean(part**2)) if len(part) else 0.0)
    decibels = 10 * np.log10(np.array(powers) + 1e-10)
    # -60dB보다 작으면 분리하면서 샌 소리입니다.
    top = max(float(decibels.max()), -45.0)
    return np.clip(1 + (decibels - top) / 30, 0, 1)


def _boundaries(harmony: np.ndarray, levels: np.ndarray) -> list[int]:
    """앞 4마디와 뒤 4마디가 가장 다른 곳을 고릅니다."""
    count = len(levels)
    change = np.zeros(count)
    for bar in range(2, count - 1):
        before = slice(max(0, bar - _KERNEL), bar)
        after = slice(bar, min(count, bar + _KERNEL))
        loudness = np.abs(levels[before].mean(axis=0) - levels[after].mean(axis=0)).mean()
        chords = 1 - _cosine(harmony[before].mean(axis=0), harmony[after].mean(axis=0))
        # 그 마디에서 바로 바뀌는지도 보아 경계를 한 마디 단위로 맞춥니다.
        step = np.abs(levels[bar] - levels[bar - 1]).mean()
        change[bar] = 2 * loudness + chords + step

    threshold = max(0.25, float(change.mean() + 0.6 * change.std()))
    starts = [0]
    for bar in np.argsort(-change):
        if change[bar] < threshold:
            break
        close = [start for start in starts if abs(start - bar) < _SHORTEST]
        # 곡의 처음과 끝에는 두 마디짜리 전주나 후주가 흔합니다.
        if not close or (close == [0] and bar >= 2):
            starts.append(int(bar))
    return sorted(starts)


def _names(
    starts: list[int], harmony: np.ndarray, levels: np.ndarray, voice: int | None
) -> list[str]:
    ends = [*starts[1:], len(levels)]
    spans = [slice(start, end) for start, end in zip(starts, ends, strict=True)]
    energy = [float(levels[span].mean()) for span in spans]
    sung = [voice is not None and float(levels[span, voice].mean()) > 0.35 for span in spans]
    groups = _groups(spans, harmony, levels)
    has_voice = any(sung)

    # 노래하는(노래가 없는 곡이면 모든) 구간 중 되풀이되고 소리가 큰 묶음을 후렴으로 봅니다.
    scores: dict[int, float] = {}
    for index, group in enumerate(groups):
        if sung[index] or not has_voice:
            members = [i for i, other in enumerate(groups) if other == group]
            repeats = min(len(members), 3)
            scores[group] = float(np.mean([energy[i] for i in members])) + 0.12 * (repeats - 1)
    enough = len(spans) >= 3 and len(scores) >= 2
    chorus = max(scores, key=lambda group: scores[group]) if enough else None

    labels = []
    last = len(spans) - 1
    for index, group in enumerate(groups):
        short = spans[index].stop - spans[index].start <= _LONGEST_EDGE
        if index == 0 and last > 0 and short and not sung[0] and group != chorus:
            labels.append("Intro")
        elif index == last and last > 0 and short and not sung[last] and group != chorus:
            labels.append("Outro")
        elif group == chorus:
            labels.append("Chorus")
        elif has_voice and not sung[index]:
            labels.append("Interlude")
        elif index > last / 2 and groups.count(group) == 1 and chorus in groups[:index]:
            labels.append("Bridge")
        else:
            labels.append("Verse")
    return labels


def _groups(spans: list[slice], harmony: np.ndarray, levels: np.ndarray) -> list[int]:
    """화음 진행과 악기 편성이 닮은 구간에 같은 번호를 붙입니다."""
    groups: list[int] = []
    for index, span in enumerate(spans):
        found = None
        for earlier in range(index):
            chords = _progression_likeness(harmony[span], harmony[spans[earlier]])
            players = 1 - float(
                np.abs(levels[span].mean(axis=0) - levels[spans[earlier]].mean(axis=0)).mean()
            )
            if 0.5 * chords + 0.5 * players >= _SAME_SECTION and players >= 0.8:
                found = groups[earlier]
                break
        groups.append(max(groups, default=-1) + 1 if found is None else found)
    return groups


def _progression_likeness(first: np.ndarray, second: np.ndarray) -> float:
    length = min(len(first), len(second), 8)
    pairs = zip(first[:length], second[:length], strict=True)
    return float(np.mean([_cosine(a, b) for a, b in pairs]))


def _cosine(first: np.ndarray, second: np.ndarray) -> float:
    return float(first @ second / (np.linalg.norm(first) * np.linalg.norm(second) + 1e-9))
