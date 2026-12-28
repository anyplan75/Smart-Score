// Copyright (c) 2026 anyplan75. All rights reserved.
"use client";

import { useEffect, useEffectEvent, useSyncExternalStore } from "react";
import { isTyping } from "@/components/controls";
import { useDeviceSettings } from "@/설정/device-settings";
import { actionOf, inputOfKey, inputOfMidi, type PedalAction } from "./pedal";

/** 신호를 받아 썼으면 true를 돌려줍니다. 그러면 화면의 다른 단축키로는 쓰이지 않습니다. */
type Listener = (input: string, repeated: boolean) => boolean;

export type MidiStatus =
  { state: "unsupported" | "off" | "asking" | "refused" } | { state: "on"; devices: string[] };

const OFF: MidiStatus = { state: "off" };
const UNSUPPORTED: MidiStatus = { state: "unsupported" };

// 나중에 붙은 쪽(설정 화면의 '등록')이 먼저 받습니다.
const listeners: Listener[] = [];
let midi: MidiStatus = OFF;
const midiWatchers = new Set<() => void>();

function deliver(input: string, repeated: boolean): boolean {
  return listeners.toReversed().some((listener) => listener(input, repeated));
}

function onKeyDown(event: KeyboardEvent): void {
  // 펼치는 목록에서는 화살표로 항목을 고릅니다.
  if (isTyping(event.target) || event.target instanceof HTMLSelectElement) return;
  if (event.metaKey || event.ctrlKey || event.altKey) return;
  const input = inputOfKey(event.key);
  if (!input || !deliver(input, event.repeat)) return;
  event.preventDefault();
  event.stopImmediatePropagation();
}

function listen(listener: Listener): () => void {
  // 공연 중 볼륨 막대나 버튼이 선택돼 있어도 페달이 먼저 듣도록 가장 앞에서 받습니다.
  if (listeners.length === 0) window.addEventListener("keydown", onKeyDown, { capture: true });
  listeners.push(listener);
  return () => {
    listeners.splice(listeners.indexOf(listener), 1);
    if (listeners.length === 0) window.removeEventListener("keydown", onKeyDown, { capture: true });
  };
}

function showMidi(status: MidiStatus): void {
  midi = status;
  for (const watcher of midiWatchers) watcher();
}

async function openMidi(): Promise<void> {
  if (midi.state !== "off" && midi.state !== "refused") return;
  if (!navigator.requestMIDIAccess) return showMidi(UNSUPPORTED);
  showMidi({ state: "asking" });
  try {
    const access = await navigator.requestMIDIAccess();
    const refresh = () => {
      const inputs = [...access.inputs.values()].filter((port) => port.state === "connected");
      for (const port of inputs) {
        port.onmidimessage = ({ data }) => {
          const input = data && inputOfMidi(data);
          if (input) deliver(input, false);
        };
      }
      showMidi({ state: "on", devices: inputs.map((port) => port.name ?? "이름 없는 기기") });
    };
    access.onstatechange = refresh;
    refresh();
  } catch {
    showMidi({ state: "refused" });
  }
}

/** 웹 MIDI의 상태. 켜 두었으면 화면을 열 때 바로 연결합니다. */
export function useMidi(): MidiStatus {
  const wanted = useDeviceSettings().midi;
  useEffect(() => {
    if (wanted) void openMidi();
  }, [wanted]);
  const status = useSyncExternalStore(
    (watcher) => {
      midiWatchers.add(watcher);
      return () => midiWatchers.delete(watcher);
    },
    () => (typeof navigator.requestMIDIAccess === "function" ? midi : UNSUPPORTED),
    () => OFF,
  );
  return status;
}

export { openMidi };

/** 페달을 밟으면 맡긴 동작을 합니다. */
export function usePedal(onAction: (action: PedalAction) => void, enabled = true): void {
  const { pedal } = useDeviceSettings();
  useMidi();
  const receive = useEffectEvent((input: string, repeated: boolean) => {
    const action = actionOf(pedal, input);
    if (!action) return false;
    if (!repeated) onAction(action);
    return true;
  });
  useEffect(() => {
    if (enabled) return listen((input, repeated) => receive(input, repeated));
  }, [enabled]);
}

/** 다음에 밟는 페달 하나를 받습니다. */
export function useNextInput(waiting: boolean, onInput: (input: string) => void): void {
  const receive = useEffectEvent(onInput);
  useEffect(() => {
    if (!waiting) return;
    return listen((input, repeated) => {
      if (!repeated) receive(input);
      return true;
    });
  }, [waiting]);
}
