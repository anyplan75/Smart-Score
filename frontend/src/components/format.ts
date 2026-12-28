// Copyright (c) 2026 anyplan75. All rights reserved.
export function formatTime(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

/** 시작 시각 순서로 정렬된 목록에서 지금 위치에 해당하는 항목의 번호. 없으면 -1 */
export function indexAt<Item>(
  items: readonly Item[],
  startOf: (item: Item) => number,
  seconds: number,
): number {
  let low = 0;
  let high = items.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (startOf(items[middle]) <= seconds) low = middle + 1;
    else high = middle;
  }
  return low - 1;
}
