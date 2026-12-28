// Copyright (c) 2026 anyplan75. All rights reserved.
import { useRef } from "react";
import type { BandEngine } from "@/audio/engine";
import type { BeatGrid } from "@/timing/beat-grid";
import type { Project } from "@/서버연결/types";
import { formatTime, indexAt } from "./format";
import { useFrame } from "./use-frame";

interface Props {
  project: Project;
  grid: BeatGrid;
  engine: BandEngine;
  playing: boolean;
  /** 다른 기기가 리더여서 여기서는 재생을 바꿀 수 없습니다. */
  locked: boolean;
  onPlay: () => void;
  exporting: boolean;
  onExport: () => void;
  /** 악보를 크게 보는 중이면 원래 크기로 되돌립니다. */
  onShrink?: () => void;
}

const MODES = { major: "장조", minor: "단조" };

export function TransportBar(props: Props) {
  const { project, grid, engine, playing, locked, onPlay, exporting, onExport, onShrink } = props;
  const time = useRef<HTMLSpanElement>(null);
  const bpm = useRef<HTMLSpanElement>(null);
  const meter = useRef<HTMLSpanElement>(null);
  const chord = useRef<HTMLSpanElement>(null);
  const nextChord = useRef<HTMLSpanElement>(null);
  const { analysis, tempo_map: tempoMap, chords } = project;

  useFrame(() => {
    const position = engine.position();
    const tempo =
      tempoMap[
        Math.max(
          0,
          indexAt(tempoMap, (point) => point.time_sec, position),
        )
      ];
    const chordIndex = indexAt(chords, (item) => item.start_sec, position);
    setText(time.current, formatTime(position));
    setText(bpm.current, tempo ? tempo.bpm.toFixed(1) : "-");
    const { numerator, denominator } = grid.meterAt(position);
    setText(meter.current, `${numerator}/${denominator}`);
    setText(chord.current, chords[chordIndex]?.symbol ?? "-");
    setText(nextChord.current, chords[chordIndex + 1]?.symbol ?? "-");
  });

  return (
    <header className="flex shrink-0 items-center gap-3 border-b border-line bg-panel px-4 py-3">
      <button
        type="button"
        disabled={locked}
        onClick={() => engine.seek(0)}
        className="disabled:opacity-40 h-16 shrink-0 rounded-xl bg-raised px-5 text-lg font-bold"
      >
        처음으로
      </button>
      <button
        type="button"
        disabled={locked}
        onClick={() => (playing ? engine.pause() : onPlay())}
        className={`disabled:opacity-40 h-16 w-28 shrink-0 rounded-xl xl:w-36 text-xl font-extrabold text-stage ${playing ? "bg-solo" : "bg-play"}`}
      >
        {playing ? "일시정지" : "재생"}
      </button>
      <div className="min-w-0 flex-1 xl:px-3">
        <h1 data-testid="song-title" className="truncate text-lg font-bold">
          {project.title}
        </h1>
        <p className="text-2xl font-bold whitespace-nowrap tabular-nums">
          <span ref={time} data-testid="time">
            0:00
          </span>
          <span className="text-dim"> / {formatTime(engine.duration)}</span>
        </p>
      </div>
      <dl className="flex items-stretch gap-2 text-center">
        <Readout label="BPM" width="w-20 xl:w-24">
          <span ref={bpm}>-</span>
        </Readout>
        <Readout label="박자" width="w-16 xl:w-20">
          <span ref={meter}>-</span>
        </Readout>
        <Readout label="조성" width="w-24 xl:w-28">
          {analysis ? `${analysis.key.tonic} ${MODES[analysis.key.mode]}` : "-"}
        </Readout>
        <Readout label="코드" width="w-20 xl:w-24" accent>
          <span ref={chord} data-testid="chord">
            -
          </span>
        </Readout>
        <Readout label="다음 코드" width="w-20 xl:w-24">
          <span ref={nextChord} className="text-dim">
            -
          </span>
        </Readout>
      </dl>
      <button
        type="button"
        aria-pressed={onShrink ? undefined : exporting}
        onClick={onShrink ?? onExport}
        className="h-16 shrink-0 rounded-xl bg-raised px-5 text-lg font-bold aria-pressed:bg-ink aria-pressed:text-stage"
      >
        {onShrink ? "작게" : "내보내기"}
      </button>
    </header>
  );
}

function setText(element: HTMLElement | null, text: string): void {
  if (element && element.textContent !== text) element.textContent = text;
}

interface ReadoutProps {
  label: string;
  width: string;
  accent?: boolean;
  children: React.ReactNode;
}

function Readout({ label, width, accent, children }: ReadoutProps) {
  return (
    <div className={`${width} rounded-lg bg-stage px-1 py-2`}>
      <dt className="text-sm text-dim">{label}</dt>
      <dd
        className={`whitespace-nowrap text-xl leading-8 font-bold tabular-nums xl:text-2xl ${accent ? "text-play" : ""}`}
      >
        {children}
      </dd>
    </div>
  );
}
