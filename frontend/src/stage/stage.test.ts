// Copyright (c) 2026 anyplan75. All rights reserved.
import assert from "node:assert/strict";
import { mock, test } from "node:test";
import { BeatGrid } from "../timing/beat-grid.ts";
import { findSection, sectionAt, sectionsOf } from "../timing/sections.ts";
import { Follower } from "./follower.ts";
import type { Transport } from "./messages.ts";
import { SessionClock } from "./session-clock.ts";

const BEATS = Array.from({ length: 64 }, (_, index) => ({
  time_sec: index * 0.5,
  position: (index % 4) + 1,
}));
const GRID = new BeatGrid(BEATS, [], { numerator: 4, denominator: 4 });
const marker = (label: string, bar: number, shift = 0) => ({
  id: `${label}-${bar}`,
  cue_id: null,
  label,
  time_sec: bar * 2 + shift,
});
const SECTIONS = sectionsOf(
  [
    marker("Intro", 0),
    marker("Verse", 2),
    marker("Chorus", 4, 0.3),
    marker("Verse", 6),
    marker("Chorus", 8),
    marker("Outro", 10),
  ],
  GRID,
);

function at(seconds: number, run: () => void): void {
  const now = mock.method(performance, "now", () => seconds * 1000);
  try {
    run();
  } finally {
    now.mock.restore();
  }
}

test("되풀이되는 구간에만 번호가 붙고 절은 늘 V로 시작한다", () => {
  assert.deepEqual(
    SECTIONS.map((section) => section.name),
    ["Intro", "V1", "Chorus 1", "V2", "Chorus 2", "Outro"],
  );
  assert.equal(sectionsOf([marker("Verse", 0)], GRID)[0].name, "V1");
});

test("구간은 언제나 마디의 첫 박에서 시작한다", () => {
  assert.equal(SECTIONS[2].time, 8);
});

test("페달은 이전, 다음, 후렴 구간을 찾는다", () => {
  const name = (position: number, move: "previous" | "next" | "chorus") =>
    findSection(SECTIONS, position, move)?.name ?? null;
  assert.equal(sectionAt(SECTIONS, 9), 2);
  assert.equal(name(9, "previous"), "V1");
  assert.equal(name(0, "previous"), "Intro");
  assert.equal(name(9, "next"), "V2");
  assert.equal(name(8, "next"), "V2");
  assert.equal(name(25, "next"), null);
  assert.equal(name(1, "chorus"), "Chorus 1");
  assert.equal(name(9, "chorus"), "Chorus 2");
  assert.equal(name(25, "chorus"), "Chorus 1");
  assert.equal(findSection([], 0, "chorus"), null);
});

test("가장 빨리 오간 답으로 시계 차이를 잰다", () => {
  const clock = new SessionClock();
  // 서버가 100초 앞서 있고, 가는 길만 막혀 늦은 답은 차이를 잘못 알려 줍니다.
  clock.add(1, 101.05, 1.06);
  clock.add(2, 102.002, 2.004);
  clock.add(3, 103.03, 3.034);
  at(10, () => assert.ok(Math.abs(clock.now() - 110) < 0.0001));
  assert.ok(Math.abs(clock.trip - 0.004) < 1e-9);
});

test("기기가 잠들어 시계가 멈췄으면 새로 맞춘다", () => {
  const clock = new SessionClock();
  clock.add(1, 101.001, 1.002);
  clock.add(2, 132.01, 2.02);
  at(3, () => assert.ok(Math.abs(clock.now() - 133) < 0.0001));
});

test("오래된 측정은 버려서 시계 빠르기의 차이가 쌓이지 않는다", () => {
  const clock = new SessionClock();
  clock.add(0, 100.0005, 0.001);
  clock.add(50, 150.006, 50.004);
  at(60, () => assert.ok(Math.abs(clock.now() - 160.004) < 0.0001));
});

test("팀원은 끊긴 동안에도 흐르고 구간 반복을 따라간다", () => {
  const clock = new SessionClock();
  clock.add(0, 100, 0);
  const follower = new Follower(clock);
  const transport: Transport = {
    song_id: "a",
    playing: true,
    position: 10,
    at: 105,
    loop: null,
    jump: null,
    ready: true,
    number: 1,
  };
  follower.follow(transport);
  at(4, () => assert.equal(follower.position(), 10));
  at(8, () => assert.equal(follower.position(), 13));
  follower.follow({ ...transport, loop: { start: 9, end: 12 } });
  at(8, () => assert.equal(follower.position(), 10));
  follower.follow({ ...transport, playing: false, position: 20 });
  at(30, () => assert.equal(follower.position(), 20));
});

test("리더가 아니면 악보를 눌러도 아무 일이 없다", () => {
  const follower = new Follower(new SessionClock());
  follower.seek(5);
  assert.equal(follower.position(), 0);
  const sent: unknown[] = [];
  follower.command = (command) => sent.push(command);
  follower.seek(5);
  assert.deepEqual(sent, [{ action: "seek", position: 5 }]);
});
