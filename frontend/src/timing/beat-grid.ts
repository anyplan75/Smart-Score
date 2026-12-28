// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Beat, MeterPoint, TimeSignature } from "../서버연결/types.ts";
import type { Loop } from "./clock.ts";

// 박 시각은 천분의 일 초로 저장되므로 그만큼은 같은 때로 봅니다.
const SAME_SEC = 0.002;

export interface GridBar extends TimeSignature {
  /** 첫 박의 순서와 다음 마디 첫 박의 순서 */
  from: number;
  to: number;
  start: number;
  end: number;
}

/** 곡 위치(초)와 박, 마디를 서로 바꿉니다. 박의 순서는 0부터이고 박 사이는 소수로 나타냅니다. */
export class BeatGrid {
  readonly times: readonly number[];
  readonly positions: readonly number[];
  readonly bars: readonly GridBar[];
  private readonly meters: readonly MeterPoint[];

  constructor(beats: readonly Beat[], meters: readonly MeterPoint[], base: TimeSignature) {
    this.times = beats.map((beat) => beat.time_sec);
    this.positions = beats.map((beat) => beat.position);
    this.meters = meters.length > 0 ? meters : [{ ...base, time_sec: 0 }];
    const downbeats = this.positions.flatMap((position, index) => (position === 1 ? [index] : []));
    this.bars = downbeats.map((from, order) => {
      const meter = this.meterAt(this.times[from]);
      const to = downbeats[order + 1] ?? from + meter.numerator;
      return { ...meter, from, to, start: this.timeAt(from), end: this.timeAt(to) };
    });
  }

  meterAt(seconds: number): TimeSignature {
    let current = this.meters[0];
    for (const meter of this.meters) if (meter.time_sec <= seconds + SAME_SEC) current = meter;
    return { numerator: current.numerator, denominator: current.denominator };
  }

  /** 곡 위치에 있는 박의 순서. 양 끝 바깥은 가까운 박의 빠르기로 이어 갑니다. */
  beatAt(seconds: number): number {
    const { times } = this;
    if (times.length < 2) return 0;
    const index = Math.min(Math.max(lastIndexAt(times, seconds), 0), times.length - 2);
    return index + (seconds - times[index]) / (times[index + 1] - times[index]);
  }

  timeAt(beat: number): number {
    const { times } = this;
    if (times.length < 2) return times[0] ?? 0;
    const index = Math.min(Math.max(Math.floor(beat), 0), times.length - 2);
    return times[index] + (beat - index) * (times[index + 1] - times[index]);
  }

  /** 지금부터 정한 박 수만큼 지났을 때의 곡 위치. 되풀이하는 중이면 구간 처음으로 돌아갑니다. */
  ahead(seconds: number, beats: number, loop: Loop | null = null): number {
    const beat = this.beatAt(seconds) + beats;
    if (!loop) return this.timeAt(beat);
    const [from, to] = [this.beatAt(loop.from), this.beatAt(loop.to)];
    return this.timeAt(beat < to ? beat : from + ((beat - from) % (to - from)));
  }

  /** 지금 울리는 박이 마디의 몇 번째인지와 마디의 박 수. 첫 박 전이나 끝 박이 지난 뒤면 null입니다. */
  countAt(seconds: number): { position: number; count: number } | null {
    const beat = this.beatAt(seconds + SAME_SEC);
    const index = Math.floor(beat);
    if (this.times.length < 2 || index < 0 || beat >= this.times.length) return null;
    return { position: this.positions[index], count: this.meterAt(this.times[index]).numerator };
  }

  nearestBeat(seconds: number): number {
    return Math.min(Math.max(Math.round(this.beatAt(seconds)), 0), this.times.length - 1);
  }

  barAt(seconds: number): number {
    return lastIndexAt(
      this.bars.map((bar) => bar.start),
      seconds + SAME_SEC,
    );
  }
}

/** 정렬된 시각 중 target보다 늦지 않은 마지막 순서. 없으면 -1 */
export function lastIndexAt(times: readonly number[], target: number): number {
  let low = 0;
  let high = times.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (times[middle] <= target) low = middle + 1;
    else high = middle;
  }
  return low - 1;
}
