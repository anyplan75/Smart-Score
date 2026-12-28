// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Member, Part } from "./messages.ts";

export const PART_NAMES: Record<Part, string> = {
  vocals: "보컬",
  guitar: "기타",
  bass: "베이스",
  piano: "건반",
  drums: "드럼",
  other: "그 외",
  all: "통합 총보",
};

export function memberName({ id, part }: Member): string {
  return `${id}번 ${PART_NAMES[part]}`;
}

/** 셋리스트에서 지금 곡의 앞뒤 곡. 없으면 null입니다. */
export function neighbor(setlist: readonly string[], songId: string | null, step: 1 | -1): string | null {
  const index = songId === null ? -1 : setlist.indexOf(songId);
  if (index < 0) return step === 1 ? (setlist[0] ?? null) : null;
  return setlist[index + step] ?? null;
}
