// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Part } from "@/stage/messages";

const KEY = "scoreforge.team";
const PARTS_WITH_NAMES = ["vocals", "guitar", "bass", "piano", "drums", "other", "all"];

/** 이 기기가 어느 세션에 어떤 파트로 들어갔는지. 새로고침하면 묻지 않고 다시 들어갑니다. */
export interface Joined {
  token: string;
  /** 끊겼다 돌아왔을 때 같은 기기임을 알리는 값 */
  key: string;
  part: Part;
}

function randomKey(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(16));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export function loadJoined(): Joined | null {
  try {
    const saved = JSON.parse(localStorage.getItem(KEY) ?? "null") as Joined | null;
    return saved && saved.token && saved.key && PARTS_WITH_NAMES.includes(saved.part) ? saved : null;
  } catch {
    return null;
  }
}

export function saveJoined(token: string, part: Part): Joined {
  const before = loadJoined();
  const joined = { token, part, key: before?.key ?? randomKey() };
  try {
    localStorage.setItem(KEY, JSON.stringify(joined));
  } catch {
    // 저장하지 못하면 새로고침할 때 파트를 다시 고르면 됩니다.
  }
  return joined;
}

/** QR 코드의 주소에서 # 뒤에 있는 세션 값 */
export function tokenFromAddress(): string | null {
  return location.hash.length > 1 ? location.hash.slice(1) : null;
}

/** 글꼴처럼 화면을 연 뒤에 늦게 받는 파일까지 목록에 들도록 기다리는 시간 */
const LATE_FILES_MS = 5000;

/** 화면 파일을 저장해 끊긴 채로도 새로고침되게 합니다. HTTPS가 아니면 브라우저가 막습니다. */
export function keepPageOffline(): void {
  if (!("serviceWorker" in navigator)) return;
  void navigator.serviceWorker
    .register("/sw.js", { scope: "/team" })
    .then(() => new Promise((resolve) => setTimeout(resolve, LATE_FILES_MS)))
    .then(() => navigator.serviceWorker.ready)
    .then((registration) => {
      const seen = performance.getEntriesByType("resource").map((entry) => entry.name);
      const own = seen.filter((address) => address.startsWith(location.origin));
      registration.active?.postMessage([...new Set(own)]);
    })
    .catch(() => {});
}

/** 연주하는 동안 화면이 꺼지지 않게 합니다. HTTPS에서만 되므로, 되지 않으면 false입니다. */
export function keepScreenOn(onChange: (kept: boolean) => void): () => void {
  let lock: WakeLockSentinel | null = null;
  let closed = false;
  const request = async () => {
    if (document.visibilityState !== "visible") return;
    try {
      const next = await navigator.wakeLock.request("screen");
      if (closed) void next.release();
      else {
        lock = next;
        onChange(true);
      }
    } catch {
      onChange(false);
    }
  };
  if (!("wakeLock" in navigator)) {
    onChange(false);
    return () => {};
  }
  void request();
  // 다른 앱에 다녀오면 풀리므로 돌아올 때마다 다시 겁니다.
  document.addEventListener("visibilitychange", request);
  return () => {
    closed = true;
    document.removeEventListener("visibilitychange", request);
    void lock?.release();
  };
}
