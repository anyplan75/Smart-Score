// Copyright (c) 2026 anyplan75. All rights reserved.
import { useEffect, useMemo, useState } from "react";
import type { OpenSession, Part } from "@/stage/messages";
import { type Library, LibraryError, stemsOf } from "@/team/library";
import type { StageSong } from "@/team/types";
import type { ScoreView } from "@/서버연결/types";
import { type InstrumentSetup, STANDARD_SETUP, useDeviceSettings } from "@/설정/device-settings";

const RETRY_MS = 3000;

interface Loaded {
  song: StageSong | null;
  view: ScoreView | null;
  error: string | null;
}

export function setupKeyOf(song: StageSong, part: Part): string {
  const stems = stemsOf(song, part);
  return `${song.id}/${part === "all" ? null : (stems[0] ?? null)}`;
}

/** 지금 곡과 내 파트의 악보. 셋리스트의 다른 곡도 미리 받아 두어 끊겨도 넘어갈 수 있게 합니다. */
export function useTeamSong(library: Library, session: OpenSession | null, part: Part, connected: boolean) {
  const { setups } = useDeviceSettings();
  const [loaded, setLoaded] = useState<Loaded>({ song: null, view: null, error: null });
  const [attempt, setAttempt] = useState(0);
  const id = session?.transport.song_id ?? null;
  const version = id ? session?.songs[id]?.version : undefined;
  // 끊겨도 넘어갈 수 있게 셋리스트의 곡을 미리 받습니다. 주소에 preload=0이 있으면 받지 않습니다.
  const others =
    typeof location !== "undefined" && new URLSearchParams(location.search).get("preload") === "0"
      ? ""
      : (session?.setlist.filter((item) => session.songs[item]).join() ?? "");
  const versions = useMemo(
    () =>
      session
        ? JSON.stringify(Object.entries(session.songs).map(([key, card]) => [key, card.version]))
        : "[]",
    [session],
  );

  useEffect(() => {
    if (!id || version === undefined) return;
    let closed = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const load = async () => {
      try {
        const song = await library.song(id, version);
        const setup: InstrumentSetup = setups[setupKeyOf(song, part)] ?? STANDARD_SETUP;
        const view = stemsOf(song, part).length > 0 ? await library.score(song, part, setup) : null;
        if (!closed) setLoaded({ song, view, error: view ? null : "악보에 적을 음이 없습니다." });
      } catch (reason) {
        if (closed) return;
        const error = reason instanceof LibraryError ? reason.message : "악보를 불러오지 못했습니다.";
        setLoaded((now) => (now.song?.id === id ? now : { song: null, view: null, error }));
        timer = setTimeout(() => setAttempt((count) => count + 1), RETRY_MS);
      }
    };
    void load();
    return () => {
      closed = true;
      clearTimeout(timer);
    };
  }, [library, id, version, part, setups, attempt]);

  useEffect(() => {
    if (!connected || !others) return;
    const known = new Map(JSON.parse(versions) as [string, string][]);
    let closed = false;
    const fetchAhead = async () => {
      await library.tidy([...known.keys()]).catch(() => {});
      for (const [songId, songVersion] of known) {
        if (closed) return;
        try {
          const song = await library.song(songId, songVersion);
          const setup = setups[setupKeyOf(song, part)] ?? STANDARD_SETUP;
          if (stemsOf(song, part).length > 0) await library.score(song, part, setup);
        } catch {
          // 지금 연주하는 곡이 아니므로 다음에 다시 받으면 됩니다.
        }
      }
    };
    void fetchAhead();
    return () => {
      closed = true;
    };
  }, [library, versions, others, part, setups, connected]);

  return loaded;
}
