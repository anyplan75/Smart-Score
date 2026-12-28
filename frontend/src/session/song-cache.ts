// Copyright (c) 2026 anyplan75. All rights reserved.
import { BandEngine } from "@/audio/engine";
import { fetchProject, fetchScore, fetchStem } from "@/서버연결/api";
import type { Project, ScoreView } from "@/서버연결/types";
import { SongSession } from "./song-session";

interface Ready {
  project: Project;
  session: SongSession;
  /** 기타 악보. 악보 화면을 열었을 때 바로 그립니다. */
  score: ScoreView | null;
}

/**
 * 다음에 열 곡의 소리와 악보를 미리 받아 둡니다.
 * 스마트큐 신호가 오면 다시 받지 않고 바로 바꿉니다.
 */
export class SongCache {
  private readonly ready = new Map<string, Ready>();
  private readonly loading = new Map<string, Promise<Ready>>();

  /** 이미 준비됐으면 바로 돌려줍니다. */
  peek(songId: string): Ready | null {
    return this.ready.get(songId) ?? null;
  }

  scoreOf(songId: string): ScoreView | null {
    return this.ready.get(songId)?.score ?? null;
  }

  prepare(songId: string): Promise<Ready> {
    const have = this.ready.get(songId);
    if (have) return Promise.resolve(have);
    const pending = this.loading.get(songId);
    if (pending) return pending;
    const work = this.load(songId).then((ready) => {
      this.ready.set(songId, ready);
      this.loading.delete(songId);
      return ready;
    });
    this.loading.set(songId, work);
    work.catch(() => this.loading.delete(songId));
    return work;
  }

  /** 지금 곡과 다음 곡만 남기고 나머지는 버립니다. */
  keep(songIds: readonly (string | null)[]): void {
    const wanted = new Set(songIds.filter((id): id is string => id !== null));
    for (const [id, ready] of this.ready) {
      if (wanted.has(id)) continue;
      ready.session.dispose();
      this.ready.delete(id);
    }
  }

  private async load(songId: string): Promise<Ready> {
    const abort = new AbortController();
    const project = await fetchProject(songId, abort.signal);
    const engine = await BandEngine.load(
      project.stems.map((stem) => stem.id),
      (stemId) => fetchStem(songId, stemId, project.edits.transpose, abort.signal),
      () => {},
      abort.signal,
    );
    const session = new SongSession(project, engine);
    // 미디 소리가 준비될 때까지 기다립니다. 신호가 왔을 때 미디도 바로 나게 하려는 것입니다.
    await waitMidi(session);
    let score: ScoreView | null = null;
    const guitar = project.performances.find((item) => item.stem_id === "guitar" && item.notes.length > 0);
    if (guitar) {
      score = await fetchScore(songId, ["guitar"], 0, "standard", abort.signal).catch(() => null);
    }
    return { project, session, score };
  }
}

function waitMidi(session: SongSession): Promise<void> {
  return new Promise((resolve) => {
    const started = Date.now();
    const check = () => {
      const { project, midiReady } = session.snapshot();
      const needed = project.stems.filter((stem) =>
        project.performances.some((item) => item.stem_id === stem.id && item.notes.length > 0),
      );
      if (needed.every((stem) => midiReady.has(stem.id)) || Date.now() - started > 20_000) {
        resolve();
        return;
      }
      setTimeout(check, 40);
    };
    check();
  });
}
