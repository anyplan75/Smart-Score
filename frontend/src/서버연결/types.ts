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

export interface SongSummary {
  id: string;
  title: string;
  created_at: string;
  duration_sec: number;
  processing: Processing;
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

export interface Project {
  id: string;
  title: string;
  stems: Stem[];
  analysis: {
    bpm: number;
    time_signature: { numerator: number; denominator: number };
    key: { tonic: string; mode: "major" | "minor"; confidence: number };
  } | null;
  tempo_map: TempoPoint[];
  chords: Chord[];
}
