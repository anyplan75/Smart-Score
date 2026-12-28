# Copyright (c) 2026 anyplan75. All rights reserved.
"""이조한 원곡, 미디 소리, 구간 찾기 시험."""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pytest
import soundfile

from app.schema import Beat, PedalPress, Performance, PerformedNote, Stem
from app.song_form import SECTION_NAMES, estimate_song_form
from app.sound.pitch import shift_pitch
from app.sound.synth import _INSTALLED_FONTS, SAMPLE_RATE, MidiPlayer
from app.sound.voice import WORDS

RATE = 44_100


def frequency(samples: np.ndarray, rate: int = RATE) -> float:
    spectrum = np.abs(np.fft.rfft(samples * np.hanning(len(samples)), 8 * len(samples)))
    return float(np.argmax(spectrum)) * rate / (8 * len(samples))


def cents(measured: float, wanted: float) -> float:
    return 1200 * float(np.log2(measured / wanted))


@pytest.mark.parametrize("semitones", [2, 6, -6])
def test_shifted_audio_keeps_length_and_start(semitones: int) -> None:
    time = np.arange(3 * RATE) / RATE
    tone = np.where(time > 1, 0.4 * np.sin(2 * np.pi * 330 * time), 0).astype(np.float32)
    moved = shift_pitch(np.stack([tone, tone], axis=1), RATE, semitones)
    assert moved.shape == (len(tone), 2)
    middle = moved[int(1.5 * RATE) : int(2.5 * RATE), 0]
    assert abs(cents(frequency(middle), 330 * 2 ** (semitones / 12))) < 10
    energy = np.convolve(moved[:, 0] ** 2, np.ones(200) / 200, "same")
    start = np.argmax(energy > energy.max() / 4) / RATE
    assert start == pytest.approx(1.0, abs=0.02)


@pytest.mark.skipif(
    not any(path.is_file() for path in _INSTALLED_FONTS.values()), reason="미디 음색 파일이 없음"
)
def test_midi_sound_is_in_time_in_tune_and_as_loud_as_the_stem(tmp_path: Path) -> None:
    notes = [
        PerformedNote(id=1, start_sec=1.0, end_sec=1.5, pitch=69, velocity=100),
        PerformedNote(id=2, start_sec=3.0, end_sec=3.5, pitch=60, velocity=100),
    ]
    reference = tmp_path / "stem.wav"
    noise = np.random.default_rng(1).normal(0, 0.05, 5 * RATE)
    soundfile.write(reference, noise, RATE)
    player = MidiPlayer(tmp_path)
    try:
        dry, wet = tmp_path / "dry.wav", tmp_path / "wet.wav"
        piano = Performance(stem_id="piano", notes=notes)
        player.render(piano, 5.0, reference, dry)
        piano.pedal = [PedalPress(start_sec=1.1, end_sec=2.8, confidence=1)]
        player.render(piano, 5.0, reference, wet)
        # 줄을 찾지 못한 기타 음도 소리가 나야 합니다.
        guitar = Performance(stem_id="guitar", notes=notes)
        player.render(guitar, 5.0, reference, tmp_path / "guitar.wav")
    finally:
        player.close()
    samples, _ = soundfile.read(dry)
    assert len(samples) == 5 * SAMPLE_RATE
    assert np.abs(samples[: int(0.995 * RATE)]).max() < 0.002
    assert np.abs(samples[RATE : int(1.02 * RATE)]).max() > 0.01
    assert abs(cents(frequency(samples[int(1.05 * RATE) : int(1.45 * RATE)]), 440)) < 10
    assert np.abs(samples).max() <= 0.91

    def power(path: Path) -> float:
        part = soundfile.read(path)[0][int(2.0 * RATE) : int(2.6 * RATE)]
        return float((part**2).mean())

    assert power(wet) > 20 * power(dry)
    assert np.abs(soundfile.read(tmp_path / "guitar.wav")[0]).max() > 0.02


def test_every_section_name_can_be_spoken() -> None:
    assert set(SECTION_NAMES) <= set(WORDS)
    assert {str(number) for number in range(1, 16)} <= set(WORDS)


def test_song_form_of_a_known_song(tmp_path: Path) -> None:
    beat, rate = 0.5, 22_050
    rng = np.random.default_rng(1)
    triads = {"C": (48, 52, 55), "G": (43, 47, 50), "Am": (45, 48, 52), "F": (41, 45, 48)}
    triads |= {"Dm": (50, 53, 57), "Em": (40, 43, 47)}
    intro = ("Intro", 4, "C F", {"piano": 0.5})
    verse = ("Verse", 8, "C Am Dm G", {"piano": 0.5, "bass": 0.5, "drums": 0.3, "vocals": 0.5})
    chorus = (
        "Chorus", 8, "F G Em Am",
        {"piano": 0.8, "bass": 0.8, "drums": 0.8, "vocals": 0.9, "guitar": 0.8},
    )  # fmt: skip
    outro = ("Outro", 4, "C F", {"piano": 0.4})
    plan = [intro, verse, chorus, verse, chorus, outro]
    bar_length = int(4 * beat * rate)
    time = np.arange(bar_length) / rate
    total = sum(item[1] for item in plan)
    ids = ("vocals", "drums", "bass", "guitar", "piano", "other")
    tracks = {name: rng.normal(0, 1e-5, total * bar_length) for name in ids}
    truth, bar = [], 0
    for label, length, progression, players in plan:
        truth.append((bar * 4 * beat, label))
        names = progression.split()
        for index in range(length):
            triad = triads[names[index % len(names)]]
            for name, gain in players.items():
                if name == "drums":
                    sound = rng.normal(size=bar_length) * np.exp(-(time % beat) * 20)
                else:
                    octave = {"bass": -12, "vocals": 24}.get(name, 12)
                    tones = triad[:1] if name in ("bass", "vocals") else triad
                    sound = sum(
                        np.sin(2 * np.pi * 440 * 2 ** ((tone + octave - 69) / 12) * time)
                        for tone in tones
                    )
                tracks[name][bar * bar_length : (bar + 1) * bar_length] += 0.1 * gain * sound
            bar += 1
    (tmp_path / "stems").mkdir()
    stems = []
    for name, samples in tracks.items():
        soundfile.write(tmp_path / f"stems/{name}.wav", samples, rate)
        stems.append(Stem(id=name, name=name, path=f"stems/{name}.wav"))
    soundfile.write(tmp_path / "mix.wav", sum(tracks.values()), rate)
    beats = [Beat(time_sec=i * beat, position=i % 4 + 1) for i in range(total * 4)]
    found = estimate_song_form(tmp_path, "mix.wav", stems, beats, total * 4 * beat)
    assert [(marker.time_sec, marker.label) for marker in found] == truth
