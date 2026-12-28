// Copyright (c) 2026 anyplan75. All rights reserved.
import type { BeatGrid } from "../timing/beat-grid.ts";
import type { VoiceCue } from "../timing/cues.ts";

const CLICK_SEC = 0.04;
const FIRST_BEAT = { frequency: 1760, level: 0.6 };
const OTHER_BEAT = { frequency: 1175, level: 0.4 };
const FADE_SEC = 0.004;

/** 박마다 클릭 소리를 넣은 곡 길이의 소리. 표본 단위로 박에 맞습니다. */
export function buildClick(grid: BeatGrid, length: number, rate: number): Float32Array<ArrayBuffer> {
  const samples = new Float32Array(length);
  const [strong, weak] = [FIRST_BEAT, OTHER_BEAT].map((sound) => clickSound(sound, rate));
  grid.times.forEach((time, index) => {
    addAt(samples, grid.positions[index] === 1 ? strong : weak, Math.round(time * rate));
  });
  return samples;
}

/** 음성 안내를 제자리에 놓습니다. 다음 말이 시작되면 앞말은 거기서 끝냅니다. */
export function buildGuide(
  cues: readonly VoiceCue[],
  clip: (cue: VoiceCue) => Float32Array,
  length: number,
  rate: number,
): Float32Array<ArrayBuffer> {
  const samples = new Float32Array(length);
  cues.forEach((cue, index) => {
    const start = Math.round(cue.time * rate);
    const next = cues[index + 1];
    const room = next ? Math.round(next.time * rate) - start : length;
    let sound = clip(cue);
    if (sound.length > room) {
      sound = sound.slice(0, room);
      const fade = Math.min(room, Math.round(FADE_SEC * rate));
      for (let i = 0; i < fade; i++) sound[room - 1 - i] *= i / fade;
    }
    addAt(samples, sound, start);
  });
  return samples;
}

function clickSound({ frequency, level }: typeof FIRST_BEAT, rate: number): Float32Array {
  return Float32Array.from({ length: Math.round(CLICK_SEC * rate) }, (_, index) => {
    const time = index / rate;
    return level * Math.cos(2 * Math.PI * frequency * time) * Math.exp(-time * 120);
  });
}

function addAt(target: Float32Array, sound: Float32Array, start: number): void {
  const from = Math.max(0, -start);
  const to = Math.min(sound.length, target.length - start);
  for (let index = from; index < to; index++) target[start + index] += sound[index];
}
