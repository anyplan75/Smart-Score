// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Layout } from "@/score/sheet";
import { barAt } from "../score/stage.ts";
import { read, write } from "./database.ts";

/**
 * 악보에 적은 개인 필기 하나. 이 기기에만 저장합니다.
 *
 * 화면 크기가 달라져 줄이 다시 나뉘어도 같은 음표 곁에 있도록 가장 가까운 음을 기준으로 적습니다.
 */
interface Anchored {
  id: string;
  /** 가장 가까운 음의 시각(초) */
  time: number;
  /** 그 음에서 오른쪽으로 떨어진 거리. 확대하지 않았을 때의 픽셀 */
  right: number;
  /** 줄 맨 위에서 내려온 거리. 확대하지 않았을 때의 픽셀 */
  down: number;
}

export interface Stroke extends Anchored {
  kind: "stroke";
  /** 기준점에서 벗어난 거리. 확대하지 않았을 때의 픽셀 */
  points: [x: number, y: number][];
}

export interface Memo extends Anchored {
  kind: "memo";
  text: string;
}

export type Mark = Stroke | Memo;
export interface Point {
  x: number;
  y: number;
}

const round = (value: number) => Math.round(value * 100) / 100;

function newId(): string {
  // crypto.randomUUID는 HTTPS에서만 됩니다.
  return Array.from(crypto.getRandomValues(new Uint32Array(3)), (part) => part.toString(36)).join("");
}

/** 화면의 한 점이 악보의 어디인지. 줄 사이의 빈 곳이면 가까운 줄로 봅니다. */
function anchorAt(layout: Layout, { x, y }: Point): Omit<Anchored, "id"> {
  const { systems, systemOfBar, bars, paths, view, scale } = layout;
  const line = systems.findIndex((system) => y < system.to);
  const system = line < 0 ? systems.length - 1 : line;
  const candidates = view.bars.map((_, bar) => bar).filter((bar) => systemOfBar[bar] === system);
  const bar = candidates.find((index) => x < bars[index].to) ?? candidates[candidates.length - 1];
  const { start_sec, end_sec } = view.bars[bar];
  const time = paths[system].nearest(x, start_sec, end_sec) ?? start_sec;
  return {
    time,
    right: round((x - paths[system].xAt(time)) / scale),
    down: round((y - systems[system].from) / scale),
  };
}

/** 저장한 필기를 지금 화면의 어디에 그릴지 */
export function placeOf(layout: Layout, mark: Anchored): Point {
  const { systems, systemOfBar, paths, view, scale } = layout;
  const system = systemOfBar[barAt(view.bars, mark.time)];
  return {
    x: paths[system].xAt(mark.time) + mark.right * scale,
    y: systems[system].from + mark.down * scale,
  };
}

export function strokeOf(layout: Layout, points: readonly Point[]): Stroke {
  const xs = points.map((point) => point.x);
  const ys = points.map((point) => point.y);
  const center = {
    x: (Math.min(...xs) + Math.max(...xs)) / 2,
    y: (Math.min(...ys) + Math.max(...ys)) / 2,
  };
  return {
    kind: "stroke",
    id: newId(),
    ...anchorAt(layout, center),
    points: points.map(({ x, y }) => [
      round((x - center.x) / layout.scale),
      round((y - center.y) / layout.scale),
    ]),
  };
}

export function memoOf(layout: Layout, point: Point, text: string): Memo {
  return { kind: "memo", id: newId(), ...anchorAt(layout, point), text };
}

/** 지우개가 닿은 선인지 */
export function touches(layout: Layout, stroke: Stroke, point: Point, reach: number): boolean {
  const { x, y } = placeOf(layout, stroke);
  const at = ([dx, dy]: [number, number]) => ({ x: x + dx * layout.scale, y: y + dy * layout.scale });
  return stroke.points.some((current, index) => {
    const a = at(current);
    const b = at(stroke.points[index + 1] ?? current);
    const [dx, dy] = [b.x - a.x, b.y - a.y];
    const length = dx * dx + dy * dy;
    const ratio = length === 0 ? 0 : ((point.x - a.x) * dx + (point.y - a.y) * dy) / length;
    const near = Math.min(1, Math.max(0, ratio));
    return Math.hypot(a.x + near * dx - point.x, a.y + near * dy - point.y) <= reach;
  });
}

export function pathOf(points: readonly (readonly [number, number])[]): string {
  if (points.length === 1) return `M${points[0]}h0.01`;
  return points.map((point, index) => `${index === 0 ? "M" : "L"}${point}`).join("");
}

export async function loadMarks(key: string): Promise<Mark[]> {
  return (await read<Mark[]>("notes", key)) ?? [];
}

export function saveMarks(key: string, marks: readonly Mark[]): Promise<void> {
  return write("notes", key, marks);
}
