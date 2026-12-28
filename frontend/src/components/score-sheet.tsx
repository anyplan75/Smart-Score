// Copyright (c) 2026 anyplan75. All rights reserved.
import type * as AlphaTab from "@coderline/alphatab";
import { type MouseEvent, useEffect, useRef, useState } from "react";
import type { BandEngine } from "@/audio/engine";
import { type AlphaTabModule, FONT_DIRECTORY, loadAlphaTab } from "@/score/alphatab";
import { buildScore, writtenSymbols } from "@/score/build-score";
import { chooseTop, type SystemBox, TimePath } from "@/score/pages";
import type { BeatGrid } from "@/timing/beat-grid";
import type { ScoreView } from "@/서버연결/types";
import { useFrame } from "./use-frame";

// 줄마다 위쪽에 구간 이름과 코드를 적을 자리(화면 픽셀). 첫 줄 오른쪽 끝 악보 바로 위에는
// alphaTab 표기가 그려집니다. 허락 없이 가리거나 지우면 안 되므로 그 자리는 비워 둡니다.
// https://alphatab.net/docs/attribution
const HEAD_ROOM = 64;
// 코드가 이보다 가까이 이어지면 뒤의 코드만 적습니다(화면 픽셀).
const CLOSEST_CHORDS = 14;
// 이어지는 코드를 적는 데 필요한 폭(화면 픽셀)
const CARRIED_WIDTH = 72;
const CHORD_TOP = 26;
const LARGEST_SCALE = 1.15;
const SMALLEST_SCALE = 0.6;

interface Label {
  key: string;
  /** 앞 줄에서 이어지는 코드 */
  carried?: boolean;
  x: number;
  y: number;
  text: string;
}

interface Layout {
  view: ScoreView;
  systems: SystemBox[];
  /** 마디마다 몇 번째 줄에 있는지 */
  systemOfBar: number[];
  paths: TimePath[];
  bars: { left: number; right: number }[];
  chords: Label[];
  sections: Label[];
}

interface Props {
  view: ScoreView;
  grid: BeatGrid;
  engine: BandEngine;
  turnBeats: number;
}

export function ScoreSheet({ view, grid, engine, turnBeats }: Props) {
  const frame = useRef<HTMLDivElement>(null);
  const page = useRef<HTMLDivElement>(null);
  const paper = useRef<HTMLDivElement>(null);
  const cursor = useRef<HTMLDivElement>(null);
  const top = useRef(0);
  const { layout, failed } = useLayout(paper, frame, view);

  useFrame(() => {
    if (!layout || !frame.current || !page.current || !cursor.current) return;
    const { systems, systemOfBar, paths } = layout;
    const starts = layout.view.bars;
    const systemAt = (time: number) => {
      const bar = barAt(starts, time);
      return systemOfBar[bar];
    };
    const position = engine.position();
    const playing = systemAt(position);
    const ahead = systemAt(grid.ahead(position, turnBeats));
    top.current = chooseTop(
      systems,
      frame.current.clientHeight,
      Math.min(top.current, systems.length - 1),
      playing,
      ahead,
    );
    page.current.style.transform = `translateY(${-systems[top.current].top}px)`;
    page.current.dataset.top = String(top.current);
    page.current.dataset.playing = String(playing);
    cursor.current.style.height = `${systems[playing].bottom - systems[playing].top - HEAD_ROOM}px`;
    cursor.current.style.transform = `translate(${paths[playing].xAt(position)}px, ${systems[playing].top + HEAD_ROOM}px)`;
  });

  const jump = (event: MouseEvent<HTMLDivElement>) => {
    if (!layout) return;
    const box = event.currentTarget.getBoundingClientRect();
    const [x, y] = [event.clientX - box.left, event.clientY - box.top];
    const system = layout.systems.findIndex((item) => y >= item.top && y <= item.bottom);
    const bar = layout.bars.findIndex(
      (item, index) => layout.systemOfBar[index] === system && x >= item.left && x < item.right,
    );
    if (bar >= 0) engine.seek(layout.view.bars[bar].start_sec);
  };

  return (
    <div ref={frame} className="relative min-h-0 flex-1 overflow-hidden">
      {failed && (
        <p role="alert" className="p-10 text-center text-xl text-mute">
          악보를 그리지 못했습니다.
        </p>
      )}
      <div ref={page} data-testid="score-page" className="relative origin-top" onClick={jump}>
        <div
          ref={cursor}
          data-testid="score-cursor"
          className="pointer-events-none absolute top-0 left-0 w-1 bg-solo"
          hidden={!layout}
        />
        <div ref={paper} data-testid="score-paper" className="relative" />
        {layout?.sections.map(({ key, x, y, text }) => (
          <span
            key={key}
            className="pointer-events-none absolute rounded bg-solo px-2 text-base leading-6 font-extrabold text-stage"
            style={{ left: x, top: y }}
          >
            {text}
          </span>
        ))}
        {layout?.chords.map(({ key, x, y, text, carried }) => (
          <span
            key={key}
            data-testid="score-chord"
            className={`pointer-events-none absolute text-2xl leading-8 font-extrabold text-play ${carried ? "opacity-55" : ""}`}
            style={{ left: x, top: y }}
          >
            {text}
          </span>
        ))}
      </div>
    </div>
  );
}

function barAt(bars: ScoreView["bars"], time: number): number {
  let low = 0;
  let high = bars.length;
  while (low < high) {
    const middle = (low + high) >> 1;
    if (bars[middle].start_sec <= time + 0.002) low = middle + 1;
    else high = middle;
  }
  return Math.max(0, low - 1);
}

/** 악보를 그리고, 그려진 자리를 재서 돌려줍니다. */
function useLayout(
  paper: React.RefObject<HTMLDivElement | null>,
  frame: React.RefObject<HTMLDivElement | null>,
  view: ScoreView,
) {
  const [layout, setLayout] = useState<Layout | null>(null);
  const [failed, setFailed] = useState(false);
  const sheet = useRef<Sheet | null>(null);
  const latest = useRef(view);

  useEffect(() => {
    let closed = false;
    loadAlphaTab()
      .then((module) => {
        if (closed || !paper.current || !frame.current) return;
        sheet.current = new Sheet(module, paper.current, frame.current, setLayout, () =>
          setFailed(true),
        );
        sheet.current.show(latest.current);
      })
      .catch(() => setFailed(true));
    return () => {
      closed = true;
      sheet.current?.destroy();
      sheet.current = null;
    };
  }, [paper, frame]);

  useEffect(() => {
    latest.current = view;
    sheet.current?.show(view);
  }, [view]);

  return { layout, failed };
}

/** alphaTab은 그리는 일만 맡습니다. 소리와 재생 위치는 이 앱의 재생 시계만 씁니다. */
class Sheet {
  private readonly at: AlphaTabModule;
  private readonly api: AlphaTab.AlphaTabApi;
  private readonly frame: HTMLElement;
  private readonly resize: ResizeObserver;
  private view: ScoreView | null = null;

  constructor(
    at: AlphaTabModule,
    paper: HTMLElement,
    frame: HTMLElement,
    onLayout: (layout: Layout) => void,
    onError: () => void,
  ) {
    this.at = at;
    this.frame = frame;
    this.api = new at.AlphaTabApi(paper, createSettings(at));
    this.api.error.on(onError);
    this.api.postRenderFinished.on(() => {
      const { view } = this;
      const lookup = this.api.boundsLookup;
      if (!view || !lookup || this.fitTwoSystems(lookup)) return;
      onLayout(measure(view, lookup));
    });
    this.resize = new ResizeObserver(() => {
      if (this.api.boundsLookup) this.fitTwoSystems(this.api.boundsLookup);
    });
    this.resize.observe(frame);
  }

  show(view: ScoreView): void {
    this.view = view;
    const score = buildScore(this.at, view, this.api.settings);
    this.api.renderScore(
      score,
      score.tracks.map((track) => track.index),
    );
  }

  destroy(): void {
    this.resize.disconnect();
    this.api.destroy();
  }

  /** 넘길 때 연주 중인 줄이 남도록 두 줄이 들어가는 크기로 맞춥니다. 다시 그리면 true입니다. */
  private fitTwoSystems(lookup: AlphaTab.rendering.BoundsLookup): boolean {
    const tallest = Math.max(...lookup.staffSystems.map((system) => system.realBounds.h));
    const { display } = this.api.settings;
    const wanted = (display.scale * this.frame.clientHeight) / (2 * tallest);
    const scale = Math.floor(clamp(wanted, SMALLEST_SCALE, LARGEST_SCALE) * 20) / 20;
    if (Math.abs(scale - display.scale) < 0.049) return false;
    // 크기를 바꾸면 줄 나눔이 달라져 높이도 조금 변하므로, 커지는 쪽은 여유가 있을 때만 바꿉니다.
    if (scale > display.scale && scale - display.scale < 0.12) return false;
    display.scale = scale;
    display.systemPaddingTop = HEAD_ROOM / scale;
    display.firstSystemPaddingTop = HEAD_ROOM / scale;
    this.api.updateSettings();
    this.api.render();
    return true;
  }
}

function createSettings(at: AlphaTabModule): AlphaTab.Settings {
  const settings = new at.Settings();
  settings.core.fontDirectory = FONT_DIRECTORY;
  settings.core.engine = "svg";
  settings.core.enableLazyLoading = false;
  settings.player.playerMode = at.PlayerMode.Disabled;
  const { display, notation } = settings;
  display.layoutMode = at.LayoutMode.Page;
  display.padding = [16, 0, 16, 0];
  display.systemPaddingTop = HEAD_ROOM;
  display.firstSystemPaddingTop = HEAD_ROOM;
  const { resources } = display;
  const color = (hex: string) => at.model.Color.fromJson(hex) as AlphaTab.model.Color;
  resources.mainGlyphColor = color("#eef2f6");
  resources.secondaryGlyphColor = color("#eef2f6");
  resources.staffLineColor = color("#6b7885");
  resources.barSeparatorColor = color("#93a0ad");
  resources.barNumberColor = color("#93a0ad");
  const { NotationElement } = at;
  for (const element of [
    NotationElement.ScoreTitle,
    NotationElement.TrackNames,
    NotationElement.GuitarTuning,
    NotationElement.EffectDynamics,
    NotationElement.EffectTempo,
    NotationElement.EffectCapo,
  ]) {
    notation.elements.set(element, false);
  }
  return settings;
}

function measure(view: ScoreView, lookup: AlphaTab.rendering.BoundsLookup): Layout {
  const systems: SystemBox[] = [];
  const systemOfBar: number[] = [];
  const paths: TimePath[] = [];
  const bars: Layout["bars"] = [];
  const written = view.parts[0].staves[0].bars.map(writtenSymbols);
  lookup.staffSystems.forEach((system, index) => {
    // alphaTab의 y는 줄 위쪽 여백을 뺀 자리이고, h에는 그 여백이 들어 있습니다.
    const top = system.realBounds.y - HEAD_ROOM;
    systems.push({ top, bottom: top + system.realBounds.h });
    const points: [number, number][] = [];
    for (const master of system.bars) {
      const { x, w } = master.realBounds;
      const info = view.bars[master.index];
      systemOfBar[master.index] = index;
      bars[master.index] = { left: x, right: x + w };
      const symbols = written[master.index];
      const beats = master.bars[0]?.beats ?? [];
      const drawn = beats
        .filter((beat) => symbols[beat.beat.index]?.notes.length > 0 || symbols.length > 1)
        .map((beat) => [symbols[beat.beat.index].time_sec, beat.onNotesX] as [number, number]);
      if (drawn.length === 0) drawn.push([info.start_sec, x + Math.min(16, w / 4)]);
      points.push(...drawn);
      const isLast = master === system.bars.at(-1);
      if (isLast) points.push([info.end_sec, x + w]);
    }
    paths.push(new TimePath(points));
  });
  const place = (bar: number, time: number) => {
    const system = systemOfBar[bar];
    return { x: paths[system].xAt(time), y: systems[system].top };
  };
  const chords = view.chords.map((chord, index) => {
    const info = view.bars[chord.bar];
    const time = info.start_sec + chord.place * (info.end_sec - info.start_sec);
    const { x, y } = place(chord.bar, time);
    return { key: `${index}`, x: x - 4, y: y + CHORD_TOP, text: chord.symbol };
  });
  const visible = chords.filter(({ x, y }, index) => {
    const next = chords[index + 1];
    return !next || next.y !== y || next.x - x > CLOSEST_CHORDS;
  });
  return {
    view,
    systems,
    systemOfBar,
    paths,
    bars,
    chords: [...visible, ...carriedChords(visible, systems, paths)],
    sections: view.sections.map(({ id, bar, label }) => {
      const { y } = place(bar, view.bars[bar].start_sec);
      return { key: id, x: bars[bar].left, y: y + 2, text: label };
    }),
  };
}

/** 줄이 바뀌어도 지금 코드를 알 수 있게, 앞 줄에서 이어지는 코드를 줄 처음에 한 번 더 적습니다. */
function carriedChords(chords: Label[], systems: SystemBox[], paths: TimePath[]): Label[] {
  return systems.flatMap(({ top, bottom }, index) => {
    const before = chords.findLast((chord) => chord.y < top);
    const x = paths[index].start - 4;
    const crowded = chords.some(
      (chord) => chord.y >= top && chord.y < bottom && chord.x - x < CARRIED_WIDTH,
    );
    if (!before || crowded) return [];
    return [{ key: `carried-${index}`, carried: true, x, y: top + CHORD_TOP, text: before.text }];
  });
}

function clamp(value: number, low: number, high: number): number {
  return Math.min(high, Math.max(low, value));
}
