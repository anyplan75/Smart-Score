// Copyright (c) 2026 anyplan75. All rights reserved.
import { type MouseEvent, type ReactNode, type RefObject, useEffect, useRef, useState } from "react";
import { loadAlphaTab } from "@/score/alphatab";
import { chooseFirst } from "@/score/pages";
import { BAR_LIGHT, BEAT_BAR, PALETTES, type Palette } from "@/score/palette";
import { HEAD_ROOM, type Layout, Sheet } from "@/score/sheet";
import { barAt, blinkOn, type Focus, focusOf, loopBars, nextBar, settle } from "@/score/stage";
import type { BeatGrid } from "@/timing/beat-grid";
import type { Player } from "@/timing/player";
import type { StemId, ScoreView } from "@/서버연결/types";
import type { StageSettings } from "@/설정/device-settings";
import { TRACK_COLORS } from "./tracks";
import { useFrame } from "./use-frame";

const THICK = 10;
const THIN = 4;
const GUTTER = 64;
const SLIDE_MS = 160;
/** 화면이 한 번 바뀌는 사이에 이만큼 움직였으면 이어서 연주한 것이 아니라 다른 곳으로 옮긴 것입니다. */
const JUMP_SEC = 0.5;
/** 막대를 옮기는 애니메이션의 길이. 1ms가 1px이고, 어떤 악보보다 깁니다. */
const TRACK = 1_000_000;
/** 옆으로 긴 악보에서 한 화면에 이만큼도 안 들어가면 거의 마디마다 넘어가므로 넘김은 예고하지 않습니다. */
const NOTICE_BARS = 4;
/** 흐린 마디를 덮는 진하기. 덮어도 음표를 알아볼 수 있어야 합니다. */
const COVER: Record<Focus, number> = { bright: 0, next: 0.35, played: 0.6 };

/** 곧 바뀌는 곳의 이름. 맨 위 표시줄이 읽어 갑니다. */
export type StageNotice = RefObject<string | null>;

interface Props {
  view: ScoreView;
  grid: BeatGrid;
  engine: Player;
  turnBeats: number;
  stage: StageSettings;
  noticeRef: StageNotice;
  /** 화면에 맞춘 크기에 곱하는 배율 */
  zoom?: number;
  /** 더 키울 수 없는 크기가 되었거나 풀렸을 때 */
  onLargest?: (largest: boolean) => void;
  /** 악보 위에 겹쳐 악보와 함께 움직일 것 */
  children?: (layout: Layout) => ReactNode;
}

export function ScoreSheet(props: Props) {
  const { view, grid, engine, turnBeats, stage, noticeRef, zoom = 1, onLargest, children } = props;
  const frame = useRef<HTMLDivElement>(null);
  const page = useRef<HTMLDivElement>(null);
  const paper = useRef<HTMLDivElement>(null);
  const cursor = useRef<HTMLDivElement>(null);
  const slider = useRef<Animation | null>(null);
  const light = useRef<HTMLDivElement>(null);
  const border = useRef<HTMLDivElement>(null);
  const loopStart = useRef<HTMLDivElement>(null);
  const loopEnd = useRef<HTMLDivElement>(null);
  const first = useRef(0);
  const focused = useRef("");
  const shownAt = useRef(0);
  /** 옆으로 긴 악보에서 화면을 넘기게 만든 마디 */
  const turnedFor = useRef<number | null>(null);
  const palette: Palette = stage.contrast ? "contrast" : "normal";
  const colors = PALETTES[palette];
  const { layout, failed } = useLayout(paper, frame, view, palette, zoom);

  const largest = layout?.largest ?? false;
  useEffect(() => onLargest?.(largest), [onLargest, largest]);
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

  useEffect(() => {
    // 멈춰 둔 애니메이션의 시각을 바꿔 막대를 옮깁니다. 위치를 바로 적으면 브라우저가 화면마다
    // 악보의 층을 다시 나눠 느린 기기에서 끊깁니다.
    const animation = cursor.current?.animate(
      [{ transform: "translateX(0)" }, { transform: `translateX(${TRACK}px)` }],
      { duration: TRACK, fill: "both" },
    );
    animation?.pause();
    slider.current = animation ?? null;
    return () => animation?.cancel();
  }, []);

  useFrame(() => {
    if (!layout || !frame.current || !page.current || !cursor.current || !light.current) return;
    const { strip, systems, systemOfBar, paths, bars } = layout;
    const timed = layout.view.bars;
    const position = settle(engine.position(), engine.loop);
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
    // 연주할 마디가 아직 화면에 없었다면 미끄러지는 동안 잘려 보이므로 바로 넘깁니다.
    const visible = unit(playing) >= before && spans[unit(playing)].to - spans[before].from <= size;
    const jumped = Math.abs(position - shownAt.current) > JUMP_SEC;
    shownAt.current = position;
    const near = visible && !jumped && Math.abs(first.current - before) <= (strip ? 8 : 1);
    const start = strip && first.current === 0 ? 0 : spans[first.current].from;
    if (first.current !== before) page.current.style.transitionDuration = near ? `${SLIDE_MS}ms` : "0ms";
    page.current.style.transform = strip ? `translateX(${-start}px)` : `translateY(${-start}px)`;
    page.current.dataset.first = String(first.current);
    page.current.dataset.playing = String(playing);

    const y = top + HEAD_ROOM;
    const x = paths[system].xAt(position);
    const { from, to } = bars[playing];
    if (slider.current) slider.current.currentTime = x;
    cursor.current.style.top = `${y}px`;
    cursor.current.style.height = `${bottom - y}px`;
    // 크기를 바꾸면 악보까지 다시 칠하므로, 한 칸짜리 상자를 옮기고 늘리기만 합니다.
    light.current.style.transform = `translate(${from}px, ${y}px) scale(${to - from}, ${bottom - y})`;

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
        ? (bars[first.current + NOTICE_BARS - 1]?.to ?? 0) <= right &&
          (bars[next].to > right || turnedFor.current === next)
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
    // 예고 테두리가 악보나 구간 이름을 가리지 않게 테두리 자리를 둘레에 비워 둡니다.
    <div className="relative flex min-h-0 flex-1 p-2" style={{ background: colors.stage }}>
      <div
        ref={frame}
        data-testid="score-frame"
        className="relative min-w-0 flex-1 overflow-hidden"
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
            className="pointer-events-none absolute top-0 left-0 size-px origin-top-left will-change-transform"
            style={{ background: BAR_LIGHT }}
            hidden={!layout || !stage.bar}
          />
          <div
            ref={cursor}
            data-testid="score-cursor"
            className="pointer-events-none absolute left-0 will-change-transform"
            style={{
              width: stage.bar ? THICK : THIN,
              marginLeft: (stage.bar ? THICK : THIN) / -2,
              background: stage.bar ? BEAT_BAR : "var(--color-solo)",
            }}
            hidden={!layout}
          />
          {/* 악보와 흐림을 다른 층에 두어, 마디가 바뀔 때 악보 그림을 다시 칠하지 않게 합니다. */}
          <div ref={paper} data-testid="score-paper" className="relative will-change-transform" />
          <div className="pointer-events-none absolute inset-0 will-change-transform">
            {layout?.sections.map(({ key, x, y, text }) => (
              <span
                key={key}
                className="absolute rounded bg-solo px-2 whitespace-nowrap text-base leading-6 font-extrabold text-stage"
                style={{ left: x, top: y }}
              >
                {text}
              </span>
            ))}
            {layout?.chords.map(({ key, x, y, text, carried }) => (
              <span key={key} data-testid="score-chord" className="absolute" style={{ left: x, top: y }}>
                <span
                  className={`block leading-8 font-extrabold ${stage.contrast ? "text-3xl" : "text-2xl"} ${carried ? "opacity-55" : ""}`}
                  style={{ color: colors.chord }}
                >
                  {text}
                </span>
              </span>
            ))}
            {layout?.covers.map(({ bar, x, y, width, height }, index) => (
              <div
                key={index}
                data-cover={bar}
                className="absolute opacity-0 will-change-[opacity]"
                style={{ left: x, top: y, width, height, background: colors.stage }}
              />
            ))}
            <LoopMark ref={loopStart} name="A" />
            <LoopMark ref={loopEnd} name="B" />
          </div>
          {layout && children?.(layout)}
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
      </div>
      <div
        ref={border}
        data-testid="notice-border"
        className="pointer-events-none absolute inset-0 border-8 border-solo opacity-0 will-change-[opacity]"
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

/** 마디마다 덮개의 진하기를 바꿉니다. 마디가 바뀔 때만 부릅니다. */
function dim(page: HTMLElement, levels: Focus[] | null): void {
  for (const cover of page.querySelectorAll<HTMLElement>("[data-cover]")) {
    cover.style.opacity = String(levels ? COVER[levels[Number(cover.dataset.cover)]] : 0);
  }
}

/** 악보를 그리고, 그려진 자리를 재서 돌려줍니다. */
function useLayout(
  paper: RefObject<HTMLDivElement | null>,
  frame: RefObject<HTMLDivElement | null>,
  view: ScoreView,
  palette: Palette,
  zoom: number,
) {
  const [layout, setLayout] = useState<Layout | null>(null);
  const [failed, setFailed] = useState(false);
  const sheet = useRef<Sheet | null>(null);
  const latest = useRef({ view, palette, zoom });

  useEffect(() => {
    let closed = false;
    loadAlphaTab()
      .then((module) => {
        if (closed || !paper.current || !frame.current) return;
        sheet.current = new Sheet(module, paper.current, frame.current, setLayout, () => setFailed(true));
        const { view, palette, zoom } = latest.current;
        sheet.current.show(view, palette, zoom);
      })
      .catch(() => setFailed(true));
    return () => {
      closed = true;
      sheet.current?.destroy();
      sheet.current = null;
    };
  }, [paper, frame]);

  useEffect(() => {
    latest.current = { view, palette, zoom };
    sheet.current?.show(view, palette, zoom);
  }, [view, palette, zoom]);

  return { layout, failed };
}
