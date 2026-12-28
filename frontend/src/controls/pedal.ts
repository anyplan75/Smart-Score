// Copyright (c) 2026 anyplan75. All rights reserved.

export const PEDAL_ACTIONS = ["previous", "next", "chorus", "play"] as const;
export type PedalAction = (typeof PEDAL_ACTIONS)[number];
/** 동작마다 맡긴 페달 신호. "key:PageDown"이나 "midi:cc:0:64"처럼 적습니다. */
export type PedalMap = Record<PedalAction, string[]>;

export const ACTION_NAMES: Record<PedalAction, string> = {
  previous: "이전 구간",
  next: "다음 구간",
  chorus: "후렴 점프",
  play: "재생·정지",
};

// 블루투스 넘김 페달은 대부분 화살표나 PageUp/PageDown 글쇠로 신호를 보냅니다.
export const DEFAULT_PEDAL: PedalMap = {
  previous: ["key:PageUp", "key:ArrowLeft"],
  next: ["key:PageDown", "key:ArrowRight"],
  chorus: [],
  play: [],
};

/** 화면을 조작하는 데 꼭 필요한 글쇠는 페달로 쓰지 않습니다. */
const RESERVED = new Set([
  "Escape",
  "Tab",
  "Shift",
  "Control",
  "Alt",
  "Meta",
  "CapsLock",
  "Process",
  "Unidentified",
]);
const KEY_NAMES: Record<string, string> = {
  ArrowLeft: "←",
  ArrowRight: "→",
  ArrowUp: "↑",
  ArrowDown: "↓",
  " ": "스페이스",
  Enter: "엔터",
};
const MIDI_NAMES: Record<string, string> = { cc: "컨트롤", note: "음", pc: "프로그램" };
/** 이보다 큰 컨트롤 값을 밟은 것으로 봅니다. */
const PRESSED = 64;

export function inputOfKey(key: string): string | null {
  return RESERVED.has(key) ? null : `key:${key}`;
}

/** 페달을 밟는 신호만 알아봅니다. 떼는 신호와 그 밖의 신호는 null입니다. */
export function inputOfMidi(data: ArrayLike<number>): string | null {
  const [status = 0, number = 0, value = 0] = Array.from(data);
  const channel = status & 0x0f;
  switch (status & 0xf0) {
    case 0x90:
      return value > 0 ? `midi:note:${channel}:${number}` : null;
    case 0xb0:
      return value >= PRESSED ? `midi:cc:${channel}:${number}` : null;
    case 0xc0:
      return `midi:pc:${channel}:${number}`;
    default:
      return null;
  }
}

export function inputName(input: string): string {
  if (input.startsWith("key:")) {
    const key = input.slice(4);
    return KEY_NAMES[key] ?? key;
  }
  const [, kind, channel, number] = input.split(":");
  return `MIDI ${MIDI_NAMES[kind]} ${number} · 채널 ${Number(channel) + 1}`;
}

/** 신호 하나는 한 가지 동작만 맡습니다. 새로 맡기면 앞의 동작에서는 빠집니다. */
export function assign(map: PedalMap, action: PedalAction, input: string): PedalMap {
  const cleared = remove(map, input);
  return { ...cleared, [action]: [...cleared[action], input] };
}

export function remove(map: PedalMap, input: string): PedalMap {
  return Object.fromEntries(
    PEDAL_ACTIONS.map((action) => [action, map[action].filter((item) => item !== input)]),
  ) as PedalMap;
}

export function actionOf(map: PedalMap, input: string): PedalAction | null {
  return PEDAL_ACTIONS.find((action) => map[action].includes(input)) ?? null;
}
