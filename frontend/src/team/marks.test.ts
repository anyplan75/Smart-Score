// Copyright (c) 2026 anyplan75. All rights reserved.
import assert from "node:assert/strict";
import { test } from "node:test";
import { TimePath } from "../score/pages.ts";
import type { Layout } from "../score/sheet.ts";
import { memoOf, placeOf, strokeOf, touches } from "./marks.ts";

/** 2초짜리 네 마디를 한 줄에 perLine개씩 그린 악보. 마디마다 첫 음과 가운데 음이 있습니다. */
function layoutOf(perLine: number, barWidth: number, scale: number): Layout {
  const lines = Math.ceil(4 / perLine);
  const notes = (line: number) => {
    const times = Array.from({ length: perLine * 2 }, (_, index) => line * perLine * 2 + index);
    const placed = times.map((time, index) => [time, (index * barWidth) / 2 + 10] as [number, number]);
    return [...placed, [(line + 1) * perLine * 2, perLine * barWidth] as [number, number]];
  };
  return {
    scale,
    view: { bars: [0, 1, 2, 3].map((bar) => ({ start_sec: bar * 2, end_sec: bar * 2 + 2 })) },
    systems: Array.from({ length: lines }, (_, line) => ({ from: line * 200, to: line * 200 + 190 })),
    paths: Array.from({ length: lines }, (_, line) => new TimePath(notes(line))),
    systemOfBar: [0, 1, 2, 3].map((bar) => Math.floor(bar / perLine)),
    bars: [0, 1, 2, 3].map((bar) => ({
      from: (bar % perLine) * barWidth,
      to: ((bar % perLine) + 1) * barWidth,
    })),
  } as unknown as Layout;
}

const WIDE = layoutOf(4, 100, 1);
const NARROW = layoutOf(2, 160, 0.5);

test("줄이 다시 나뉘어도 필기는 같은 음표 곁에 있다", () => {
  const memo = memoOf(WIDE, { x: 250, y: 60 }, "여기서 작게");
  assert.deepEqual(placeOf(WIDE, memo), { x: 250, y: 60 });
  // 셋째 마디 가운데 음(260)의 10 왼쪽은, 좁은 화면에서 둘째 줄 첫 마디 가운데 음(90)의 5 왼쪽입니다.
  assert.deepEqual(placeOf(NARROW, memo), { x: 85, y: 230 });
  // 줄 끝에 적은 것도 다음 줄로 넘어가지 않습니다.
  const end = memoOf(NARROW, { x: 318, y: 60 }, "쉼");
  assert.equal(placeOf(WIDE, end).y, 120);
  assert.equal(end.time, 3);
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
