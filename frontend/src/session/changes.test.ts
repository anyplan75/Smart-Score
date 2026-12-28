// Copyright (c) 2026 anyplan75. All rights reserved.
import assert from "node:assert/strict";
import { test } from "node:test";
import type { Edits, Project } from "../서버연결/types.ts";
import * as changes from "./changes.ts";

const empty = changes.clearEdits({ revision: 3, transpose: 2 } as Edits);

test("음을 옮겼다가 되돌리면 고친 기록이 남지 않는다", () => {
  const there = changes.moveNotes(empty, "guitar", new Map([[7, { semitones: 2, seconds: 0.01 }]]));
  assert.deepEqual(there.notes, [
    { stem_id: "guitar", note_id: 7, deleted: false, semitones: 2, seconds: 0.01 },
  ]);
  const back = changes.moveNotes(there, "guitar", new Map([[7, { semitones: -2, seconds: -0.01 }]]));
  assert.deepEqual(back.notes, []);
});

test("같은 번호라도 다른 악기의 음은 건드리지 않는다", () => {
  const first = changes.deleteNotes(empty, "guitar", [1]);
  const both = changes.deleteNotes(first, "bass", [1]);
  assert.equal(both.notes.length, 2);
});

test("코드에는 적을 때의 키를 함께 남긴다", () => {
  const edits = changes.renameChord(changes.renameChord(empty, 4, "G"), 4, "Gm7");
  assert.deepEqual(edits.chords, [{ index: 4, symbol: "Gm7", transpose: 2 }]);
});

test("구간의 시각은 전체 위치를 뺀 값으로 적는다", () => {
  const project = { song_form: [{ id: "a", cue_id: null, time_sec: 5.1, label: "Verse" }] };
  const edits = changes.changeSections(
    { ...empty, offset_ms: 100 },
    project as unknown as Project,
    (sections) => [...sections, { id: "b", cue_id: null, time_sec: 2.1, label: "Intro" }],
  );
  assert.deepEqual(
    edits.song_form?.map((section) => [section.label, section.time_sec]),
    [
      ["Intro", 2],
      ["Verse", 5],
    ],
  );
});

test("두 배와 절반은 서로 되돌리고, 끝에서는 멈춘다", () => {
  assert.equal(changes.scaleBeats(changes.scaleBeats(empty, 2), 0.5).beat_scale, 1);
  const fastest = changes.scaleBeats(changes.scaleBeats(empty, 2), 2);
  assert.equal(changes.scaleBeats(fastest, 2), fastest);
  assert.equal(changes.scaleBeats({ ...empty, bpm: 90 }, 2).bpm, 180);
  assert.equal(changes.setBpm(empty, Number.NaN), empty);
});

test("키는 두고 나머지만 원래대로 돌린다", () => {
  const edited = changes.setMeter(changes.setOffset(empty, 99999), { numerator: 3, denominator: 4 });
  assert.equal(edited.offset_ms, 5000);
  assert.deepEqual(changes.clearEdits(edited), empty);
});
