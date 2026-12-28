# Copyright (c) 2026 anyplan75. All rights reserved.
"""미디 연주를 소리로 만듭니다."""

from __future__ import annotations

import hashlib
import logging
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx
import numpy as np
import soundfile

from ..export.midi import CHANNELS, PROGRAMS, SampleGrid, instrument_track
from ..schema import Performance

logger = logging.getLogger("scoreforge.sound")

SAMPLE_RATE = 44_100
_DRUM_CHANNEL = CHANNELS["drums"]
_SUSTAIN = 64
_CENTER = 8192
_LOUDEST = 0.9

# MuseScore에 들어 있는 악기 소리. 라이선스는 설정 화면의 목록을 봅니다.
FONT_NAME = "MS Basic.sf3"
FONT_HASH = "5ea2375e8bd7d8e71def1036978c1621e85b66934169b6a2744b27b9b3c2d99c"
FONT_URL = "https://raw.githubusercontent.com/musescore/MuseScore/v4.7.8/share/sound/MS%20Basic.sf3"
_INSTALLED_FONTS = {
    "darwin": Path("/Applications/MuseScore 4.app/Contents/Resources/sound") / FONT_NAME,
    "win32": Path("C:/Program Files/MuseScore 4/sound") / FONT_NAME,
}


def installed_font() -> Path | None:
    """이 컴퓨터에 설치된 MuseScore의 악기 소리. 없으면 None입니다."""
    path = _INSTALLED_FONTS.get(sys.platform)
    return path if path is not None and path.is_file() else None


class SoundUnavailable(Exception):
    """사용자에게 보여 줄 한국어 이유를 담습니다."""


class MidiPlayer:
    """음색 파일을 한 번만 읽어 두고, 전용 스레드 하나에서 차례로 소리를 만듭니다."""

    def __init__(self, model_dir: Path) -> None:
        self._model_dir = model_dir
        self._thread = ThreadPoolExecutor(1, thread_name_prefix="midi")
        self._synth = None
        self._font = 0

    def render(
        self, performance: Performance, duration: float, reference: Path, target: Path
    ) -> None:
        """원곡과 같은 길이로 만들고, 크기를 원곡의 그 악기에 맞춥니다."""
        self._thread.submit(self._render, performance, duration, reference, target).result()

    def close(self) -> None:
        self._thread.shutdown(wait=False, cancel_futures=True)

    def _render(
        self, performance: Performance, duration: float, reference: Path, target: Path
    ) -> None:
        length = round(duration * SAMPLE_RATE)
        samples = self._play(performance, length)
        original, rate = soundfile.read(str(reference), dtype="float32", always_2d=True)
        wanted, made = _loudness(original.mean(axis=1), rate), _loudness(samples, SAMPLE_RATE)
        gain = wanted / made if wanted > 0 and made > 0 else 1.0
        peak = float(np.abs(samples).max(initial=0.0))
        if peak * gain > _LOUDEST:
            gain = _LOUDEST / peak
        soundfile.write(target, samples * gain, SAMPLE_RATE, subtype="PCM_16", format="WAV")

    def _play(self, performance: Performance, length: int) -> np.ndarray:
        synth = self._ready()
        chunks: list[np.ndarray] = []
        made = 0
        held: dict[int, set[int]] = {}
        pedal: set[int] = set()
        for message in instrument_track(performance, SampleGrid(SAMPLE_RATE)):
            wait = min(message.time, length - made)
            if wait > 0:
                chunks.append(_generate(synth, wait))
                made += wait
            if message.is_meta or made >= length:
                continue
            channel = message.channel
            if message.type == "note_on":
                held.get(channel, set()).discard(message.note)
                synth.noteon(channel, message.note, message.velocity)
            elif message.type == "note_off":
                if channel in pedal:
                    held.setdefault(channel, set()).add(message.note)
                else:
                    synth.noteoff(channel, message.note)
            elif message.type == "pitchwheel":
                synth.pitchbend(channel, message.pitch + _CENTER)
            elif message.type == "control_change" and message.control == _SUSTAIN:
                # 이 합성기는 서스테인 페달을 지원하지 않아 음을 끝내는 때를 직접 늦춥니다.
                if message.value >= 64:
                    pedal.add(channel)
                else:
                    pedal.discard(channel)
                    for note in held.pop(channel, ()):
                        synth.noteoff(channel, note)
            elif message.type == "control_change":
                synth.control_change(channel, message.control, message.value)
        if made < length:
            chunks.append(_generate(synth, length - made))
        return np.concatenate(chunks)

    def _ready(self):
        import tinysoundfont

        if self._synth is None:
            synth = tinysoundfont.Synth(samplerate=SAMPLE_RATE, gain=-6)
            self._font = synth.sfload(str(self._font_path()))
            self._synth = synth
        synth = self._synth
        synth.sounds_off()
        programs = {channel: PROGRAMS["guitar"] for channel in (*range(6), 11)}
        programs |= {CHANNELS[stem]: PROGRAMS[stem] for stem in CHANNELS if stem in PROGRAMS}
        for channel, program in programs.items():
            synth.program_select(channel, self._font, 0, program)
            synth.pitchbend(channel, _CENTER)
        synth.program_select(_DRUM_CHANNEL, self._font, 128, 0, True)
        return synth

    def _font_path(self) -> Path:
        downloaded = self._model_dir / "sounds" / FONT_NAME
        for path in (downloaded, installed_font()):
            if path is not None and path.is_file():
                return path
        logger.info("미디 음색을 내려받습니다.")
        downloaded.parent.mkdir(parents=True, exist_ok=True)
        temporary = downloaded.with_suffix(".tmp")
        digest = hashlib.sha256()
        try:
            with (
                httpx.stream("GET", FONT_URL, follow_redirects=True, timeout=30) as response,
                temporary.open("wb") as file,
            ):
                response.raise_for_status()
                for chunk in response.iter_bytes():
                    digest.update(chunk)
                    file.write(chunk)
        except (httpx.HTTPError, OSError) as error:
            logger.warning("미디 음색을 내려받지 못했습니다: %s", error)
            temporary.unlink(missing_ok=True)
            raise SoundUnavailable(
                "미디 음색을 내려받지 못했습니다. 인터넷 연결을 확인해 주세요."
            ) from None
        if digest.hexdigest() != FONT_HASH:
            temporary.unlink(missing_ok=True)
            raise SoundUnavailable("내려받은 미디 음색 파일이 올바르지 않습니다.")
        os.replace(temporary, downloaded)
        return downloaded


def _generate(synth, count: int) -> np.ndarray:
    stereo = np.frombuffer(synth.generate(count), dtype=np.float32).reshape(-1, 2)
    return stereo.mean(axis=1)


def _loudness(samples: np.ndarray, rate: int) -> float:
    """소리가 나는 구간만의 크기(RMS). 쉬는 곳이 많은 악기도 연주할 때의 크기로 견줍니다."""
    frame = rate // 10
    count = len(samples) // frame
    if count == 0:
        return 0.0
    powers = (samples[: count * frame].reshape(count, frame) ** 2).mean(axis=1)
    loud = powers[powers > powers.max() / 100]
    return float(np.sqrt(loud.mean())) if powers.max() > 1e-8 else 0.0
