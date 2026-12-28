// Copyright (c) 2026 anyplan75. All rights reserved.
"use client";

import { useSyncExternalStore } from "react";
import { DEFAULT_PEDAL, type PedalMap } from "@/controls/pedal";
import type { TuningName } from "@/서버연결/types";

export interface InstrumentSetup {
  capo: number;
  tuning: TuningName;
}

/** 무대에서 연주 위치를 잘 보이게 하는 기능. 하나씩 켜고 끕니다. */
export interface StageSettings {
  /** 현재 마디 음영과 굵은 진행 막대 */
  bar: boolean;
  /** 지나간 마디를 흐리게 */
  focus: boolean;
  /** 줄이나 구간이 바뀌기 한 마디 전 알림 */
  notice: boolean;
  /** 맨 위 박자 표시등 */
  lights: boolean;
  /** 고대비 색 */
  contrast: boolean;
}

/** 이 기기에만 저장하는 설정. 곡 자료(project.json)에는 넣지 않습니다. */
export interface DeviceSettings {
  /** 악보를 다음 부분보다 몇 박 먼저 넘길지 */
  turnBeats: number;
  /** "곡 번호/악기"마다의 카포와 조율 */
  setups: Record<string, InstrumentSetup>;
  stage: StageSettings;
  /** 화면에 맞춘 악보 크기에 곱하는 배율 */
  zoom: number;
  pedal: PedalMap;
  /** 웹 MIDI를 쓰겠다고 켰는지 */
  midi: boolean;
  /** 자동 잠금을 꺼 달라는 안내를 닫았는지 */
  sleepNoticeClosed: boolean;
}

const KEY = "scoreforge.device-settings";
const DEFAULTS: DeviceSettings = {
  turnBeats: 2,
  setups: {},
  stage: { bar: true, focus: true, notice: true, lights: true, contrast: true },
  zoom: 1,
  pedal: DEFAULT_PEDAL,
  midi: false,
  sleepNoticeClosed: false,
};
export const MAX_TURN_BEATS = 8;
export const ZOOMS: readonly number[] = [0.6, 0.7, 0.8, 0.9, 1, 1.15, 1.3, 1.5, 1.75, 2];
export const STANDARD_SETUP: InstrumentSetup = { capo: 0, tuning: "standard" };

let current: DeviceSettings | null = null;
const listeners = new Set<() => void>();

function read(): DeviceSettings {
  if (current === null) {
    try {
      const saved = JSON.parse(localStorage.getItem(KEY) ?? "{}");
      current = {
        ...DEFAULTS,
        ...saved,
        stage: { ...DEFAULTS.stage, ...saved.stage },
        pedal: { ...DEFAULTS.pedal, ...saved.pedal },
      };
    } catch {
      // 저장소를 쓸 수 없거나 내용이 깨졌으면 기본값으로 시작합니다.
      current = DEFAULTS;
    }
  }
  return current as DeviceSettings;
}

function subscribe(listener: () => void): () => void {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function changeSettings(change: (settings: DeviceSettings) => DeviceSettings): void {
  current = change(read());
  try {
    localStorage.setItem(KEY, JSON.stringify(current));
  } catch {
    // 저장하지 못해도 지금 화면에서는 그대로 씁니다.
  }
  for (const listener of listeners) listener();
}

export function useDeviceSettings(): DeviceSettings {
  return useSyncExternalStore(subscribe, read, () => DEFAULTS);
}
