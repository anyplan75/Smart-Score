// Copyright (c) 2026 anyplan75. All rights reserved.
import { type PointerEvent, useEffect, useRef } from "react";
import type { BandEngine } from "@/audio/engine";
import type { Loop } from "@/timing/clock";
import type { Stem, StemId } from "@/서버연결/types";
import { formatTime } from "./format";
import { TRACK_COLORS } from "./tracks";
import { useFrame } from "./use-frame";

const KEY_STEP_SEC = 5;
// 작은 소리도 보이도록 파형 높이를 살짝 키웁니다.
const HEIGHT_CURVE = 0.7;

interface Props {
  stems: Stem[];
  engine: BandEngine;
  gains: Record<StemId, number>;
  /** 되풀이하는 구간 */
  loop: Loop | null;
}

export function Timeline({ stems, engine, gains, loop }: Props) {
  const lanes = useRef<HTMLDivElement>(null);
  const playhead = useRef<HTMLDivElement>(null);
  const dragRatio = useRef<number | null>(null);

  useFrame(() => {
    if (!lanes.current || !playhead.current) return;
    const ratio = dragRatio.current ?? engine.position() / engine.duration;
    playhead.current.style.transform = `translateX(${ratio * lanes.current.clientWidth}px)`;
    const seconds = Math.round(ratio * engine.duration);
    if (lanes.current.ariaValueNow !== String(seconds)) {
      lanes.current.ariaValueNow = String(seconds);
      lanes.current.ariaValueText = formatTime(seconds);
    }
  });

  const ratioAt = (event: PointerEvent<HTMLDivElement>) => {
    const box = event.currentTarget.getBoundingClientRect();
    return Math.min(1, Math.max(0, (event.clientX - box.left) / box.width));
  };

  const loudest = Math.max(1e-6, ...stems.map((stem) => Math.max(...engine.peaks(stem.id))));

  return (
    <section aria-label="파형" className="flex min-h-0 flex-1">
      <ul className="flex w-24 shrink-0 flex-col">
        {stems.map((stem) => (
          <li
            key={stem.id}
            className="flex min-h-0 flex-1 items-center border-b border-line px-3 text-sm font-bold"
            style={{ color: TRACK_COLORS[stem.id] }}
          >
            {stem.name}
          </li>
        ))}
      </ul>
      <div
        ref={lanes}
        role="slider"
        tabIndex={0}
        aria-label="재생 위치"
        aria-valuemin={0}
        aria-valuemax={Math.round(engine.duration)}
        aria-valuenow={0}
        className="relative flex min-w-0 flex-1 touch-none flex-col overflow-hidden"
        onPointerDown={(event) => {
          event.currentTarget.setPointerCapture(event.pointerId);
          dragRatio.current = ratioAt(event);
        }}
        onPointerMove={(event) => {
          if (dragRatio.current !== null) dragRatio.current = ratioAt(event);
        }}
        onPointerUp={() => {
          if (dragRatio.current !== null) engine.seek(dragRatio.current * engine.duration);
          dragRatio.current = null;
        }}
        onPointerCancel={() => {
          dragRatio.current = null;
        }}
        onKeyDown={(event) => {
          if (event.key === "ArrowLeft") engine.seek(engine.position() - KEY_STEP_SEC);
          else if (event.key === "ArrowRight") engine.seek(engine.position() + KEY_STEP_SEC);
        }}
      >
        {stems.map((stem) => (
          <Waveform
            key={stem.id}
            stemId={stem.id}
            peaks={engine.peaks(stem.id)}
            loudest={loudest}
            silent={gains[stem.id] === 0}
          />
        ))}
        {loop && (
          <div
            data-testid="loop-range"
            className="pointer-events-none absolute inset-y-0 border-x-4 border-[#3dbbff] bg-[#3dbbff]/15"
            style={{
              left: `${(loop.from / engine.duration) * 100}%`,
              width: `${((loop.to - loop.from) / engine.duration) * 100}%`,
            }}
          />
        )}
        <div
          ref={playhead}
          data-testid="playhead"
          className="pointer-events-none absolute inset-y-0 left-0 w-0.5 bg-ink"
        />
      </div>
    </section>
  );
}

interface WaveformProps {
  stemId: StemId;
  peaks: Float32Array;
  loudest: number;
  silent: boolean;
}

function Waveform({ stemId, peaks, loudest, silent }: WaveformProps) {
  const canvas = useRef<HTMLCanvasElement>(null);

  useEffect(() => {
    const element = canvas.current;
    const pen = element?.getContext("2d");
    if (!element || !pen) return;

    const draw = () => {
      const width = Math.round(element.clientWidth * devicePixelRatio);
      const height = Math.round(element.clientHeight * devicePixelRatio);
      element.width = width;
      element.height = height;
      pen.fillStyle = TRACK_COLORS[stemId];
      for (let x = 0; x < width; x++) {
        const from = Math.floor((x / width) * peaks.length);
        const to = Math.max(from + 1, Math.floor(((x + 1) / width) * peaks.length));
        let peak = 0;
        for (let bin = from; bin < to; bin++) peak = Math.max(peak, peaks[bin]);
        const bar = Math.max(1, (peak / loudest) ** HEIGHT_CURVE * height * 0.92);
        pen.fillRect(x, (height - bar) / 2, 1, bar);
      }
    };
    const observer = new ResizeObserver(draw);
    observer.observe(element);
    return () => observer.disconnect();
  }, [stemId, peaks, loudest]);

  return (
    <div className="relative min-h-0 flex-1 border-b border-line">
      <canvas
        ref={canvas}
        data-testid={`waveform-${stemId}`}
        className={`absolute inset-0 h-full w-full transition-opacity ${silent ? "opacity-20" : ""}`}
      />
    </div>
  );
}
