// Copyright (c) 2026 anyplan75. All rights reserved.
import assert from "node:assert/strict";
import { test } from "node:test";
import { actionOf, assign, DEFAULT_PEDAL, inputName, inputOfKey, inputOfMidi, remove } from "./pedal.ts";

test("넘김 페달의 화살표와 PageUp/PageDown은 처음부터 구간을 옮긴다", () => {
  assert.equal(actionOf(DEFAULT_PEDAL, "key:PageDown"), "next");
  assert.equal(actionOf(DEFAULT_PEDAL, "key:ArrowLeft"), "previous");
  assert.equal(actionOf(DEFAULT_PEDAL, "key:a"), null);
});

test("한 신호를 다른 동작에 맡기면 앞의 동작에서 빠진다", () => {
  const map = assign(DEFAULT_PEDAL, "chorus", "key:PageDown");
  assert.equal(actionOf(map, "key:PageDown"), "chorus");
  assert.deepEqual(map.next, ["key:ArrowRight"]);
  assert.deepEqual(assign(map, "chorus", "key:PageDown").chorus, ["key:PageDown"]);
  assert.equal(actionOf(remove(map, "key:PageDown"), "key:PageDown"), null);
});

test("MIDI는 밟는 신호만 받는다", () => {
  assert.equal(inputOfMidi([0xb0, 64, 127]), "midi:cc:0:64");
  assert.equal(inputOfMidi([0xb0, 64, 0]), null);
  assert.equal(inputOfMidi([0x93, 60, 90]), "midi:note:3:60");
  assert.equal(inputOfMidi([0x93, 60, 0]), null);
  assert.equal(inputOfMidi([0x83, 60, 10]), null);
  assert.equal(inputOfMidi([0xc1, 5]), "midi:pc:1:5");
  assert.equal(inputOfMidi([0xf8]), null);
});

test("화면 조작에 필요한 글쇠는 맡길 수 없고, 이름은 한국어로 보인다", () => {
  assert.equal(inputOfKey("Escape"), null);
  assert.equal(inputOfKey("Shift"), null);
  assert.equal(inputName("key: "), "스페이스");
  assert.equal(inputName("midi:cc:0:64"), "MIDI 컨트롤 64 · 채널 1");
});
