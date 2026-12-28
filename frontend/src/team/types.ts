// Copyright (c) 2026 anyplan75. All rights reserved.
import type { SongCard } from "@/stage/messages";
import type { Beat, MeterPoint, SongFormMarker, StemId, TempoPoint, TimeSignature } from "@/서버연결/types";

export interface StagePart {
  stem_id: StemId;
  name: string;
  note_count: number;
  empty_reason: string | null;
}

/** 백엔드 app/stage/songs.py의 StageSong과 같아야 합니다. */
export interface StageSong extends SongCard {
  id: string;
  bpm: number;
  time_signature: TimeSignature;
  tempo_map: TempoPoint[];
  meters: MeterPoint[];
  beats: Beat[];
  song_form: SongFormMarker[];
  parts: StagePart[];
}
