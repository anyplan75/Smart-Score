// Copyright (c) 2026 anyplan75. All rights reserved.
import { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { type MixerEngine, PlaybackError } from "@/audio/engine";
import { type Mix, trackGains, type TrackMix, UNITY_FADER } from "@/audio/mix";
import type { Project, StemId, Transcription } from "@/서버연결/types";
import { ChannelStrip } from "./channel-strip";
import { ExportPanel } from "./export-panel";
import { Notice } from "./notice";
import { Timeline } from "./timeline";
import { TransportBar } from "./transport-bar";

const INITIAL_TRACK: TrackMix = { fader: UNITY_FADER, muted: false, soloed: false };

interface Props {
  project: Project;
  engine: MixerEngine;
  transcription: Transcription;
}

export function Mixer({ project, engine, transcription }: Props) {
  const [mix, setMix] = useState<Mix>(
    () => Object.fromEntries(project.stems.map((stem) => [stem.id, INITIAL_TRACK])) as Mix,
  );
  const [error, setError] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);
  const closeExport = useCallback(() => setExporting(false), []);
  const playing = useSyncExternalStore(engine.subscribe, engine.isPlaying, () => false);
  const gains = trackGains(mix);

  useEffect(() => engine.setGains(trackGains(mix)), [engine, mix]);

  useEffect(() => {
    const toggle = async () => {
      if (engine.isPlaying()) engine.pause();
      else await startPlayback(engine, setError);
    };
    // 스페이스바는 어떤 버튼이 선택돼 있어도 항상 재생·일시정지입니다.
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.code !== "Space") return;
      event.preventDefault();
      if (!event.repeat) void toggle();
    };
    const onKeyUp = (event: KeyboardEvent) => {
      if (event.code === "Space") event.preventDefault();
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, [engine]);

  const update = (id: StemId, change: Partial<TrackMix>) =>
    setMix((current) => ({ ...current, [id]: { ...current[id], ...change } }));

  return (
    <>
      {error && <Notice onClose={() => setError(null)}>{error}</Notice>}
      <TransportBar
        project={project}
        engine={engine}
        playing={playing}
        onPlay={() => void startPlayback(engine, setError)}
        exporting={exporting}
        onExport={() => setExporting((open) => !open)}
      />
      <div className="relative flex min-h-0 flex-1 flex-col">
        <Timeline stems={project.stems} engine={engine} gains={gains} />
        <section
          aria-label="믹서"
          className="grid h-[43%] min-h-[300px] shrink-0 grid-cols-6 gap-2 border-t border-line p-3"
        >
          {project.stems.map((stem) => (
            <ChannelStrip
              key={stem.id}
              stem={stem}
              engine={engine}
              mix={mix[stem.id]}
              onChange={(change) => update(stem.id, change)}
            />
          ))}
        </section>
        {exporting && (
          <ExportPanel songId={project.id} transcription={transcription} onClose={closeExport} />
        )}
      </div>
    </>
  );
}

async function startPlayback(engine: MixerEngine, onError: (message: string | null) => void) {
  try {
    onError(null);
    await engine.play();
  } catch (reason) {
    onError(reason instanceof PlaybackError ? reason.message : "재생을 시작하지 못했습니다.");
  }
}
