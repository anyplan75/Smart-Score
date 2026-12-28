// Copyright (c) 2026 anyplan75. All rights reserved.
import { useRef, useState } from "react";
import type { BandEngine } from "@/audio/engine";
import type { BeatGrid } from "@/timing/beat-grid";
import type { StageSettings } from "@/설정/device-settings";
import type { StageNotice } from "./score-sheet";
import { useFrame } from "./use-frame";

interface Props {
  grid: BeatGrid;
  engine: BandEngine;
  stage: StageSettings;
  noticeRef: StageNotice;
}

/** 화면 맨 위의 박자 표시등과, 줄이나 구간이 바뀌기 한 마디 전의 카운트 */
export function StageBar({ grid, engine, stage, noticeRef }: Props) {
  const lights = useRef<HTMLOListElement>(null);
  const alert = useRef<HTMLDivElement>(null);
  const name = useRef<HTMLSpanElement>(null);
  const number = useRef<HTMLSpanElement>(null);
  const [count, setCount] = useState(4);

  useFrame(() => {
    const beat = grid.countAt(engine.position());
    if (beat && beat.count !== count) setCount(beat.count);
    for (const [index, light] of [...(lights.current?.children ?? [])].entries()) {
      (light as HTMLElement).dataset.on = String(beat?.position === index + 1);
    }
    if (!alert.current || !name.current || !number.current) return;
    const label = noticeRef.current;
    alert.current.style.opacity = label ? "1" : "0";
    if (!label) return;
    if (name.current.textContent !== label) name.current.textContent = label;
    const text = String(beat?.position ?? "");
    if (number.current.textContent !== text) number.current.textContent = text;
  });

  if (!stage.lights && !stage.notice) return null;
  return (
    <div className="-order-1 flex h-16 shrink-0 gap-2 bg-black p-1">
      {stage.lights && (
        <ol ref={lights} aria-label="박자 표시등" className="flex min-w-0 flex-1 gap-1.5">
          {Array.from({ length: count }, (_, index) => (
            <li
              key={index}
              data-on="false"
              className={`flex flex-1 items-center justify-center rounded-lg bg-raised text-4xl font-extrabold text-dim data-[on=true]:text-black ${index === 0 ? "data-[on=true]:bg-solo" : "data-[on=true]:bg-play"}`}
            >
              {index + 1}
            </li>
          ))}
        </ol>
      )}
      {stage.notice && (
        <div
          ref={alert}
          data-testid="notice"
          className={`flex items-center justify-center gap-4 overflow-hidden rounded-lg bg-solo px-3 text-black opacity-0 will-change-[opacity] ${stage.lights ? "w-72" : "flex-1"}`}
        >
          <span ref={name} className="truncate text-2xl font-extrabold" />
          <span ref={number} className="text-5xl leading-none font-extrabold tabular-nums" />
        </div>
      )}
    </div>
  );
}
