// Copyright (c) 2026 anyplan75. All rights reserved.
import { type PointerEvent, useEffect, useMemo, useRef, useState } from "react";
import type { BandEngine } from "@/audio/engine";
import type { BeatGrid } from "@/timing/beat-grid";
import type { PerformedNote, Project, StemId } from "@/서버연결/types";
import { TRACK_COLORS } from "./tracks";
import { useFrame } from "./use-frame";

const LABEL_WIDTH = 104;
const SMALLEST_ROW = 14;
// 손가락으로도 짧은 음을 고를 수 있게 넓힌 폭(픽셀)
const TOUCH_MARGIN = 6;
const DRAG_START = 4;
const NAMES = ["C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B"];
/** 위에서 아래로 놓는 드럼 줄. 번호는 백엔드 app/drum_map.py와 같아야 합니다. */
const DRUM_ROWS: readonly (readonly [pitch: number, name: string])[] = [
  [49, "크래시"],
  [51, "라이드"],
  [46, "오픈 하이햇"],
  [42, "클로즈 하이햇"],
  [50, "하이 탐"],
  [47, "미들 하이 탐"],
  [45, "미들 로우 탐"],
  [41, "로우 탐"],
  [38, "스네어"],
  [36, "킥"],
];

export type NoteMoves = Map<number, { semitones: number; seconds: number }>;
export type Selected =
  | { kind: "none" }
  | { kind: "notes"; ids: ReadonlySet<number> }
  | { kind: "chord"; index: number }
  | { kind: "section"; id: string };

interface Drag {
  kind: "notes" | "box" | "scroll";
  startX: number;
  startY: number;
  x: number;
  y: number;
  moved: boolean;
  /** 누르기 전에 골라 둔 음 */
  before: ReadonlySet<number>;
  scroll: [left: number, top: number];
}

interface Props {
  project: Project;
  stem: StemId;
  grid: BeatGrid;
  engine: BandEngine;
  /** 1초의 폭(픽셀) */
  zoom: number;
  selected: Selected;
  onSelect: (selected: Selected) => void;
  /** 저장이 끝나면 풀리는 약속을 돌려줍니다. */
  onMove: (moves: NoteMoves) => Promise<void>;
}

export function PianoRoll(props: Props) {
  const { project, stem, grid, engine, zoom, selected, onSelect, onMove } = props;
  const scroller = useRef<HTMLDivElement>(null);
  const canvas = useRef<HTMLCanvasElement>(null);
  const lanes = useRef<HTMLDivElement>(null);
  const playhead = useRef<HTMLDivElement>(null);
  const wasVisible = useRef(true);
  const [drag, setDrag] = useState<Drag | null>(null);
  const [size, setSize] = useState({ width: 0, height: 0 });
  const [scroll, setScroll] = useState({ left: 0, top: 0 });

  const notes = useMemo(
    () => project.performances.find((part) => part.stem_id === stem)?.notes ?? [],
    [project, stem],
  );
  const rows = useMemo(() => rowsFor(stem, notes), [stem, notes]);
  const rowHeight = Math.max(SMALLEST_ROW, size.height / rows.length);
  const chosen = useMemo(
    () => (selected.kind === "notes" ? selected.ids : new Set<number>()),
    [selected],
  );
  const width = engine.duration * zoom;
  // 첫 박 앞에 남은 박이 있으면 악보처럼 그 마디를 1번으로 셉니다.
  const firstNumber = grid.positions[0] === 1 ? 1 : 2;

  useEffect(() => {
    const element = scroller.current;
    if (!element) return;
    const observer = new ResizeObserver(() =>
      setSize({ width: element.clientWidth, height: element.clientHeight }),
    );
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  // 처음 열면 음이 가장 많은 높이를 보여 줍니다.
  useEffect(() => {
    const element = scroller.current;
    if (!element || notes.length === 0) return;
    const middle = notes.map((note) => note.pitch).sort((a, b) => a - b)[notes.length >> 1];
    const row = rows.findIndex((item) => item.pitch === middle);
    element.scrollTop = (row + 0.5) * SMALLEST_ROW - element.clientHeight / 2;
    // eslint-disable-next-line react-hooks/exhaustive-deps -- 고칠 때마다 화면이 움직이면 안 됩니다.
  }, []);

  // 크기를 바꾸면 재생 위치가 화면 가운데에 남게 합니다.
  useEffect(() => {
    const element = scroller.current;
    if (element) element.scrollLeft = engine.position() * zoom - element.clientWidth / 2;
  }, [engine, zoom]);

  const shift = drag?.kind === "notes" ? shiftOf(drag, zoom, rowHeight) : null;

  useEffect(() => {
    const pen = preparePen(canvas.current, size);
    if (!pen) return;
    draw(pen, {
      size,
      scroll,
      zoom,
      rows,
      rowHeight,
      grid,
      notes,
      chosen,
      shift,
      color: TRACK_COLORS[stem],
      box: drag?.kind === "box" ? drag : null,
    });
  }, [size, scroll, zoom, rows, rowHeight, grid, notes, chosen, shift, stem, drag]);

  useFrame(() => {
    const element = scroller.current;
    if (!element || !playhead.current) return;
    const x = engine.position() * zoom - element.scrollLeft;
    const visible = x >= 0 && x <= element.clientWidth;
    playhead.current.style.transform = `translateX(${x}px)`;
    playhead.current.style.visibility = visible ? "visible" : "hidden";
    // 재생을 따라 넘기되, 사용자가 다른 곳을 보고 있으면 그대로 둡니다.
    if (engine.isPlaying() && !drag && wasVisible.current && x > element.clientWidth * 0.85) {
      element.scrollLeft += x - element.clientWidth * 0.15;
    }
    wasVisible.current = visible;
  });

  const noteAt = (x: number, y: number): PerformedNote | undefined => {
    const row = Math.floor((y + scroll.top) / rowHeight);
    const pitch = rows[row]?.pitch;
    const time = (x + scroll.left) / zoom;
    const margin = TOUCH_MARGIN / zoom;
    return notes.findLast(
      (note) =>
        note.pitch === pitch && time >= note.start_sec - margin && time <= note.end_sec + margin,
    );
  };

  const onPointerDown = (event: PointerEvent<HTMLCanvasElement>) => {
    if (event.button !== 0 || drag) return;
    event.currentTarget.setPointerCapture(event.pointerId);
    const [x, y] = pointIn(event);
    const note = noteAt(x, y);
    const start = { startX: x, startY: y, x, y, moved: false, before: chosen };
    const place: Drag["scroll"] = [scroll.left, scroll.top];
    if (note) {
      const ids = new Set(event.shiftKey || chosen.has(note.id) ? chosen : []);
      if (event.shiftKey && ids.has(note.id)) ids.delete(note.id);
      else ids.add(note.id);
      onSelect(ids.size > 0 ? { kind: "notes", ids } : { kind: "none" });
      setDrag({ ...start, kind: "notes", scroll: place });
    } else {
      // 손가락으로 빈 곳을 끌면 화면을 움직이고, 마우스로 끌면 여러 음을 고릅니다.
      const kind = event.pointerType === "touch" ? "scroll" : "box";
      setDrag({ ...start, kind, before: event.shiftKey ? chosen : new Set(), scroll: place });
    }
  };

  const onPointerMove = (event: PointerEvent<HTMLCanvasElement>) => {
    if (!drag || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
    const [x, y] = pointIn(event);
    const moved =
      drag.moved || Math.hypot(x - drag.startX, y - drag.startY) >= DRAG_START;
    if (!moved) return;
    const next = { ...drag, x, y, moved };
    setDrag(next);
    if (drag.kind === "scroll" && scroller.current) {
      scroller.current.scrollLeft = drag.scroll[0] - (x - drag.startX);
      scroller.current.scrollTop = drag.scroll[1] - (y - drag.startY);
    }
    if (drag.kind === "box") {
      const ids = new Set([...drag.before, ...notesInBox(next)]);
      onSelect(ids.size > 0 ? { kind: "notes", ids } : { kind: "none" });
    }
  };

  const onPointerUp = async (event: PointerEvent<HTMLCanvasElement>) => {
    if (!drag || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
    event.currentTarget.releasePointerCapture(event.pointerId);
    if (!drag.moved) {
      if (drag.kind !== "notes") onSelect({ kind: "none" });
      setDrag(null);
      return;
    }
    if (drag.kind === "notes" && shift) {
      const moves = movesFor(notes, chosen, rows, shift);
      // 저장이 끝날 때까지 옮긴 자리에 그대로 보여 줍니다.
      if (moves.size > 0) await onMove(moves);
    }
    setDrag(null);
  };

  const notesInBox = (box: Drag): number[] => {
    const [left, right] = [box.startX, box.x].sort((a, b) => a - b);
    const [upper, lower] = [box.startY, box.y].sort((a, b) => a - b);
    const from = (left + scroll.left) / zoom;
    const to = (right + scroll.left) / zoom;
    const first = Math.floor((upper + scroll.top) / rowHeight);
    const last = Math.floor((lower + scroll.top) / rowHeight);
    const pitches = new Set(rows.slice(Math.max(0, first), last + 1).map((row) => row.pitch));
    return notes
      .filter((note) => pitches.has(note.pitch) && note.end_sec >= from && note.start_sec <= to)
      .map((note) => note.id);
  };

  const seekTo = (event: PointerEvent<HTMLDivElement>) => {
    if (event.target !== event.currentTarget) return;
    const box = event.currentTarget.getBoundingClientRect();
    engine.seek((event.clientX - box.left) / zoom);
  };

  return (
    <div className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 border-b border-line">
        <div
          className="flex shrink-0 flex-col justify-around bg-panel px-3 text-sm font-bold text-dim"
          style={{ width: LABEL_WIDTH }}
        >
          <span>구간</span>
          <span>코드</span>
        </div>
        <div className="relative h-24 min-w-0 flex-1 overflow-hidden">
          <div ref={lanes} className="absolute inset-y-0 left-0" style={{ width }}>
            <div
              data-testid="ruler"
              className="absolute inset-x-0 top-0 h-12 touch-none"
              onPointerDown={seekTo}
            >
              {grid.bars.map((bar, index) => (
                <span
                  key={bar.from}
                  className="pointer-events-none absolute inset-y-0 border-l border-line pl-1 text-xs text-dim"
                  style={{ left: bar.start * zoom }}
                >
                  {index + firstNumber}
                </span>
              ))}
              {project.song_form.map((section) => (
                <LaneButton
                  key={section.id}
                  left={section.time_sec * zoom}
                  on={selected.kind === "section" && selected.id === section.id}
                  className="top-4 border-l-4 border-solo text-solo"
                  onClick={() => onSelect({ kind: "section", id: section.id })}
                >
                  {section.label}
                </LaneButton>
              ))}
            </div>
            {project.chords.map((chord, index) => (
              <LaneButton
                key={index}
                left={chord.start_sec * zoom}
                width={(chord.end_sec - chord.start_sec) * zoom - 2}
                on={selected.kind === "chord" && selected.index === index}
                className="top-14 border-l-4 border-play text-play"
                onClick={() => onSelect({ kind: "chord", index })}
              >
                {chord.symbol}
              </LaneButton>
            ))}
          </div>
        </div>
      </div>
      <div className="relative flex min-h-0 flex-1">
        <div className="relative shrink-0 overflow-hidden bg-panel" style={{ width: LABEL_WIDTH }}>
          {rows.map((row, index) => (
            <span
              key={row.pitch}
              className="absolute right-2 text-xs text-dim"
              style={{
                top: index * rowHeight - scroll.top,
                height: rowHeight,
                lineHeight: `${rowHeight}px`,
              }}
            >
              {row.name}
            </span>
          ))}
        </div>
        <div className="relative min-w-0 flex-1">
          <div
            ref={scroller}
            data-testid="roll-scroller"
            className="absolute inset-0 overflow-auto"
            onScroll={(event) => {
              const { scrollLeft: left, scrollTop: top } = event.currentTarget;
              setScroll({ left, top });
              if (lanes.current) lanes.current.style.transform = `translateX(${-left}px)`;
            }}
          >
            <div style={{ width, height: rowHeight * rows.length }}>
              <canvas
                ref={canvas}
                aria-label="음표"
                data-testid="piano-roll"
                className="sticky top-0 left-0 block touch-none"
                style={{ width: size.width, height: size.height }}
                onPointerDown={onPointerDown}
                onPointerMove={onPointerMove}
                onPointerUp={(event) => void onPointerUp(event)}
                onPointerCancel={() => setDrag(null)}
              />
            </div>
          </div>
          <div
            ref={playhead}
            className="pointer-events-none absolute inset-y-0 left-0 w-0.5 bg-ink"
          />
        </div>
      </div>
    </div>
  );
}

interface LaneButtonProps {
  left: number;
  width?: number;
  on: boolean;
  className: string;
  onClick: () => void;
  children: string;
}

function LaneButton({ left, width, on, className, onClick, children }: LaneButtonProps) {
  return (
    <button
      type="button"
      aria-pressed={on}
      onClick={onClick}
      className={`absolute h-8 truncate rounded-r-md bg-raised px-1.5 text-left text-base font-bold aria-pressed:bg-ink aria-pressed:text-stage ${className}`}
      style={{ left, width: width === undefined ? undefined : Math.max(12, width) }}
    >
      {children}
    </button>
  );
}

interface Row {
  pitch: number;
  name: string;
  dark: boolean;
}

function rowsFor(stem: StemId, notes: readonly PerformedNote[]): Row[] {
  if (stem === "drums") {
    return DRUM_ROWS.map(([pitch, name], index) => ({ pitch, name, dark: index % 2 === 1 }));
  }
  const pitches = notes.map((note) => note.pitch);
  const highest = Math.min(127, pitches.reduce((a, b) => Math.max(a, b), 60) + 5);
  const lowest = Math.max(0, pitches.reduce((a, b) => Math.min(a, b), 60) - 5);
  return Array.from({ length: highest - lowest + 1 }, (_, index) => {
    const pitch = highest - index;
    const name = NAMES[pitch % 12];
    return { pitch, name: `${name}${Math.floor(pitch / 12) - 1}`, dark: name.includes("#") };
  });
}

interface Shift {
  rows: number;
  seconds: number;
}

/** 가로와 세로 중 많이 끈 쪽으로만 옮겨, 높이를 바꾸다가 박자가 밀리는 일을 막습니다. */
function shiftOf(drag: Drag, zoom: number, rowHeight: number): Shift {
  if (!drag.moved) return { rows: 0, seconds: 0 };
  const [dx, dy] = [drag.x - drag.startX, drag.y - drag.startY];
  if (Math.abs(dx) >= Math.abs(dy)) return { rows: 0, seconds: dx / zoom };
  return { rows: Math.round(dy / rowHeight), seconds: 0 };
}

function movedPitch(pitch: number, rows: readonly Row[], count: number): number {
  const index = rows.findIndex((row) => row.pitch === pitch);
  // 드럼은 줄마다 소리가 달라 화면의 줄 순서대로 옮깁니다.
  return rows[Math.min(rows.length - 1, Math.max(0, index + count))].pitch;
}

function movesFor(
  notes: readonly PerformedNote[],
  chosen: ReadonlySet<number>,
  rows: readonly Row[],
  shift: Shift,
): NoteMoves {
  const moves: NoteMoves = new Map();
  for (const note of notes) {
    if (!chosen.has(note.id)) continue;
    const semitones = movedPitch(note.pitch, rows, shift.rows) - note.pitch;
    const seconds = Math.max(shift.seconds, -note.start_sec);
    if (semitones !== 0 || seconds !== 0) moves.set(note.id, { semitones, seconds });
  }
  return moves;
}

function pointIn(event: PointerEvent<HTMLElement>): [x: number, y: number] {
  const box = event.currentTarget.getBoundingClientRect();
  return [event.clientX - box.left, event.clientY - box.top];
}

function preparePen(
  element: HTMLCanvasElement | null,
  { width, height }: { width: number; height: number },
): CanvasRenderingContext2D | null {
  const pen = element?.getContext("2d");
  if (!element || !pen || width === 0 || height === 0) return null;
  element.width = Math.round(width * devicePixelRatio);
  element.height = Math.round(height * devicePixelRatio);
  pen.scale(devicePixelRatio, devicePixelRatio);
  return pen;
}

interface Scene {
  size: { width: number; height: number };
  scroll: { left: number; top: number };
  zoom: number;
  rows: readonly Row[];
  rowHeight: number;
  grid: BeatGrid;
  notes: readonly PerformedNote[];
  chosen: ReadonlySet<number>;
  shift: Shift | null;
  color: string;
  box: Drag | null;
}

function draw(pen: CanvasRenderingContext2D, scene: Scene): void {
  const { size, scroll, zoom, rows, rowHeight, grid, notes, chosen, shift, color, box } = scene;
  const rowOf = new Map(rows.map((row, index) => [row.pitch, index]));
  const xOf = (time: number) => time * zoom - scroll.left;
  const yOf = (row: number) => row * rowHeight - scroll.top;

  rows.forEach((row, index) => {
    pen.fillStyle = row.dark ? "#0f1318" : "#151a20";
    pen.fillRect(0, yOf(index), size.width, rowHeight - 1);
  });
  grid.times.forEach((time, index) => {
    const x = Math.round(xOf(time));
    if (x < 0 || x > size.width) return;
    pen.fillStyle = grid.positions[index] === 1 ? "#5b6875" : "#262e36";
    pen.fillRect(x, 0, grid.positions[index] === 1 ? 2 : 1, size.height);
  });

  for (const note of notes) {
    const picked = chosen.has(note.id);
    const moving = picked && shift ? shift : { rows: 0, seconds: 0 };
    const pitch = moving.rows ? movedPitch(note.pitch, rows, moving.rows) : note.pitch;
    const row = rowOf.get(pitch);
    if (row === undefined) continue;
    const x = xOf(note.start_sec + moving.seconds);
    const width = Math.max(4, (note.end_sec - note.start_sec) * zoom - 1);
    if (x > size.width || x + width < 0) continue;
    pen.globalAlpha = picked ? 1 : 0.45 + 0.5 * (note.velocity / 127);
    pen.fillStyle = picked ? "#ffffff" : color;
    pen.beginPath();
    pen.roundRect(x, yOf(row) + 1, width, rowHeight - 3, 3);
    pen.fill();
  }
  pen.globalAlpha = 1;
  if (box) {
    pen.strokeStyle = "#eef2f6";
    pen.fillStyle = "rgb(238 242 246 / 0.12)";
    const area = [box.startX, box.startY, box.x - box.startX, box.y - box.startY] as const;
    pen.fillRect(...area);
    pen.strokeRect(...area);
  }
}
