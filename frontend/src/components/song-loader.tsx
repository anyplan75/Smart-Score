// Copyright (c) 2026 anyplan75. All rights reserved.
import { useEffect, useState } from "react";
import type { SongCache } from "@/session/song-cache";
import type { SongSession } from "@/session/song-session";
import type { StageHost } from "@/stage/host";
import { ServerError } from "@/서버연결/api";
import type { Transcription } from "@/서버연결/types";
import { Workspace } from "./workspace";

type LoadState =
  | { status: "loading"; count: number; total: number }
  | { status: "ready"; session: SongSession }
  | { status: "failed"; message: string };

const INITIAL: LoadState = { status: "loading", count: 0, total: 6 };

interface Props {
  songId: string;
  host: StageHost;
  cache: SongCache;
  onOpenSong: (id: string) => void;
  transcription: Transcription;
  onOpenList?: () => void;
}

export function SongLoader({ songId, host, cache, onOpenSong, transcription, onOpenList }: Props) {
  const ready = cache.peek(songId);
  const [state, setState] = useState<LoadState>(
    ready ? { status: "ready", session: ready.session } : INITIAL,
  );
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    if (cache.peek(songId)) return;
    let closed = false;
    cache
      .prepare(songId)
      .then((item) => {
        if (!closed) setState({ status: "ready", session: item.session });
      })
      .catch((reason) => {
        if (closed) return;
        const message = reason instanceof ServerError ? reason.message : "스템을 불러오지 못했습니다.";
        setState({ status: "failed", message });
      });
    return () => {
      closed = true;
    };
  }, [songId, attempt, cache]);

  if (state.status === "ready") {
    return (
      <Workspace
        session={state.session}
        host={host}
        cache={cache}
        onOpenSong={onOpenSong}
        transcription={transcription}
        onOpenList={onOpenList}
      />
    );
  }
  if (state.status === "failed") {
    return (
      <div role="alert" className="m-auto text-center">
        <p className="text-xl text-mute">{state.message}</p>
        <button
          type="button"
          onClick={() => {
            setState(INITIAL);
            setAttempt((count) => count + 1);
          }}
          className="mt-6 h-14 rounded-xl bg-raised px-8 text-lg font-bold"
        >
          다시 불러오기
        </button>
      </div>
    );
  }
  return (
    <p role="status" className="m-auto text-xl text-dim">
      스템 불러오는 중
    </p>
  );
}
