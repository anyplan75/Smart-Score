// Copyright (c) 2026 anyplan75. All rights reserved.
// 백엔드 app/schema.py의 project.json 구조와 같아야 합니다.

export const STEM_IDS = ["vocals", "drums", "bass", "guitar", "piano", "other"] as const;
export type StemId = (typeof STEM_IDS)[number];

export interface Processing {
  status: "queued" | "separating" | "analyzing" | "completed" | "failed";
  progress: number;
  message: string;
  error: string | null;
  device: "cuda" | "mps" | "cpu" | null;
  fallback_reason: string | null;
  separation_sec: number | null;
  analysis_sec: number | null;
}

export interface Transcription {
  status: "none" | "queued" | "running" | "completed" | "failed";
  /** notes는 음표부터 찾는 작업, files는 고친 내용으로 파일만 다시 만드는 작업 */
  task: "notes" | "files";
  progress: number;
  message: string;
  error: string | null;
  seconds: number | null;
  /** 파일에 담긴 수정 내용의 번호 */
  revision: number;
}

export interface SongSummary {
  id: string;
  title: string;
  created_at: string;
  duration_sec: number;
  processing: Processing;
  transcription: Transcription;
}

export interface Stem {
  id: StemId;
  name: string;
  path: string;
}

export interface TempoPoint {
  time_sec: number;
  bpm: number;
}

export interface Chord {
  start_sec: number;
  end_sec: number;
  symbol: string;
}

/** 만들지 못한 파일은 path가 null이고 reason에 이유가 있습니다. */
export interface ExportedFile {
  id: string;
  name: string;
  stem_id: StemId | null;
  path: string | null;
  reason: string | null;
}

export interface TimeSignature {
  numerator: number;
  denominator: number;
}

/** 이 시각부터 다음 항목 전까지의 박자 */
export interface MeterPoint extends TimeSignature {
  time_sec: number;
}

export interface Beat {
  time_sec: number;
  /** 마디 안에서 몇 번째 박인지(1이 첫 박) */
  position: number;
}

export interface PerformedNote {
  id: number;
  start_sec: number;
  end_sec: number;
  pitch: number;
  velocity: number;
}

export interface Performance {
  stem_id: StemId;
  notes: PerformedNote[];
  empty_reason: string | null;
}

export interface SongFormMarker {
  id: string;
  cue_id: string | null;
  time_sec: number;
  label: string;
}

export interface NoteEdit {
  stem_id: StemId;
  note_id: number;
  deleted: boolean;
  semitones: number;
  seconds: number;
}

/** 사용자가 고친 내용. 시각은 모두 offset_ms를 더하기 전의 값입니다. */
export interface Edits {
  revision: number;
  transpose: number;
  offset_ms: number;
  numerator: number | null;
  denominator: number | null;
  meter_changes: MeterPoint[];
  beat_scale: number;
  bpm: number | null;
  first_beat_sec: number | null;
  notes: NoteEdit[];
  chords: { index: number; symbol: string; transpose: number }[];
  song_form: SongFormMarker[] | null;
}

export interface Project {
  id: string;
  cue_id: string | null;
  setlist_order: number | null;
  title: string;
  stems: Stem[];
  analysis: {
    bpm: number;
    time_signature: TimeSignature;
    key: { tonic: string; mode: "major" | "minor"; confidence: number };
  } | null;
  tempo_map: TempoPoint[];
  /** 비어 있으면 곡 전체가 analysis.time_signature */
  meters: MeterPoint[];
  beats: Beat[];
  chords: Chord[];
  performances: Performance[];
  song_form: SongFormMarker[];
  edits: Edits;
  transcription: Transcription;
  midi: ExportedFile[];
  scores: (ExportedFile & { format: "gp5" | "musicxml" | "pdf" })[];
}

export type TuningName =
  | "standard"
  | "half_down"
  | "whole_down"
  | "drop_d"
  | "drop_c"
  | "dadgad"
  | "five";

// 아래는 백엔드 app/score_view.py의 악보 데이터입니다.
export interface ScoreNote {
  id: number;
  pitch: number;
  /** 0이 가장 높은 줄. 칠 수 없는 음이면 null */
  string: number | null;
  fret: number | null;
  link: "slide" | "hammer_on" | "pull_off" | null;
  bend: number;
  release: boolean;
  vibrato: boolean;
  palm_mute: boolean;
  ghost: boolean;
}

export interface ScoreSymbol {
  time_sec: number;
  base: number;
  dotted: boolean;
  triplet: boolean;
  notes: ScoreNote[];
  from_previous: boolean;
  into_next: boolean;
  text: string | null;
}

export interface ScoreStaff {
  kind: "staff" | "right" | "left" | "tab" | "drums";
  clef: "treble" | "bass" | "treble8vb" | "bass8vb" | "tab" | "percussion";
  bars: ScoreSymbol[][];
}

export interface ScorePart {
  stem_id: StemId;
  name: string;
  strings: number[];
  capo: number;
  unplayable: number;
  note_count: number;
  staves: ScoreStaff[];
}

export interface ScoreBar extends TimeSignature {
  start_sec: number;
  end_sec: number;
  fifths: number;
  minor: boolean;
}

export interface ScoreView {
  bars: ScoreBar[];
  chords: { bar: number; place: number; time_sec: number; symbol: string }[];
  sections: { id: string; bar: number; label: string }[];
  parts: ScorePart[];
}
