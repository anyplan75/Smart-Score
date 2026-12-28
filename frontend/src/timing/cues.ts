// Copyright (c) 2026 anyplan75. All rights reserved.
import type { SongFormMarker } from "../서버연결/types.ts";
import type { BeatGrid } from "./beat-grid.ts";

export interface VoiceCue {
  word: string;
  fast: boolean;
  time: number;
}

/** 음성 조각의 길이(초)를 알려 줍니다. */
export type ClipLength = (word: string, fast: boolean) => number;

// 한 박이 이보다 짧으면 빨리 읽은 조각을 씁니다(초).
const FAST_BEAT_SEC = 0.5;
const GAP_SEC = 0.02;

/**
 * 구간이 시작하기 한 마디 앞에서 "이름, 2, 3, 4"를 읽는 시각을 정합니다.
 * 숫자는 박에 정확히 맞추고, 한 박보다 긴 이름은 "2"와 겹치지 않게 조금 먼저 시작합니다.
 */
export function planVoiceCues(
  sections: readonly SongFormMarker[],
  grid: BeatGrid,
  clipLength: ClipLength,
): VoiceCue[] {
  const cues: VoiceCue[] = [];
  let spokenUntil = 0;
  for (const section of [...sections].sort((a, b) => a.time_sec - b.time_sec)) {
    const target = grid.nearestBeat(section.time_sec);
    if (target < 1) continue;
    const count = grid.meterAt(grid.times[target - 1]).numerator;
    const first = target - count;
    if (count < 2 || first < 0) continue;
    const beat = (grid.times[target] - grid.times[first]) / count;
    const fast = beat < FAST_BEAT_SEC;
    const latest = grid.times[first + 1] - GAP_SEC - clipLength(section.label, fast);
    const start = Math.min(grid.times[first], latest);
    // 앞 안내가 끝나지 않았거나 곡이 시작하기 전이면 읽을 자리가 없습니다.
    if (start < spokenUntil) continue;
    cues.push({ word: section.label, fast, time: start });
    for (let number = 2; number <= count; number++) {
      cues.push({ word: String(number), fast, time: grid.times[first + number - 1] });
    }
    spokenUntil = grid.times[target];
  }
  return cues;
}
