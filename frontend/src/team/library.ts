// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Part } from "@/stage/messages";
import type { ScoreView, StemId } from "@/서버연결/types";
import type { InstrumentSetup } from "@/설정/device-settings";
import { keepOnly, read, write } from "./database";
import type { StageSong } from "./types";

export class LibraryError extends Error {}

interface Saved<Value> {
  version: string;
  value: Value;
}

/** 곡과 악보를 리더 PC에서 받아 이 기기에 저장합니다. 끊겨도 저장해 둔 것으로 보여 줍니다. */
export class Library {
  private readonly token: string;
  /** 미리 받아 둔 악보. 곡을 바꿀 때 디스크를 다시 읽지 않습니다. */
  private readonly memory = new Map<string, unknown>();

  constructor(token: string) {
    this.token = token;
  }

  /** 미리 불러오기를 끄고 잴 때처럼, 받아 둔 것을 모두 버립니다. */
  forget(): void {
    this.memory.clear();
  }

  song(id: string, version: string): Promise<StageSong> {
    return this.load("songs", id, version, `/stage/songs/${id}`);
  }

  score(song: StageSong, part: Part, setup: InstrumentSetup): Promise<ScoreView> {
    const { capo, tuning } = setup;
    const query = new URLSearchParams({ capo: String(capo), tuning });
    for (const stem of stemsOf(song, part)) query.append("stem", stem);
    const key = `${song.id}/${part}/${capo}/${tuning}`;
    return this.load("scores", key, song.version, `/stage/songs/${song.id}/score?${query}`);
  }

  async sound(id: string, signal: AbortSignal): Promise<Blob> {
    return (await this.request(`/stage/songs/${id}/sound`, signal)).blob();
  }

  /** 이번 합주에 없는 곡은 지웁니다. 필기는 지우지 않습니다. */
  async tidy(songIds: readonly string[]): Promise<void> {
    const wanted = (key: string) => songIds.includes(key.split("/")[0]);
    await Promise.all([keepOnly("songs", wanted), keepOnly("scores", wanted)]);
  }

  private async load<Value>(
    store: "songs" | "scores",
    key: string,
    version: string,
    path: string,
  ): Promise<Value> {
    const held = this.memory.get(`${store}/${key}`) as Saved<Value> | undefined;
    if (held?.version === version) return held.value;
    const saved = await read<Saved<Value>>(store, key).catch(() => undefined);
    if (saved?.version === version) {
      this.memory.set(`${store}/${key}`, saved);
      return saved.value;
    }
    try {
      const value = (await (await this.request(path)).json()) as Value;
      const savedValue = { version, value };
      this.memory.set(`${store}/${key}`, savedValue);
      await write(store, key, savedValue).catch(() => {});
      return value;
    } catch (reason) {
      // 새것을 받지 못하면 예전 악보라도 보여 주는 편이 빈 화면보다 낫습니다.
      if (saved) return saved.value;
      throw reason;
    }
  }

  private async request(path: string, signal?: AbortSignal): Promise<Response> {
    let response: Response;
    try {
      response = await fetch(path, { headers: { "X-Stage-Token": this.token }, signal });
    } catch (reason) {
      if (signal?.aborted) throw reason;
      throw new LibraryError("연결이 끊겨 받지 못했습니다.");
    }
    if (!response.ok) {
      const body: { detail?: unknown } = await response.json().catch(() => ({}));
      throw new LibraryError(typeof body.detail === "string" ? body.detail : "받지 못했습니다.");
    }
    return response;
  }
}

/** 고른 파트의 악기. 그 악기에 음표가 없으면 음표가 있는 첫 악기를 보여 줍니다. */
export function stemsOf(song: StageSong, part: Part): StemId[] {
  const usable = song.parts.filter((item) => item.note_count > 0).map((item) => item.stem_id);
  if (part === "all") return usable;
  return usable.includes(part) ? [part] : usable.slice(0, 1);
}
