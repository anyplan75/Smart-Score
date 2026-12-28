// Copyright (c) 2026 anyplan75. All rights reserved.
import assert from "node:assert/strict";
import { test } from "node:test";
import type { Layout } from "../score/sheet.ts";
import { memoOf, placeOf, strokeOf, touches } from "./marks.ts";

/** 네 마디를 한 줄에 perLine개씩 그린 악보 */
function layoutOf(perLine: number, barWidth: number, scale: number): Layout {
  const lines = Math.ceil(4 / perLine);
  return {
    scale,
    view: { bars: [0, 1, 2, 3].map((bar) => ({ start_sec: bar * 2, end_sec: bar * 2 + 2 })) },
    systems: Array.from({ length: lines }, (_, line) => ({ from: line * 200, to: line * 200 + 190 })),
    systemOfBar: [0, 1, 2, 3].map((bar) => Math.floor(bar / perLine)),
    bars: [0, 1, 2, 3].map((bar) => ({
      from: (bar % perLine) * barWidth,
      to: ((bar % perLine) + 1) * barWidth,
    })),
  } as unknown as Layout;
}

const WIDE = layoutOf(4, 100, 1);
const NARROW = layoutOf(2, 160, 0.5);

test("줄이 다시 나뉘어도 필기는 같은 마디의 같은 자리에 있다", () => {
  const memo = memoOf(WIDE, { x: 250, y: 60 }, "여기서 작게");
  assert.deepEqual(placeOf(WIDE, memo), { x: 250, y: 60 });
  // 셋째 마디의 한가운데는 좁은 화면에서 둘째 줄 첫 마디의 한가운데입니다.
  assert.deepEqual(placeOf(NARROW, memo), { x: 80, y: 230 });
});

test("선은 모양을 지키고, 닿은 곳만 지워진다", () => {
  const stroke = strokeOf(WIDE, [
    { x: 110, y: 40 },
    { x: 150, y: 40 },
  ]);
  assert.deepEqual(stroke.points, [
    [-20, 0],
    [20, 0],
  ]);
  assert.ok(touches(WIDE, stroke, { x: 130, y: 50 }, 16));
  assert.ok(!touches(WIDE, stroke, { x: 130, y: 70 }, 16));
  assert.ok(!touches(WIDE, stroke, { x: 180, y: 40 }, 16));
});

test("점 하나만 찍거나 줄 사이의 빈 곳에 적어도 저장된다", () => {
  assert.equal(strokeOf(WIDE, [{ x: 10, y: 10 }]).points.length, 1);
  const { x, y } = placeOf(NARROW, memoOf(NARROW, { x: 40, y: 195 }, "쉼"));
  assert.deepEqual([x, Math.round(y)], [40, 195]);
});
