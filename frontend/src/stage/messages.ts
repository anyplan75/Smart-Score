// Copyright (c) 2026 anyplan75. All rights reserved.
// 백엔드 app/stage/hub.py와 session.py의 소식과 같아야 합니다.
import type { StemId } from "../서버연결/types.ts";

export type Part = StemId | "all";
/** 리더 PC의 번호 */
export const HOST = 0;

export interface WireLoop {
  start: number;
  end: number;
}

/** 세션 시각이 at일 때 곡의 position이 울립니다. */
export interface Transport {
  song_id: string | null;
  playing: boolean;
  position: number;
  at: number;
  loop: WireLoop | null;
  /** 구간 버튼으로 옮겼을 때의 구간 이름 */
  jump: string | null;
  ready: boolean;
  number: number;
}

export interface Member {
  id: number;
  part: Part;
  connected: boolean;
  practicing: boolean;
}

export interface SongCard {
  title: string;
  duration_sec: number;
  version: string;
  cue_id?: string | null;
}

/** 스마트 큐 허브와의 연결 */
export interface CueHub {
  enabled: boolean;
  address: string;
  state: "off" | "connecting" | "connected" | "lost";
  /** 허브가 박자를 다른 제품에 넘겨주는지. 아직 모르면 null입니다. */
  relaying: boolean | null;
}

/** 곡의 큐 아이디. 리더 PC에만 옵니다. */
export interface SmartCueLog {
  at: string;
  source: "웹소켓" | "HTTP" | "OSC";
  text: string;
  ok: boolean;
}

export interface SmartCueStatus {
  osc_port: number;
  osc_on: boolean;
  osc_error: string | null;
  sockets: number;
  log: SmartCueLog[];
}

export interface SessionInfo {
  type: "session";
  open: boolean;
  /** 리더 PC에만 옵니다. */
  cue?: CueHub;
  /** 리더 PC에만 옵니다. */
  smartcue?: SmartCueStatus;
  setlist: string[];
  songs: Record<string, SongCard>;
  /** 곡 번호 → 큐 아이디. 리더 PC에만 옵니다. */
  cues?: Record<string, string | null>;
}

export interface OpenSession extends SessionInfo {
  open: true;
  you: number;
  leader: number;
  host_connected: boolean;
  transport: Transport;
  members: Member[];
  requests: number[];
  /** 입장 주소. 리더 PC에만 옵니다. */
  addresses?: string[];
}

export type StageSnapshot = (SessionInfo & { open: false }) | OpenSession;

export interface Command {
  action: "play" | "pause" | "seek" | "song";
  position?: number;
  song_id?: string;
  jump?: string | null;
}

export type ServerMessage =
  | StageSnapshot
  | { type: "transport"; transport: Transport }
  | ({ type: "command"; number: number } & Command)
  | { type: "pong"; id: number; at: number }
  | { type: "error"; message: string };

export const CLOSED = {
  /** 세션 값이 틀렸거나 이미 끝난 세션 */
  badToken: 4401,
  /** 다른 창이 자리를 가져감 */
  replaced: 4409,
  ended: 4410,
} as const;
