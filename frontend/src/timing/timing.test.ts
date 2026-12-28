// Copyright (c) 2026 anyplan75. All rights reserved.
import assert from "node:assert/strict";
import { test } from "node:test";
import { buildClick, buildGuide } from "../audio/cue-track.ts";
import type { Beat } from "../서버연결/types.ts";
import { BeatGrid } from "./beat-grid.ts";
import { PlaybackClock } from "./clock.ts";
import { planVoiceCues } from "./cues.ts";

const beats = (count: number, period: number, perBar: number): Beat[] =>
  Array.from({ length: count }, (_, index) => ({
    time_sec: 1 + index * period,
    position: (index % perBar) + 1,
  }));
const section = (time_sec: number, label: string) => ({ id: label, cue_id: null, time_sec, label });
const FOUR = { numerator: 4, denominator: 4 };

test("시계는 멈춘 동안 그대로이고, 시작하면 바깥 시계와 함께 흐른다", () => {
  const clock = new PlaybackClock();
  clock.stop(12);
  assert.equal(clock.songAt(500), 12);
  clock.start(100, 12);
  assert.equal(clock.songAt(99.9), 12);
  assert.equal(clock.songAt(103), 15);
});

test("구간을 되풀이하면 끝에서 처음으로 돌아가고, 오래 돌아도 밀리지 않는다", () => {
  const clock = new PlaybackClock();
  clock.start(100, 1, { from: 2, to: 4 });
  assert.equal(clock.songAt(100.5), 1.5);
  assert.equal(clock.songAt(103), 2);
  assert.equal(clock.songAt(104.5), 3.5);
  assert.equal(clock.songAt(103 + 2 * 5000 + 0.25), 2.25);
});

test("되풀이할 때 앞을 보면 구간 처음으로 이어진다", () => {
  const grid = new BeatGrid(beats(12, 0.5, 4), [], FOUR);
  const loop = { from: 1, to: 3 };
  assert.equal(grid.ahead(1.5, 2, loop), 2.5);
  assert.equal(grid.ahead(2.5, 2, loop), 1.5);
});

test("박자가 바뀌면 세는 수도 바뀌고, 첫 박 전에는 세지 않는다", () => {
  const times = Array.from({ length: 7 }, (_, index) => ({
    time_sec: 1 + index / 2,
    position: index < 4 ? index + 1 : index - 3,
  }));
  const grid = new BeatGrid(times, [{ ...FOUR, time_sec: 1 }, { numerator: 3, denominator: 4, time_sec: 3 }], FOUR);
  assert.equal(grid.countAt(0.5), null);
  assert.deepEqual(grid.countAt(2.6), { position: 4, count: 4 });
  assert.deepEqual(grid.countAt(3), { position: 1, count: 3 });
  assert.equal(grid.countAt(4.6), null);
});

test("빠르기가 바뀌는 곡에서도 정한 박 수만큼 앞을 본다", () => {
  const times = [0, 1, 2, 2.5, 3, 3.5];
  const grid = new BeatGrid(
    times.map((time_sec, index) => ({ time_sec, position: (index % 4) + 1 })),
    [],
    FOUR,
  );
  assert.equal(grid.ahead(1, 2), 2.5);
  assert.equal(grid.ahead(1.5, 2), 2.75);
  assert.equal(grid.ahead(3.5, 2), 4.5);
  assert.equal(grid.ahead(-1, 2), 1);
});

test("중간에 박자가 바뀌면 마디 길이도 바뀐다", () => {
  const list: Beat[] = [1, 2, 3, 4, 1, 2, 3, 1, 2, 3].map((position, index) => ({
    time_sec: index,
    position,
  }));
  const meters = [
    { ...FOUR, time_sec: 0 },
    { numerator: 3, denominator: 4, time_sec: 4 },
  ];
  const grid = new BeatGrid(list, meters, FOUR);
  assert.deepEqual(
    grid.bars.map((bar) => [bar.start, bar.end, bar.numerator]),
    [
      [0, 4, 4],
      [4, 7, 3],
      [7, 10, 3],
    ],
  );
  assert.equal(grid.barAt(4), 1);
  assert.equal(grid.barAt(3.99), 0);
});

test("안내는 한 마디 앞에서 시작하고 숫자는 박에 맞는다", () => {
  const grid = new BeatGrid(beats(32, 0.6, 4), [], FOUR);
  const cues = planVoiceCues([section(grid.times[8], "Chorus")], grid, () => 0.5);
  assert.deepEqual(
    cues.map((cue) => cue.word),
    ["Chorus", "2", "3", "4"],
  );
  assert.deepEqual(
    cues.map((cue) => cue.time),
    [4, 5, 6, 7].map((beat) => grid.times[beat]),
  );
  // 이름이 한 박보다 길면 "2"가 시작하기 전에 끝나도록 먼저 시작합니다.
  const long = planVoiceCues([section(grid.times[8], "Chorus")], grid, () => 0.9);
  assert.ok(long[0].time + 0.9 <= long[1].time);
  assert.equal(long[1].time, grid.times[5]);
});

test("3박자는 둘, 셋까지만 세고, 빠른 곡은 빨리 읽은 조각을 쓴다", () => {
  const meter = { numerator: 3, denominator: 4 };
  const grid = new BeatGrid(beats(30, 0.4, 3), [], meter);
  const cues = planVoiceCues([section(grid.times[6], "Verse")], grid, () => 0.3);
  assert.deepEqual(
    cues.map((cue) => [cue.word, cue.fast]),
    [
      ["Verse", true],
      ["2", true],
      ["3", true],
    ],
  );
});

test("한 마디 앞이 없는 첫 구간은 읽지 않는다", () => {
  const grid = new BeatGrid(beats(16, 0.6, 4), [], FOUR);
  assert.deepEqual(planVoiceCues([section(grid.times[0], "Intro")], grid, () => 0.4), []);
});

test("클릭은 박의 표본 위치에서 시작한다", () => {
  const rate = 44_100;
  const grid = new BeatGrid(beats(8, 0.5, 4), [], FOUR);
  const samples = buildClick(grid, 6 * rate, rate);
  for (const time of grid.times) {
    const start = Math.round(time * rate);
    assert.equal(samples[start - 1], 0);
    assert.ok(samples[start] > 0.4);
  }
});

test("다음 말이 시작되면 앞말을 끝낸다", () => {
  const cues = [
    { word: "Chorus", fast: false, time: 0 },
    { word: "2", fast: false, time: 0.1 },
  ];
  const samples = buildGuide(cues, () => new Float32Array(200).fill(0.5), 1000, 1000);
  assert.ok(Math.max(...samples) <= 0.5);
});
