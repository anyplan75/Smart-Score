# Copyright (c) 2026 anyplan75. All rights reserved.
"""업로드한 음원의 형식과 길이를 검사합니다."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path, PurePath
from typing import Literal

import soundfile

AudioFormat = Literal["mp3", "wav", "flac"]

SUPPORTED_EXTENSIONS: dict[str, AudioFormat] = {".mp3": "mp3", ".wav": "wav", ".flac": "flac"}

# 확장자를 바꾼 파일을 막기 위해 libsndfile이 실제로 읽은 형식과 맞춰 봅니다.
_REAL_FORMATS: dict[AudioFormat, frozenset[str]] = {
    "mp3": frozenset({"MP3", "MPEG"}),
    "wav": frozenset({"WAV", "WAVEX", "RF64"}),
    "flac": frozenset({"FLAC"}),
}

MIN_DURATION_SEC = 5.0


class InvalidAudio(Exception):
    """사용자에게 그대로 보여 줄 수 있는 한국어 이유를 담습니다."""


@dataclass(frozen=True)
class AudioInfo:
    format: AudioFormat
    duration_sec: float
    sample_rate: int
    channels: int


def format_from_name(filename: str) -> AudioFormat:
    extension = PurePath(filename).suffix.lower()
    try:
        return SUPPORTED_EXTENSIONS[extension]
    except KeyError:
        raise InvalidAudio("MP3, WAV, FLAC 파일만 올릴 수 있습니다.") from None


def inspect_audio(path: Path, expected: AudioFormat, max_duration_sec: int) -> AudioInfo:
    try:
        info = soundfile.info(str(path))
    except soundfile.LibsndfileError:
        raise InvalidAudio("음원을 읽을 수 없습니다. 파일이 손상되었는지 확인해 주세요.") from None

    if info.format not in _REAL_FORMATS[expected]:
        raise InvalidAudio(f"파일 내용이 {expected.upper()} 형식이 아닙니다.")
    if info.channels > 2:
        raise InvalidAudio("모노 또는 스테레오 음원만 올릴 수 있습니다.")
    if info.duration < MIN_DURATION_SEC:
        raise InvalidAudio(f"음원이 너무 짧습니다. {MIN_DURATION_SEC:.0f}초 이상이어야 합니다.")
    if info.duration > max_duration_sec:
        raise InvalidAudio(f"음원이 너무 깁니다. {max_duration_sec // 60}분까지 올릴 수 있습니다.")

    return AudioInfo(
        format=expected,
        duration_sec=round(info.duration, 3),
        sample_rate=info.samplerate,
        channels=info.channels,
    )
