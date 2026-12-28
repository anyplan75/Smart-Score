// Copyright (c) 2026 anyplan75. All rights reserved.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chooseFirst, TimePath } from "./pages.ts";

const lines = Array.from({ length: 6 }, (_, index) => ({ from: index * 100, to: index * 100 + 90 }));

test("다음 줄이 화면에 있으면 넘기지 않는다", () => {
  assert.equal(chooseFirst(lines, 300, 0, 0, 1), 0);
  assert.equal(chooseFirst(lines, 300, 0, 2, 2), 0);
});

test("넘길 때 연주 중인 줄을 맨 위에 남긴다", () => {
  assert.equal(chooseFirst(lines, 300, 0, 2, 3), 2);
});

test("두 줄이 함께 들어가지 않으면 연주 중인 줄을 끝까지 남긴다", () => {
  assert.equal(chooseFirst(lines, 95, 0, 0, 1), 0);
  assert.equal(chooseFirst(lines, 95, 0, 1, 1), 1);
  assert.equal(chooseFirst(lines, 200, 0, 1, 3), 1);
});

test("앞이나 뒤로 건너뛰면 그 줄을 보여 준다", () => {
  assert.equal(chooseFirst(lines, 300, 3, 0, 0), 0);
  assert.equal(chooseFirst(lines, 300, 0, 5, 5), 5);
});

test("구간 처음으로 돌아가기 전에는 두 줄이 함께 보일 때만 미리 넘긴다", () => {
  assert.equal(chooseFirst(lines, 200, 2, 2, 1), 1);
  assert.equal(chooseFirst(lines, 200, 4, 4, 0), 4);
});

test("박 사이의 가로 위치는 시간에 비례한다", () => {
  const path = new TimePath([
    [1, 10],
    [2, 30],
    [3, 40],
  ]);
  assert.equal(path.xAt(0), 10);
  assert.equal(path.xAt(1.5), 20);
  assert.equal(path.xAt(9), 40);
});
