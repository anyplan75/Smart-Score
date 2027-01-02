// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Edits, Project, ScoreView, SongSummary, StemId, TuningName } from "./types";

/** 설치 파일에서는 화면과 서버가 같은 주소를 씁니다. 개발에서는 43000번입니다. */
export function serverUrl(): string {
  if (process.env.NEXT_PUBLIC_SCOREFORGE_SAME_ORIGIN === "1" && typeof window !== "undefined") {
    return window.location.origin;
  }
  return process.env.NEXT_PUBLIC_SCOREFORGE_API ?? "http://127.0.0.1:43000";
}
const RECONNECT_MS = 2000;

/** 화면에 그대로 보여 줄 수 있는 한국어 오류 */
export class ServerError extends Error {}

async function request(path: string, init?: RequestInit): Promise<Response> {
  let response: Response;
  try {
    response = await fetch(`${serverUrl()}${path}`, init);
  } catch (error) {
    if (init?.signal?.aborted) throw error;
    throw new ServerError("서버에 연결할 수 없습니다.");
  }
  if (!response.ok) {
    const body: { detail?: unknown } = await response.json().catch(() => ({}));
    throw new ServerError(
      typeof body.detail === "string" ? body.detail : `서버 오류가 났습니다. (${response.status})`,
    );
  }
  return response;
}

export async function uploadSong(file: File): Promise<Project> {
  const query = new URLSearchParams({ filename: file.name });
  const response = await request(`/api/projects?${query}`, {
    method: "POST",
    headers: { "Content-Type": "application/octet-stream" },
    body: file,
  });
  return response.json();
}

export async function fetchProject(id: string, signal?: AbortSignal): Promise<Project> {
  const response = await request(`/api/projects/${id}`, { signal });
  return response.json();
}

/** 분리한 원곡 소리. 키를 바꾸면 길이는 그대로 두고 음높이만 옮긴 소리를 받습니다. */
export async function fetchStem(
  projectId: string,
  stemId: StemId,
  transpose: number,
  signal: AbortSignal,
): Promise<ArrayBuffer> {
  const response = await request(
    `/api/projects/${projectId}/stems/${stemId}?transpose=${transpose}`,
    {
      signal,
    },
  );
  return response.arrayBuffer();
}

/** 음표를 원곡과 같은 길이로 연주한 소리 */
export async function fetchMidiSound(
  projectId: string,
  stemId: StemId,
  signal: AbortSignal,
): Promise<ArrayBuffer> {
  const response = await request(`/api/projects/${projectId}/midi-sound/${stemId}`, { signal });
  return response.arrayBuffer();
}

export async function fetchVoice(word: string, fast: boolean): Promise<ArrayBuffer> {
  const speed = fast ? "fast" : "normal";
  const response = await request(`/api/voice/${encodeURIComponent(word)}?speed=${speed}`);
  return response.arrayBuffer();
}

export async function fetchScore(
  projectId: string,
  stems: readonly StemId[],
  capo: number,
  tuning: TuningName,
  signal: AbortSignal,
): Promise<ScoreView> {
  const query = new URLSearchParams({ capo: String(capo), tuning });
  for (const stem of stems) query.append("stem", stem);
  const response = await request(`/api/projects/${projectId}/score?${query}`, { signal });
  return response.json();
}

export async function saveEdits(projectId: string, edits: Edits): Promise<Project> {
  const response = await request(`/api/projects/${projectId}/edits`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(edits),
  });
  return response.json();
}

export async function fetchExport(projectId: string, fileId: string): Promise<Blob> {
  const response = await request(`/api/projects/${projectId}/files/${fileId}`);
  return response.blob();
}

/** notes는 음표부터 다시 찾고, files는 고친 내용으로 파일만 다시 만듭니다. */
export async function startTranscription(
  projectId: string,
  task: "notes" | "files",
): Promise<void> {
  await request(`/api/projects/${projectId}/transcription?task=${task}`, { method: "POST" });
}

/** 합주 세션을 엽니다. secure이면 오프라인 새로고침까지 되는 HTTPS 주소도 함께 엽니다. */
export async function openStage(secure: boolean): Promise<void> {
  await request(`/api/stage/open?secure=${secure}`, { method: "POST" });
}

export async function closeStage(): Promise<void> {
  await request("/api/stage/close", { method: "POST" });
}

/** 스마트 큐 허브에 연결하거나 끊습니다. */
export async function chooseCueHub(enabled: boolean, address: string): Promise<void> {
  await request("/api/smart-cue", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ enabled, address }),
  });
}

/** 곡의 큐 아이디를 바꿉니다. 빈 글이면 지웁니다. */
export async function saveCue(songId: string, cueId: string): Promise<void> {
  await request(`/api/projects/${songId}/cue`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ cue_id: cueId }),
  });
}

export async function saveSetlist(songs: readonly string[]): Promise<void> {
  await request("/api/setlist", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ songs }),
  });
}

export interface RuntimeStatus {
  choice: "auto" | "precision" | "compat";
  mode: "precision" | "compat";
  mode_name: string;
  recommended: "precision" | "compat";
  device: string;
  gpu: string | null;
  cores: number;
  ram_gb: number;
  models: { state: string; progress: number; message: string; error: string | null };
}

export interface LicenseCatalog {
  notice: string;
  items: { name: string; source: string; license: string; note: string }[];
}

export async function fetchRuntime(): Promise<RuntimeStatus> {
  return (await request("/api/runtime")).json();
}

export async function saveRuntime(choice: RuntimeStatus["choice"]): Promise<RuntimeStatus> {
  const response = await request("/api/runtime", {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ choice }),
  });
  return response.json();
}

export async function retryModels(): Promise<void> {
  await request("/api/runtime/models", { method: "POST" });
}

export async function fetchLicenses(): Promise<LicenseCatalog> {
  return (await request("/api/licenses")).json();
}

/** 진행률을 실시간으로 받습니다. 연결이 끊기면 다시 연결하고, 연결될 때마다 전체 상태를 받습니다. */
export function watchSongs(
  onSong: (song: SongSummary) => void,
  onConnection: (connected: boolean) => void,
): () => void {
  let socket: WebSocket | null = null;
  let timer: ReturnType<typeof setTimeout> | undefined;
  let closed = false;

  const connect = () => {
    socket = new WebSocket(`${serverUrl().replace(/^http/, "ws")}/ws/progress`);
    socket.onopen = () => onConnection(true);
    socket.onmessage = (event: MessageEvent<string>) => onSong(JSON.parse(event.data));
    socket.onclose = () => {
      if (closed) return;
      onConnection(false);
      timer = setTimeout(connect, RECONNECT_MS);
    };
  };
  connect();

  return () => {
    closed = true;
    clearTimeout(timer);
    socket?.close();
  };
}
