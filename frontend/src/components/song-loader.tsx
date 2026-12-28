// Copyright (c) 2026 anyplan75. All rights reserved.
import { useEffect, useState } from "react";
import { MixerEngine } from "@/audio/engine";
import { fetchProject, fetchStem, ServerError } from "@/서버연결/api";
import type { Project, Transcription } from "@/서버연결/types";
import { Mixer } from "./mixer";

type LoadState =
  | { status: "loading"; count: number; total: number }
  | { status: "ready"; project: Project; engine: MixerEngine }
  | { status: "failed"; message: string };

const INITIAL: LoadState = { status: "loading", count: 0, total: 6 };

interface Props {
  songId: string;
  transcription: Transcription;
}

export function SongLoader({ songId, transcription }: Props) {
  const [state, setState] = useState<LoadState>(INITIAL);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const abort = new AbortController();
    let engine: MixerEngine | null = null;

    const load = async () => {
      try {
        const project = await fetchProject(songId, abort.signal);
        const loaded = await MixerEngine.load(
          project.stems.map((stem) => stem.id),
          (stemId) => fetchStem(songId, stemId, abort.signal),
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
        engine = loaded;
        setState({ status: "ready", project, engine });
      } catch (reason) {
        if (abort.signal.aborted) return;
        const message =
          reason instanceof ServerError ? reason.message : "스템을 불러오지 못했습니다.";
        setState({ status: "failed", message });
      }
    };
    void load();

    return () => {
      abort.abort();
      engine?.dispose();
    };
  }, [songId, attempt]);

  if (state.status === "ready") {
    return <Mixer project={state.project} engine={state.engine} transcription={transcription} />;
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
