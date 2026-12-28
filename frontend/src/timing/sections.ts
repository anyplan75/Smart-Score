// Copyright (c) 2026 anyplan75. All rights reserved.
import type { SongFormMarker } from "../서버연결/types.ts";
import { type BeatGrid, lastIndexAt } from "./beat-grid.ts";

/** 바로 갈 수 있는 구간. 시각은 구간이 시작하는 마디의 첫 박입니다. */
export interface Section {
  id: string;
  label: string;
  /** 여러 번 나오는 구간에는 번호가 붙습니다. */
  name: string;
  time: number;
}

/** 버튼에 적기에 긴 이름 */
const SHORT: Record<string, string> = { Verse: "V" };
const CHORUS = "Chorus";
const SAME_SEC = 0.02;

/** 한 번만 나오는 구간은 이름 그대로, 되풀이되는 구간은 차례대로 번호를 붙입니다. 절은 늘 V1, V2입니다. */
export function sectionsOf(markers: readonly SongFormMarker[], grid: BeatGrid): Section[] {
  const total = new Map<string, number>();
  for (const { label } of markers) total.set(label, (total.get(label) ?? 0) + 1);
  const seen = new Map<string, number>();
  return markers.map(({ id, label, time_sec: time }) => {
    const order = (seen.get(label) ?? 0) + 1;
    seen.set(label, order);
    const short = SHORT[label];
    const name = short ? `${short}${order}` : total.get(label) === 1 ? label : `${label} ${order}`;
    return { id, label, name, time: grid.bars[Math.max(0, grid.barAt(time))]?.start ?? time };
  });
}

export function sectionAt(sections: readonly Section[], position: number): number {
  return lastIndexAt(
    sections.map((section) => section.time),
    position + SAME_SEC,
  );
}

export type SectionMove = "previous" | "next" | "chorus";

/** 페달로 갈 구간. 앞쪽에 후렴이 더 없으면 첫 후렴으로 돌아갑니다. 갈 곳이 없으면 null입니다. */
export function findSection(
  sections: readonly Section[],
  position: number,
  move: SectionMove,
): Section | null {
  const now = sectionAt(sections, position);
  if (move === "previous") return sections[Math.max(0, now - 1)] ?? null;
  const later = sections.slice(now + 1);
  if (move === "next") return later[0] ?? null;
  return (
    later.find((section) => section.label === CHORUS) ??
    sections.find((section) => section.label === CHORUS) ??
    null
  );
}
