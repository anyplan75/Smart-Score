// Copyright (c) 2026 anyplan75. All rights reserved.
import { type MouseEvent, type RefObject, useEffect, useRef, useState } from "react";
import type { BandEngine } from "@/audio/engine";
import { loadAlphaTab } from "@/score/alphatab";
import { chooseFirst } from "@/score/pages";
import { BAR_LIGHT, BEAT_BAR, PALETTES, type Palette } from "@/score/palette";
import { HEAD_ROOM, type Layout, Sheet } from "@/score/sheet";
import { barAt, blinkOn, type Focus, focusOf, loopBars, nextBar } from "@/score/stage";
import type { BeatGrid } from "@/timing/beat-grid";
import type { StemId, ScoreView } from "@/서버연결/types";
import type { StageSettings } from "@/설정/device-settings";
import { TRACK_COLORS } from "./tracks";
import { useFrame } from "./use-frame";

const THICK = 10;
const THIN = 4;
const GUTTER = 64;
const SLIDE_MS = 160;
/** 흐린 마디를 덮는 진하기. 덮어도 음표를 알아볼 수 있어야 합니다. */
const COVER: Record<Focus, number> = { bright: 0, next: 0.35, played: 0.6 };

/** 곧 바뀌는 곳의 이름. 맨 위 표시줄이 읽어 갑니다. */
export type StageNotice = RefObject<string | null>;

interface Props {
  view: ScoreView;
  grid: BeatGrid;
  engine: BandEngine;
  turnBeats: number;
  stage: StageSettings;
  noticeRef: StageNotice;
}

export function ScoreSheet({ view, grid, engine, turnBeats, stage, noticeRef }: Props) {
  const frame = useRef<HTMLDivElement>(null);
  const page = useRef<HTMLDivElement>(null);
  const paper = useRef<HTMLDivElement>(null);
  const cursor = useRef<HTMLDivElement>(null);
  const light = useRef<HTMLDivElement>(null);
  const border = useRef<HTMLDivElement>(null);
  const loopStart = useRef<HTMLDivElement>(null);
  const loopEnd = useRef<HTMLDivElement>(null);
  const first = useRef(0);
  const focused = useRef("");
  /** 옆으로 긴 악보에서 화면을 넘기게 만든 마디 */
  const turnedFor = useRef<number | null>(null);
  const palette: Palette = stage.contrast ? "contrast" : "normal";
  const colors = PALETTES[palette];
  const { layout, failed } = useLayout(paper, frame, view, palette);

  useEffect(() => {
    // 새로 그린 마디에는 흐림을 다시 입혀야 합니다.
    focused.current = "";
  }, [layout, stage.focus]);
  useEffect(
    () => () => {
      noticeRef.current = null;
    },
    [noticeRef],
  );

  useFrame(() => {
    if (!layout || !frame.current || !page.current || !cursor.current || !light.current) return;
    const { strip, systems, systemOfBar, paths, bars } = layout;
    const timed = layout.view.bars;
    const position = engine.position();
    const repeated = loopBars(timed, engine.loop);
    const playing = barAt(timed, position);
    const ahead = barAt(timed, grid.ahead(position, turnBeats, engine.loop));
    const system = systemOfBar[playing];
    const { from: top, to: bottom } = systems[system];

    const spans = strip ? bars : systems;
    const unit = (bar: number) => (strip ? bar : systemOfBar[bar]);
    const size = strip ? frame.current.clientWidth - gutterOf(layout) : frame.current.clientHeight;
    const before = Math.min(first.current, spans.length - 1);
    first.current = chooseFirst(spans, size, before, unit(playing), unit(ahead));
    if (first.current !== before && ahead !== playing) turnedFor.current = ahead;
    const near = Math.abs(first.current - before) <= (strip ? 8 : 1);
    const start = strip && first.current === 0 ? 0 : spans[first.current].from;
    if (first.current !== before) page.current.style.transitionDuration = near ? `${SLIDE_MS}ms` : "0ms";
    page.current.style.transform = strip ? `translateX(${-start}px)` : `translateY(${-start}px)`;
    page.current.dataset.first = String(first.current);
    page.current.dataset.playing = String(playing);

    const x = paths[system].xAt(position) - (stage.bar ? THICK : THIN) / 2;
    cursor.current.style.height = `${bottom - top - HEAD_ROOM}px`;
    cursor.current.style.transform = `translate(${x}px, ${top + HEAD_ROOM}px)`;
    light.current.style.width = `${bars[playing].to - bars[playing].from}px`;
    light.current.style.height = `${bottom - top - HEAD_ROOM}px`;
    light.current.style.transform = `translate(${bars[playing].from}px, ${top + HEAD_ROOM}px)`;

    const key = `${playing}/${repeated?.first}/${repeated?.last}`;
    if (key !== focused.current) {
      focused.current = key;
      dim(page.current, stage.focus ? focusOf(playing, timed.length, repeated) : null);
    }

    const next = nextBar(playing, timed.length, repeated);
    noticeRef.current = null;
    if (stage.notice && next !== null) {
      const right = spans[first.current].from + size;
      const turning = strip
        ? bars[next].to > right || turnedFor.current === next
        : systemOfBar[next] !== system;
      const section = layout.view.sections.find((item) => item.bar === next);
      if (repeated && playing === repeated.last) noticeRef.current = "A로";
      else if (section) noticeRef.current = section.label;
      else if (turning) noticeRef.current = strip ? "다음 화면" : "다음 줄";
    }
    if (border.current) {
      const beat = grid.beatAt(position);
      const beatSec = grid.timeAt(Math.floor(beat) + 1) - grid.timeAt(Math.floor(beat));
      const shown = noticeRef.current !== null && (!engine.isPlaying() || blinkOn(beat, beatSec));
      border.current.style.opacity = shown ? "1" : "0";
    }

    for (const [mark, bar, side] of [
      [loopStart.current, repeated?.first, "from"],
      [loopEnd.current, repeated?.last, "to"],
    ] as const) {
      if (!mark) continue;
      mark.hidden = bar === undefined;
      if (bar === undefined) continue;
      const line = systems[systemOfBar[bar]];
      mark.style.height = `${line.to - line.from - HEAD_ROOM}px`;
      mark.style.transform = `translate(${bars[bar][side] - (side === "to" ? 4 : 0)}px, ${line.from + HEAD_ROOM}px)`;
    }
  });

  const jump = (event: MouseEvent<HTMLDivElement>) => {
    if (!layout) return;
    const box = event.currentTarget.getBoundingClientRect();
    const [x, y] = [event.clientX - box.left, event.clientY - box.top];
    const system = layout.systems.findIndex((item) => y >= item.from && y <= item.to);
    const bar = layout.bars.findIndex(
      (item, index) => layout.systemOfBar[index] === system && x >= item.from && x < item.to,
    );
    if (bar >= 0) engine.seek(layout.view.bars[bar].start_sec);
  };

  const gutter = gutterOf(layout);
  return (
    <div
      ref={frame}
      data-testid="score-frame"
      className="relative min-h-0 flex-1 overflow-hidden"
      style={{ background: colors.stage }}
    >
      {failed && (
        <p role="alert" className="p-10 text-center text-xl text-mute">
          악보를 그리지 못했습니다.
        </p>
      )}
      <div
        ref={page}
        data-testid="score-page"
        className="relative origin-top-left transition-transform ease-out will-change-transform"
        style={{ marginLeft: gutter }}
        onClick={jump}
      >
        <div
          ref={light}
          data-testid="bar-light"
          className="pointer-events-none absolute top-0 left-0"
          style={{ background: BAR_LIGHT }}
          hidden={!layout || !stage.bar}
        />
        <div
          ref={cursor}
          data-testid="score-cursor"
          className="pointer-events-none absolute top-0 left-0 will-change-transform"
          style={{
            width: stage.bar ? THICK : THIN,
            background: stage.bar ? BEAT_BAR : "var(--color-solo)",
          }}
          hidden={!layout}
        />
        <div ref={paper} data-testid="score-paper" className="relative" />
        {layout?.covers.map(({ bar, x, y, width, height }, index) => (
          <div
            key={index}
            data-bar={bar}
            data-cover=""
            className="pointer-events-none absolute opacity-0"
            style={{ left: x, top: y, width, height, background: colors.stage }}
          />
        ))}
        {layout?.sections.map(({ key, bar, x, y, text }) => (
          <span
            key={key}
            data-bar={bar}
            className="pointer-events-none absolute rounded bg-solo px-2 text-base leading-6 font-extrabold text-stage"
            style={{ left: x, top: y }}
          >
            {text}
          </span>
        ))}
        {layout?.chords.map(({ key, bar, x, y, text, carried }) => (
          <span
            key={key}
            data-bar={bar}
            data-testid="score-chord"
            className="pointer-events-none absolute"
            style={{ left: x, top: y }}
          >
            <span
              className={`block leading-8 font-extrabold ${stage.contrast ? "text-3xl" : "text-2xl"} ${carried ? "opacity-55" : ""}`}
              style={{ color: colors.chord }}
            >
              {text}
            </span>
          </span>
        ))}
        <LoopMark ref={loopStart} name="A" />
        <LoopMark ref={loopEnd} name="B" />
      </div>
      {layout && gutter > 0 && (
        <div className="absolute inset-y-0 left-0" style={{ width: gutter, background: colors.stage }}>
          {layout.view.parts.map((part, index) => (
            <strong
              key={part.stem_id}
              className="absolute left-2 text-sm whitespace-nowrap"
              style={{ top: layout.partTops[index], color: TRACK_COLORS[part.stem_id as StemId] }}
            >
              {part.name}
            </strong>
          ))}
        </div>
      )}
      <div
        ref={border}
        data-testid="notice-border"
        className="pointer-events-none absolute inset-0 border-8 border-solo opacity-0"
      />
    </div>
  );
}

function LoopMark({ ref, name }: { ref: RefObject<HTMLDivElement | null>; name: "A" | "B" }) {
  return (
    <div
      ref={ref}
      hidden
      data-testid={`loop-${name}`}
      className="pointer-events-none absolute top-0 left-0 w-1 bg-[#3dbbff]"
    >
      <strong
        className={`absolute bottom-0 bg-[#3dbbff] px-2 text-lg leading-7 text-stage ${name === "A" ? "left-0" : "right-0"}`}
      >
        {name}
      </strong>
    </div>
  );
}

/** 여러 악기를 함께 볼 때 왼쪽에 악기 이름을 적을 폭 */
function gutterOf(layout: Layout | null): number {
  return layout && layout.view.parts.length > 1 ? GUTTER : 0;
}

/** 마디마다 덮개와 글자의 진하기를 바꿉니다. 마디가 바뀔 때만 부릅니다. */
function dim(page: HTMLElement, levels: Focus[] | null): void {
  for (const item of page.querySelectorAll<HTMLElement>("[data-bar]")) {
    const cover = levels ? COVER[levels[Number(item.dataset.bar)]] : 0;
    item.style.opacity = String("cover" in item.dataset ? cover : 1 - cover);
  }
}

/** 악보를 그리고, 그려진 자리를 재서 돌려줍니다. */
function useLayout(
  paper: RefObject<HTMLDivElement | null>,
  frame: RefObject<HTMLDivElement | null>,
  view: ScoreView,
  palette: Palette,
) {
  const [layout, setLayout] = useState<Layout | null>(null);
  const [failed, setFailed] = useState(false);
  const sheet = useRef<Sheet | null>(null);
  const latest = useRef({ view, palette });

  useEffect(() => {
    let closed = false;
    loadAlphaTab()
      .then((module) => {
        if (closed || !paper.current || !frame.current) return;
        sheet.current = new Sheet(module, paper.current, frame.current, setLayout, () =>
          setFailed(true),
        );
        sheet.current.show(latest.current.view, latest.current.palette);
      })
      .catch(() => setFailed(true));
    return () => {
      closed = true;
      sheet.current?.destroy();
      sheet.current = null;
    };
  }, [paper, frame]);

  useEffect(() => {
    latest.current = { view, palette };
    sheet.current?.show(view, palette);
  }, [view, palette]);

  return { layout, failed };
}
