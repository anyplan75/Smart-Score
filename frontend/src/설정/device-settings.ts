// Copyright (c) 2026 anyplan75. All rights reserved.
"use client";

import { useSyncExternalStore } from "react";
import type { TuningName } from "@/서버연결/types";

export interface InstrumentSetup {
  capo: number;
  tuning: TuningName;
}

/** 이 기기에만 저장하는 설정. 곡 자료(project.json)에는 넣지 않습니다. */
export interface DeviceSettings {
  /** 악보를 다음 부분보다 몇 박 먼저 넘길지 */
  turnBeats: number;
  /** "곡 번호/악기"마다의 카포와 조율 */
  setups: Record<string, InstrumentSetup>;
}

const KEY = "scoreforge.device-settings";
const DEFAULTS: DeviceSettings = { turnBeats: 2, setups: {} };
export const MAX_TURN_BEATS = 8;
export const STANDARD_SETUP: InstrumentSetup = { capo: 0, tuning: "standard" };

let current: DeviceSettings | null = null;
const listeners = new Set<() => void>();

function read(): DeviceSettings {
  if (current === null) {
    try {
      current = { ...DEFAULTS, ...JSON.parse(localStorage.getItem(KEY) ?? "{}") };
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
