// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Loop } from "../timing/clock.ts";

interface TimedBar {
  start_sec: number;
  end_sec: number;
}

/** 되풀이하는 첫 마디와 끝 마디 */
export interface LoopBars {
  first: number;
  last: number;
}

/** 마디를 얼마나 또렷하게 보일지 */
export type Focus = "bright" | "next" | "played";

const SAME_SEC = 0.002;
/** 지금 마디 뒤로 또렷하게 보일 마디 수 */
const BRIGHT_AHEAD = 2;
// 빛에 민감한 사람도 볼 수 있게 1초에 세 번까지만 깜빡입니다.
const SHORTEST_BLINK_SEC = 1 / 3;

export function barAt(bars: readonly TimedBar[], time: number): number {
  let low = 0;
  let high = bars.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (bars[middle].start_sec <= time + SAME_SEC) low = middle + 1;
    else high = middle;
  }
  return Math.max(0, low - 1);
}

/** 구간 끝에 거의 닿은 순간은 돌아간 것으로 봅니다. 구간 밖의 마디가 한순간 비치지 않게 합니다. */
export function settle(time: number, loop: Loop | null): number {
  return loop && time >= loop.to - SAME_SEC ? loop.from : time;
}

export function loopBars(bars: readonly TimedBar[], loop: Loop | null): LoopBars | null {
  if (!loop) return null;
  const first = barAt(bars, loop.from);
  return { first, last: Math.max(first, barAt(bars, loop.to - 2 * SAME_SEC)) };
}

/** 이어서 연주할 마디. 곡이 끝나면 null입니다. */
export function nextBar(bar: number, count: number, loop: LoopBars | null): number | null {
  if (loop && bar === loop.last) return loop.first;
  return bar + 1 < count ? bar + 1 : null;
}

/** 마디마다의 또렷함. 되풀이하는 중이면 돌아가서 연주할 마디도 미리 또렷하게 보입니다. */
export function focusOf(playing: number, count: number, loop: LoopBars | null): Focus[] {
  const levels = Array.from({ length: count }, (_, bar): Focus => (bar < playing ? "played" : "next"));
  let bar: number | null = playing;
  for (let step = 0; step <= BRIGHT_AHEAD && bar !== null; step++) {
    levels[bar] = "bright";
    bar = nextBar(bar, count, loop);
  }
  return levels;
}

/** 박에 맞춰 깜빡일 때 지금 켜져 있는지. beat는 마디 처음부터 지난 박 수입니다. */
export function blinkOn(beat: number, beatSec: number): boolean {
  const stride = Math.max(1, Math.ceil(SHORTEST_BLINK_SEC / beatSec - 1e-6));
  return (beat / stride) % 1 < 0.5;
}
