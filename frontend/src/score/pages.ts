// Copyright (c) 2026 anyplan75. All rights reserved.
import { lastIndexAt } from "../timing/beat-grid.ts";

/** 악보 한 줄이 화면에서 차지하는 세로 범위 */
export interface SystemBox {
  top: number;
  bottom: number;
}

/**
 * 화면 맨 위에 둘 줄을 고릅니다.
 *
 * playing은 지금 연주하는 줄, ahead는 미리 보여 줄 줄입니다. 넘길 때 연주 중인 줄이 갑자기 사라지지
 * 않도록, 두 줄이 함께 들어가면 연주 중인 줄을 맨 위에 남깁니다.
 */
export function chooseTop(
  systems: readonly SystemBox[],
  height: number,
  top: number,
  playing: number,
  ahead: number,
): number {
  const fits = (from: number, to: number) => systems[to].bottom - systems[from].top <= height;
  const shown = (index: number) => index === top || (index > top && fits(top, index));
  // 한 줄만 들어가는 작은 화면에서는 다음 줄로 넘어간 뒤 잠시 앞 줄을 연주합니다.
  const turned = playing === top - 1 && ahead === top;
  if (turned || (shown(playing) && shown(ahead))) return top;
  if (ahead > playing && !fits(playing, ahead)) return shown(playing) || ahead === playing + 1 ? ahead : playing;
  return playing;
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
}
