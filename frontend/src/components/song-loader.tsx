// Copyright (c) 2026 anyplan75. All rights reserved.
import { useEffect, useState } from "react";
import { BandEngine } from "@/audio/engine";
import { SongSession } from "@/session/song-session";
import type { StageHost } from "@/stage/host";
import { fetchProject, fetchStem, ServerError } from "@/서버연결/api";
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
  onOpenSong: (id: string) => void;
  transcription: Transcription;
  onOpenList?: () => void;
}

export function SongLoader({ songId, host, onOpenSong, transcription, onOpenList }: Props) {
  const [state, setState] = useState<LoadState>(INITIAL);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const abort = new AbortController();
    let session: SongSession | null = null;

    const load = async () => {
      try {
        const project = await fetchProject(songId, abort.signal);
        const loaded = await BandEngine.load(
          project.stems.map((stem) => stem.id),
          (stemId) => fetchStem(songId, stemId, project.edits.transpose, abort.signal),
          (count) => {
            if (!abort.signal.aborted) {
              setState({ status: "loading", count, total: project.stems.length });
            }
          },
          abort.signal,
        );
        if (abort.signal.aborted) {
          loaded.dispose();
          return;
        }
        session = new SongSession(project, loaded);
        setState({ status: "ready", session });
      } catch (reason) {
        if (abort.signal.aborted) return;
        const message = reason instanceof ServerError ? reason.message : "스템을 불러오지 못했습니다.";
        setState({ status: "failed", message });
      }
    };
    void load();

    return () => {
      abort.abort();
      session?.dispose();
    };
  }, [songId, attempt]);

  if (state.status === "ready") {
    return (
      <Workspace
        session={state.session}
        host={host}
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
      스템 불러오는 중 {state.count}/{state.total}
    </p>
  );
}
