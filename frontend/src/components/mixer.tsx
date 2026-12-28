// Copyright (c) 2026 anyplan75. All rights reserved.
import type { BandEngine } from "@/audio/engine";
import type { Mix, TrackMix } from "@/audio/mix";
import type { Project, StemId, Transcription } from "@/서버연결/types";
import { Strip, TrackButtons } from "./channel-strip";
import { TRACK_COLORS } from "./tracks";

interface Props {
  project: Project;
  engine: BandEngine;
  transcription: Transcription;
  midiReady: ReadonlySet<StemId>;
  mix: Mix;
  onMix: (id: StemId, change: Partial<TrackMix>) => void;
  cueFader: number;
  onCueFader: (fader: number) => void;
}

export function Mixer(props: Props) {
  const { project, engine, transcription, midiReady, mix, onMix, cueFader, onCueFader } = props;
  return (
    <section
      aria-label="믹서"
      className="grid h-[46%] min-h-[330px] shrink-0 grid-cols-7 gap-2 border-t border-line p-2"
    >
      {project.stems.map(({ id, name }) => (
        <Strip
          key={id}
          id={id}
          name={name}
          color={TRACK_COLORS[id]}
          engine={engine}
          fader={mix[id].fader}
          onFader={(fader) => onMix(id, { fader })}
        >
          <TrackButtons
            mix={mix[id]}
            midiProblem={
              midiReady.has(id) ? null : midiProblem(project, transcription, id)
            }
            onChange={(change) => onMix(id, change)}
          />
        </Strip>
      ))}
      <Strip
        id="cue"
        name="클릭·안내"
        color="var(--color-play)"
        engine={engine}
        fader={cueFader}
        onFader={onCueFader}
      />
    </section>
  );
}

function midiProblem(project: Project, transcription: Transcription, id: StemId): string {
  const part = project.performances.find((item) => item.stem_id === id);
  if (part) return part.notes.length > 0 ? "소리 준비 중" : (part.empty_reason ?? "음표 없음");
  if (transcription.status === "failed") return "음표 찾기 실패";
  return transcription.status === "none" ? "음표 없음" : "음표 찾는 중";
}
