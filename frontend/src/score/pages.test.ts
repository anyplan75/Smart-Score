// Copyright (c) 2026 anyplan75. All rights reserved.
import assert from "node:assert/strict";
import { test } from "node:test";
import { chooseTop, TimePath } from "./pages.ts";

const systems = Array.from({ length: 6 }, (_, index) => ({ top: index * 100, bottom: index * 100 + 90 }));

test("다음 줄이 화면에 있으면 넘기지 않는다", () => {
  assert.equal(chooseTop(systems, 300, 0, 0, 1), 0);
  assert.equal(chooseTop(systems, 300, 0, 2, 2), 0);
});

test("넘길 때 연주 중인 줄을 맨 위에 남긴다", () => {
  assert.equal(chooseTop(systems, 300, 0, 2, 3), 2);
});

test("한 줄만 들어가는 화면은 다음 줄로 넘기고, 되돌아오지 않는다", () => {
  assert.equal(chooseTop(systems, 95, 0, 0, 1), 1);
  assert.equal(chooseTop(systems, 95, 1, 0, 1), 1);
  assert.equal(chooseTop(systems, 95, 1, 1, 1), 1);
});

test("앞이나 뒤로 건너뛰면 그 줄을 보여 준다", () => {
  assert.equal(chooseTop(systems, 300, 3, 0, 0), 0);
  assert.equal(chooseTop(systems, 300, 0, 5, 5), 5);
});

test("박 사이의 가로 위치는 시간에 비례한다", () => {
  const path = new TimePath([[1, 10], [2, 30], [3, 40]]);
  assert.equal(path.xAt(0), 10);
  assert.equal(path.xAt(1.5), 20);
  assert.equal(path.xAt(9), 40);
});
