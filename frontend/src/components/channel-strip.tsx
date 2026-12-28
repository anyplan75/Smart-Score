// Copyright (c) 2026 anyplan75. All rights reserved.
import { useRef } from "react";
import type { MixerEngine } from "@/audio/engine";
import { faderToDb, formatDb, METER_FLOOR_DB, type TrackMix } from "@/audio/mix";
import type { Stem } from "@/서버연결/types";
import { TRACK_COLORS } from "./tracks";
import { useFrame } from "./use-frame";

// 미터가 떨어지는 속도. 짧은 소리도 눈으로 볼 수 있게 천천히 내립니다.
const METER_FALL_DB_PER_SEC = 26;

interface Props {
  stem: Stem;
  engine: MixerEngine;
  mix: TrackMix;
  onChange: (change: Partial<TrackMix>) => void;
}

export function ChannelStrip({ stem, engine, mix, onChange }: Props) {
  const db = faderToDb(mix.fader);
  return (
    <div
      role="group"
      aria-label={stem.name}
      className="flex min-h-0 min-w-0 flex-col items-stretch gap-2 rounded-xl border-t-4 bg-panel p-3"
      style={{ borderColor: TRACK_COLORS[stem.id] }}
    >
      <div className="flex items-baseline justify-between">
        <h2 className="truncate text-lg font-bold">{stem.name}</h2>
        <span className="text-sm tabular-nums text-dim">{formatDb(db)} dB</span>
      </div>
      <div className="flex min-h-0 flex-1 justify-center gap-4">
        <input
          type="range"
          className="fader h-full"
          min={0}
          max={1}
          step={0.005}
          value={mix.fader}
          aria-label={`${stem.name} 볼륨`}
          aria-valuetext={`${formatDb(db)} 데시벨`}
          onChange={(event) => onChange({ fader: Number(event.target.value) })}
        />
        <LevelMeter stem={stem} engine={engine} />
      </div>
      <div className="grid grid-cols-2 gap-2">
        <Toggle
          label="음소거"
          on={mix.muted}
          color="bg-mute"
          onClick={() => onChange({ muted: !mix.muted })}
        />
        <Toggle
          label="솔로"
          on={mix.soloed}
          color="bg-solo"
          onClick={() => onChange({ soloed: !mix.soloed })}
        />
      </div>
    </div>
  );
}

interface ToggleProps {
  label: string;
  on: boolean;
  color: string;
  onClick: () => void;
}

function Toggle({ label, on, color, onClick }: ToggleProps) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={`h-14 rounded-lg text-lg font-bold ${on ? `${color} text-stage` : "bg-raised"}`}
    >
      {label}
    </button>
  );
}

function LevelMeter({ stem, engine }: { stem: Stem; engine: MixerEngine }) {
  const covers = useRef<(HTMLDivElement | null)[]>([]);
  const shown = useRef([METER_FLOOR_DB, METER_FLOOR_DB]);

  useFrame((elapsed) => {
    engine.levels(stem.id).forEach((level, channel) => {
      const fallen = shown.current[channel] - METER_FALL_DB_PER_SEC * elapsed;
      const value = Math.max(METER_FLOOR_DB, level, fallen);
      shown.current[channel] = value;
      const cover = covers.current[channel];
      // 색 막대 위의 덮개를 줄여 레벨을 보여 줍니다. 0dBFS에서 덮개가 사라집니다.
      if (cover) cover.style.transform = `scaleY(${Math.max(0, value / METER_FLOOR_DB)})`;
    });
  });

  return (
    <div className="flex gap-1" data-testid={`meter-${stem.id}`} aria-hidden="true">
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
