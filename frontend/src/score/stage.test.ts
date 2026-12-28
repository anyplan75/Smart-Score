// Copyright (c) 2026 anyplan75. All rights reserved.
import assert from "node:assert/strict";
import { test } from "node:test";
import { barAt, blinkOn, focusOf, loopBars, nextBar, settle } from "./stage.ts";

const bars = Array.from({ length: 6 }, (_, index) => ({ start_sec: index * 2, end_sec: index * 2 + 2 }));

test("되풀이 구간의 끝 시각은 다음 마디에 넣지 않는다", () => {
  assert.equal(barAt(bars, 4), 2);
  assert.deepEqual(loopBars(bars, { from: 2, to: 6 }), { first: 1, last: 2 });
  assert.equal(nextBar(2, 6, { first: 1, last: 2 }), 1);
  assert.equal(nextBar(5, 6, null), null);
  assert.equal(settle(5.999, { from: 2, to: 6 }), 2);
  assert.equal(settle(5.99, { from: 2, to: 6 }), 5.99);
});

test("지금 마디와 다음 두 마디만 또렷하다", () => {
  assert.deepEqual(focusOf(1, 6, null), ["played", "bright", "bright", "bright", "next", "next"]);
});

test("되풀이할 때는 돌아가서 연주할 마디가 또렷하다", () => {
  const levels = focusOf(4, 6, { first: 1, last: 4 });
  assert.deepEqual(levels, ["played", "bright", "bright", "played", "bright", "next"]);
});

test("빠른 곡에서도 1초에 세 번보다 자주 깜빡이지 않는다", () => {
  for (const bpm of [60, 130, 180, 181, 240, 300, 400]) {
    const beatSec = 60 / bpm;
    let turnedOn = 0;
    let before = false;
    for (let ms = 0; ms < 10_000; ms++) {
      const now = blinkOn(ms / 1000 / beatSec, beatSec);
      if (now && !before) turnedOn++;
      before = now;
    }
    assert.ok(turnedOn <= 31, `${bpm} BPM: 10초에 ${turnedOn}번`);
  }
});
