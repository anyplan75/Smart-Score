// Copyright (c) 2026 anyplan75. All rights reserved.
import { type MouseEvent, type PointerEvent, useRef, useState } from "react";
import type { Layout } from "@/score/sheet";
import { type Mark, memoOf, pathOf, placeOf, type Point, strokeOf, touches } from "@/team/marks";

export type Tool = "pen" | "memo" | "eraser";

const COLOR = "#ff5fa2";
const PEN_WIDTH = 3;
/** 손가락으로 지울 때 이만큼 떨어진 선까지 지웁니다. */
const REACH = 16;

interface Props {
  layout: Layout;
  marks: readonly Mark[];
  tool: Tool | null;
  onChange: (change: (marks: readonly Mark[]) => Mark[]) => void;
}

/** 악보 위에 겹친 개인 필기. 악보와 함께 넘어갑니다. */
export function NoteLayer({ layout, marks, tool, onChange }: Props) {
  const layer = useRef<HTMLDivElement>(null);
  const [drawing, setDrawing] = useState<Point[]>([]);
  const [writing, setWriting] = useState<Point | null>(null);
  /** 그리기 시작했을 때의 화면 순서. 도중에 악보가 넘어가면 선을 끝냅니다. */
  const page = useRef<string | undefined>(undefined);
  const { scale } = layout;
  const right = Math.max(...layout.bars.map((bar) => bar.to));
  const bottom = layout.systems[layout.systems.length - 1].to;

  const pointOf = (event: MouseEvent): Point => {
    const box = layer.current?.getBoundingClientRect();
    return { x: event.clientX - (box?.left ?? 0), y: event.clientY - (box?.top ?? 0) };
  };
  const erase = (point: Point) => {
    const hit = marks.some((mark) => mark.kind === "stroke" && touches(layout, mark, point, REACH));
    if (hit)
      onChange((now) => now.filter((mark) => mark.kind === "memo" || !touches(layout, mark, point, REACH)));
  };
  const finish = () => {
    if (drawing.length > 0) onChange((now) => [...now, strokeOf(layout, drawing)]);
    setDrawing([]);
  };

  const onPointerDown = (event: PointerEvent<HTMLDivElement>) => {
    if (!event.isPrimary || tool === "memo") return;
    const point = pointOf(event);
    event.currentTarget.setPointerCapture(event.pointerId);
    page.current = layer.current?.parentElement?.dataset.first;
    if (tool === "eraser") erase(point);
    else setDrawing([point]);
  };
  const onPointerMove = (event: PointerEvent<HTMLDivElement>) => {
    if (!event.isPrimary || !event.currentTarget.hasPointerCapture(event.pointerId)) return;
    if (tool === "eraser") erase(pointOf(event));
    else if (drawing.length === 0) return;
    else if (layer.current?.parentElement?.dataset.first !== page.current) finish();
    else {
      const point = pointOf(event);
      setDrawing((now) => {
        const last = now[now.length - 1];
        return Math.hypot(point.x - last.x, point.y - last.y) < 2 ? now : [...now, point];
      });
    }
  };

  return (
    <div
      ref={layer}
      data-testid="note-layer"
      className={`absolute top-0 left-0 min-h-full min-w-full ${tool ? "touch-none" : "pointer-events-none"} ${tool === "pen" ? "cursor-crosshair" : ""}`}
      // 옆으로 긴 악보는 화면보다 넓으므로 악보 끝까지 덮습니다.
      style={{ width: right, height: bottom }}
      // 필기하는 동안에는 악보를 눌러 옮기지 않습니다.
      onClick={(event) => {
        event.stopPropagation();
        // 누르는 때에 입력 칸을 열면 뒤따르는 마우스 신호가 초점을 빼앗아 바로 닫힙니다.
        if (tool === "memo") setWriting(pointOf(event));
      }}
      onPointerDown={tool ? onPointerDown : undefined}
      onPointerMove={tool ? onPointerMove : undefined}
      onPointerUp={finish}
      onPointerCancel={finish}
    >
      <svg
        className="absolute inset-0 size-full overflow-visible"
        fill="none"
        stroke={COLOR}
        strokeLinecap="round"
        strokeLinejoin="round"
      >
        {marks.map((mark) => {
          if (mark.kind !== "stroke") return null;
          const { x, y } = placeOf(layout, mark);
          return (
            <path
              key={mark.id}
              data-mark={mark.id}
              d={pathOf(mark.points)}
              strokeWidth={PEN_WIDTH}
              transform={`translate(${x} ${y}) scale(${scale})`}
            />
          );
        })}
        {drawing.length > 0 && (
          <path d={pathOf(drawing.map(({ x, y }) => [x, y] as const))} strokeWidth={PEN_WIDTH * scale} />
        )}
      </svg>
      {marks.map((mark) => {
        if (mark.kind !== "memo") return null;
        const { x, y } = placeOf(layout, mark);
        return (
          <button
            key={mark.id}
            type="button"
            data-mark={mark.id}
            disabled={tool !== "eraser"}
            aria-label={tool === "eraser" ? `${mark.text} 지우기` : mark.text}
            onPointerDown={(event) => event.stopPropagation()}
            onClick={() => onChange((now) => now.filter((item) => item.id !== mark.id))}
            className="absolute max-w-60 rounded px-2 text-left text-xl leading-7 font-bold text-stage"
            style={{ left: x, top: y, background: COLOR }}
          >
            {mark.text}
          </button>
        );
      })}
      {writing && (
        <input
          type="text"
          autoFocus
          aria-label="메모"
          maxLength={60}
          onPointerDown={(event) => event.stopPropagation()}
          onClick={(event) => event.stopPropagation()}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.nativeEvent.isComposing) event.currentTarget.blur();
            if (event.key === "Escape") setWriting(null);
          }}
          onBlur={(event) => {
            const text = event.target.value.trim();
            if (text) onChange((now) => [...now, memoOf(layout, writing, text)]);
            setWriting(null);
          }}
          className="absolute h-11 w-60 rounded bg-white px-2 text-xl font-bold text-black"
          style={{ left: writing.x, top: writing.y }}
        />
      )}
    </div>
  );
}
