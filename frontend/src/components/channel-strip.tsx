// Copyright (c) 2026 anyplan75. All rights reserved.
import { type ReactNode, useRef } from "react";
import type { BandEngine } from "@/audio/engine";
import { faderToDb, formatDb, METER_FLOOR_DB, type TrackMix } from "@/audio/mix";
import type { StemId } from "@/서버연결/types";
import { useFrame } from "./use-frame";

// 미터가 떨어지는 속도. 짧은 소리도 눈으로 볼 수 있게 천천히 내립니다.
const METER_FALL_DB_PER_SEC = 26;

interface StripProps {
  id: StemId | "cue";
  name: string;
  color: string;
  engine: BandEngine;
  fader: number;
  onFader: (fader: number) => void;
  children?: ReactNode;
}

/** 볼륨 페이더와 미터가 있는 믹서의 한 줄 */
export function Strip({ id, name, color, engine, fader, onFader, children }: StripProps) {
  const db = faderToDb(fader);
  return (
    <div
      role="group"
      aria-label={name}
      className="flex min-h-0 min-w-0 flex-col items-stretch gap-2 rounded-xl border-t-4 bg-panel p-2"
      style={{ borderColor: color }}
    >
      <div className="flex items-baseline justify-between gap-1 px-1">
        <h2 className="truncate text-lg font-bold">{name}</h2>
        <span className="shrink-0 text-sm tabular-nums text-dim">{formatDb(db)} dB</span>
      </div>
      <div className="flex min-h-0 flex-1 justify-center gap-4">
        <input
          type="range"
          className="fader h-full"
          min={0}
          max={1}
          step={0.005}
          value={fader}
          aria-label={`${name} 볼륨`}
          aria-valuetext={`${formatDb(db)} 데시벨`}
          onChange={(event) => onFader(Number(event.target.value))}
        />
        <LevelMeter id={id} engine={engine} />
      </div>
      {children}
    </div>
  );
}

interface TrackButtonsProps {
  mix: TrackMix;
  /** 미디 연주를 쓸 수 없다면 그 이유 */
  midiProblem: string | null;
  onChange: (change: Partial<TrackMix>) => void;
}

export function TrackButtons({ mix, midiProblem, onChange }: TrackButtonsProps) {
  const midi = mix.source === "midi" && midiProblem === null;
  return (
    <div className="grid grid-cols-2 gap-1.5">
      <Toggle on={!midi} color="bg-ink" onClick={() => onChange({ source: "original" })}>
        원곡 오디오
      </Toggle>
      <Toggle
        on={midi}
        color="bg-play"
        disabled={midiProblem !== null}
        onClick={() => onChange({ source: "midi" })}
      >
        {midiProblem ?? "미디 대타 연주"}
      </Toggle>
      <Toggle on={mix.muted} color="bg-mute" onClick={() => onChange({ muted: !mix.muted })}>
        음소거
      </Toggle>
      <Toggle on={mix.soloed} color="bg-solo" onClick={() => onChange({ soloed: !mix.soloed })}>
        솔로
      </Toggle>
    </div>
  );
}

interface ToggleProps {
  on: boolean;
  color: string;
  disabled?: boolean;
  onClick: () => void;
  children: ReactNode;
}

function Toggle({ on, color, disabled, onClick, children }: ToggleProps) {
  return (
    <button
      type="button"
      aria-pressed={on}
      disabled={disabled}
      onClick={onClick}
      className={`h-14 rounded-lg px-1 text-base leading-tight font-bold break-keep disabled:text-sm disabled:text-dim ${on ? `${color} text-stage` : "bg-raised"}`}
    >
      {children}
    </button>
  );
}

function LevelMeter({ id, engine }: { id: StemId | "cue"; engine: BandEngine }) {
  const covers = useRef<(HTMLDivElement | null)[]>([]);
  const shown = useRef([METER_FLOOR_DB, METER_FLOOR_DB]);

  useFrame((elapsed) => {
    engine.levels(id).forEach((level, channel) => {
      const fallen = shown.current[channel] - METER_FALL_DB_PER_SEC * elapsed;
      const value = Math.max(METER_FLOOR_DB, level, fallen);
      shown.current[channel] = value;
      const cover = covers.current[channel];
      // 색 막대 위의 덮개를 줄여 레벨을 보여 줍니다. 0dBFS에서 덮개가 사라집니다.
      if (cover) cover.style.transform = `scaleY(${Math.max(0, value / METER_FLOOR_DB)})`;
    });
  });

  return (
    <div className="flex gap-1" data-testid={`meter-${id}`} aria-hidden="true">
      {[0, 1].map((channel) => (
        <div
          key={channel}
          className="relative w-3 overflow-hidden rounded-sm bg-[linear-gradient(to_top,#1fa35f_0%,#35d07f_60%,#ffc53d_80%,#ff5a5a_97%)]"
        >
          <div
            ref={(element) => {
              covers.current[channel] = element;
            }}
            className="absolute inset-0 origin-top bg-[#07090c]"
          />
        </div>
      ))}
    </div>
  );
}
