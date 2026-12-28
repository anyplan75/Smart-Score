// Copyright (c) 2026 anyplan75. All rights reserved.
// 화면에서 고친 일을 저장할 수정 내용(Edits)으로 바꿉니다. 시각은 offset_ms를 뺀 값으로 적습니다.
import type { Edits, NoteEdit, Project, SongFormMarker, StemId, TimeSignature } from "../서버연결/types.ts";

const BEAT_SCALES = [0.25, 0.5, 1, 2, 4];
const [SLOWEST_BPM, FASTEST_BPM] = [20, 400];

export const LARGEST_OFFSET_MS = 5000;

export function moveNotes(
  edits: Edits,
  stemId: StemId,
  moves: ReadonlyMap<number, { semitones: number; seconds: number }>,
): Edits {
  return changeNotes(edits, stemId, [...moves.keys()], (note) => {
    const move = moves.get(note.note_id);
    if (!move) return note;
    return {
      ...note,
      semitones: note.semitones + move.semitones,
      seconds: round(note.seconds + move.seconds),
    };
  });
}

export function deleteNotes(edits: Edits, stemId: StemId, ids: readonly number[]): Edits {
  return changeNotes(edits, stemId, ids, (note) => ({ ...note, deleted: true }));
}

function changeNotes(
  edits: Edits,
  stemId: StemId,
  ids: readonly number[],
  change: (note: NoteEdit) => NoteEdit,
): Edits {
  const chosen = new Set(ids);
  const isChosen = (note: NoteEdit) => note.stem_id === stemId && chosen.has(note.note_id);
  const known = new Map(edits.notes.filter(isChosen).map((note) => [note.note_id, note]));
  const changed = ids.map((id) =>
    change(
      known.get(id) ?? { stem_id: stemId, note_id: id, deleted: false, semitones: 0, seconds: 0 },
    ),
  );
  // 제자리로 돌아온 음은 고치지 않은 것과 같습니다.
  const kept = changed.filter((note) => note.deleted || note.semitones !== 0 || note.seconds !== 0);
  return { ...edits, notes: [...edits.notes.filter((note) => !isChosen(note)), ...kept] };
}

/** 지금 키로 적은 코드 이름을 저장합니다. */
export function renameChord(edits: Edits, index: number, symbol: string): Edits {
  const others = edits.chords.filter((chord) => chord.index !== index);
  return { ...edits, chords: [...others, { index, symbol, transpose: edits.transpose }] };
}

export function changeSections(
  edits: Edits,
  project: Project,
  change: (sections: SongFormMarker[]) => SongFormMarker[],
): Edits {
  const offset = edits.offset_ms / 1000;
  const sections = change(project.song_form)
    .map((section) => ({ ...section, time_sec: round(section.time_sec - offset) }))
    .sort((a, b) => a.time_sec - b.time_sec);
  return { ...edits, song_form: sections };
}

export function setMeter(edits: Edits, meter: TimeSignature): Edits {
  return { ...edits, ...meter, meter_changes: [] };
}

/** seconds에 있는 박부터 박자를 바꿉니다. */
export function setMeterFrom(edits: Edits, seconds: number, meter: TimeSignature): Edits {
  const time_sec = round(seconds - edits.offset_ms / 1000);
  const others = edits.meter_changes.filter((item) => Math.abs(item.time_sec - time_sec) > 0.05);
  return { ...edits, meter_changes: [...others, { ...meter, time_sec }] };
}

/** 두 배(2)나 절반(0.5)으로 잘못 찾은 빠르기를 고칩니다. 더 바꿀 수 없으면 그대로 돌려줍니다. */
export function scaleBeats(edits: Edits, factor: 2 | 0.5): Edits {
  if (edits.bpm !== null) return setBpm(edits, edits.bpm * factor);
  const beat_scale = edits.beat_scale * factor;
  return BEAT_SCALES.includes(beat_scale) ? { ...edits, beat_scale } : edits;
}

/** null이면 원곡에서 찾은 박을 다시 씁니다. */
export function setBpm(edits: Edits, bpm: number | null): Edits {
  if (bpm === null) return { ...edits, bpm, beat_scale: 1 };
  if (!(bpm >= SLOWEST_BPM && bpm <= FASTEST_BPM)) return edits;
  return { ...edits, bpm: Math.round(bpm * 1000) / 1000 };
}

export function setFirstBeat(edits: Edits, seconds: number): Edits {
  return { ...edits, first_beat_sec: Math.max(0, round(seconds - edits.offset_ms / 1000)) };
}

export function setOffset(edits: Edits, milliseconds: number): Edits {
  const limited = Math.min(LARGEST_OFFSET_MS, Math.max(-LARGEST_OFFSET_MS, milliseconds));
  return { ...edits, offset_ms: Math.round(limited) };
}

/** 키는 연주 설정이라 남기고, 고친 내용만 모두 지웁니다. */
export function clearEdits(edits: Edits): Edits {
  return {
    revision: edits.revision,
    transpose: edits.transpose,
    offset_ms: 0,
    numerator: null,
    denominator: null,
    meter_changes: [],
    beat_scale: 1,
    bpm: null,
    first_beat_sec: null,
    notes: [],
    chords: [],
    song_form: null,
  };
}

/** 키 말고는 고친 것이 없는지 */
export function isPristine(edits: Edits): boolean {
  const original = clearEdits(edits);
  return (Object.keys(original) as (keyof Edits)[]).every(
    (name) => JSON.stringify(edits[name]) === JSON.stringify(original[name]),
  );
}

function round(seconds: number): number {
  return Math.round(seconds * 10_000) / 10_000;
}
