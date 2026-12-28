// Copyright (c) 2026 anyplan75. All rights reserved.
import type { StemId } from "../서버연결/types.ts";

/** 원곡에서 분리한 소리와, 찾은 음표를 연주한 소리 */
export type Source = "original" | "midi";

export interface TrackMix {
  source: Source;
  /** 페이더 위치(0~1) */
  fader: number;
  muted: boolean;
  soloed: boolean;
}

export type Mix = Record<StemId, TrackMix>;

export const METER_FLOOR_DB = -60;

// 페이더 위치와 음량(dB). 자주 쓰는 0dB 근처가 넓게 움직이도록 구간마다 기울기가 다릅니다.
const CURVE: readonly (readonly [position: number, db: number])[] = [
  [0.04, -60],
  [0.25, -30],
  [0.5, -12],
  [0.75, 0],
  [1, 6],
];

export const UNITY_FADER = 0.75;

export function faderToDb(position: number): number {
  if (position < CURVE[0][0]) return -Infinity;
  const upper = Math.max(1, CURVE.findIndex(([point]) => position <= point));
  const [fromPosition, fromDb] = CURVE[upper - 1];
  const [toPosition, toDb] = CURVE[upper];
  return fromDb + ((position - fromPosition) / (toPosition - fromPosition)) * (toDb - fromDb);
}

export function dbToGain(db: number): number {
  return 10 ** (db / 20);
}

export function gainToDb(gain: number): number {
  return 20 * Math.log10(gain);
}

export function formatDb(db: number): string {
  if (db === -Infinity) return "-∞";
  const rounded = Math.abs(db) < 0.05 ? 0 : db;
  return `${rounded > 0 ? "+" : ""}${rounded.toFixed(1)}`;
}

/** 음소거가 솔로보다 우선합니다. 솔로가 하나라도 켜지면 솔로 트랙만 들립니다. */
export function trackGains(mix: Mix): Record<StemId, number> {
  const entries = Object.entries(mix) as [StemId, TrackMix][];
  const anySolo = entries.some(([, track]) => track.soloed);
  return Object.fromEntries(
    entries.map(([id, track]) => {
      const silent = track.muted || (anySolo && !track.soloed);
      return [id, silent ? 0 : dbToGain(faderToDb(track.fader))];
    }),
  ) as Record<StemId, number>;
}
