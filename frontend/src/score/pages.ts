// Copyright (c) 2026 anyplan75. All rights reserved.
import { lastIndexAt } from "../timing/beat-grid.ts";

/** 악보의 한 줄이나 한 마디가 스크롤 방향으로 차지하는 범위 */
export interface Span {
  from: number;
  to: number;
}

/**
 * 화면 맨 앞에 둘 줄(가로 악보에서는 마디)을 고릅니다.
 *
 * playing은 지금 연주하는 곳, ahead는 미리 보여 줄 곳입니다. 연주 중인 곳은 언제나 화면에 남깁니다.
 * 둘이 함께 들어가지 않으면, 함께 들어가는 가장 먼 곳까지만 미리 보여 줍니다.
 */
export function chooseFirst(
  spans: readonly Span[],
  size: number,
  first: number,
  playing: number,
  ahead: number,
): number {
  const fits = (from: number, to: number) => from === to || spans[to].to - spans[from].from <= size;
  const shown = (index: number) => index >= first && fits(first, index);
  let target = ahead;
  while (target > playing && !fits(playing, target)) target--;
  if (target < playing && !fits(target, playing)) target = playing;
  if (shown(playing) && shown(target)) return first;
  return Math.min(playing, target);
}

/** 시각마다의 가로 위치. 사이는 고르게 이어 갑니다. */
export class TimePath {
  private readonly times: number[];
  private readonly xs: number[];

  constructor(points: readonly (readonly [time: number, x: number])[]) {
    this.times = points.map(([time]) => time);
    this.xs = points.map(([, x]) => x);
  }

  /** 첫 음의 가로 위치 */
  get start(): number {
    return this.xs[0];
  }

  xAt(time: number): number {
    const { times, xs } = this;
    const index = lastIndexAt(times, time);
    if (index < 0) return xs[0];
    if (index >= times.length - 1) return xs[xs.length - 1];
    const ratio = (time - times[index]) / (times[index + 1] - times[index]);
    return xs[index] + ratio * (xs[index + 1] - xs[index]);
  }

  /** from부터 to 앞까지의 음 가운데 x에 가장 가까운 음의 시각. 음이 없으면 null입니다. */
  nearest(x: number, from: number, to: number): number | null {
    let best: number | null = null;
    let distance = Infinity;
    this.times.forEach((time, index) => {
      const away = Math.abs(this.xs[index] - x);
      if (time < from || time >= to || away >= distance) return;
      best = time;
      distance = away;
    });
    return best;
  }
}
