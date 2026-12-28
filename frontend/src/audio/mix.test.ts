// Copyright (c) 2026 anyplan75. All rights reserved.
import assert from "node:assert/strict";
import { test } from "node:test";
import { STEM_IDS } from "../서버연결/types.ts";
import { faderToDb, formatDb, type Mix, trackGains, UNITY_FADER } from "./mix.ts";

const flat = (): Mix =>
  Object.fromEntries(
    STEM_IDS.map((id) => [id, { source: "original", fader: UNITY_FADER, muted: false, soloed: false }]),
  ) as Mix;

test("페이더 기준점은 0dB, 끝은 +6dB와 무음이다", () => {
  assert.equal(faderToDb(UNITY_FADER), 0);
  assert.equal(faderToDb(1), 6);
  assert.equal(faderToDb(0), -Infinity);
  assert.equal(faderToDb(0.04), -60);
});

test("페이더를 올리면 음량이 줄어드는 구간이 없다", () => {
  let previous = -Infinity;
  for (let step = 0; step <= 1000; step++) {
    const db = faderToDb(step / 1000);
    assert.ok(db >= previous);
    previous = db;
  }
});

test("음소거한 트랙만 꺼진다", () => {
  const mix = flat();
  mix.drums.muted = true;
  assert.deepEqual(trackGains(mix), { vocals: 1, drums: 0, bass: 1, guitar: 1, piano: 1, other: 1 });
});

test("솔로는 여러 개를 함께 켤 수 있고 음소거가 우선한다", () => {
  const mix = flat();
  mix.vocals.soloed = true;
  mix.piano.soloed = true;
  mix.piano.muted = true;
  assert.deepEqual(trackGains(mix), { vocals: 1, drums: 0, bass: 0, guitar: 0, piano: 0, other: 0 });
});

test("음량 표기", () => {
  assert.equal(formatDb(-Infinity), "-∞");
  assert.equal(formatDb(-0.01), "0.0");
  assert.equal(formatDb(6), "+6.0");
});
