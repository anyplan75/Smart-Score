// Copyright (c) 2026 anyplan75. All rights reserved.
import type * as AlphaTab from "@coderline/alphatab";
import type { ScoreView } from "@/서버연결/types";
import { type AlphaTabModule, FONT_DIRECTORY } from "./alphatab";
import { buildScore, writtenSymbols } from "./build-score";
import { type Span, TimePath } from "./pages";
import { PALETTES, type Palette } from "./palette";

// 줄마다 위쪽에 구간 이름과 코드를 적을 자리(화면 픽셀). 첫 줄 오른쪽 끝 악보 바로 위에는
// alphaTab 표기가 그려집니다. 허락 없이 가리거나 지우면 안 되므로 그 자리는 비워 둡니다.
// https://alphatab.net/docs/attribution
export const HEAD_ROOM = 64;
// 코드가 이보다 가까이 이어지면 뒤의 코드만 적습니다(화면 픽셀).
const CLOSEST_CHORDS = 14;
// 이어지는 코드를 적는 데 필요한 폭(화면 픽셀)
const CARRIED_WIDTH = 72;
const CHORD_TOP = 26;
const LARGEST_SCALE = 1.15;
const SMALLEST_PAGE_SCALE = 0.6;
const SMALLEST_STRIP_SCALE = 0.35;
// alphaTab 표기의 폭보다 넉넉한 폭(확대하지 않았을 때의 픽셀)
const MARK_WIDTH = 72;
const TAB_FONT = "Arial, sans-serif";

export interface Label {
  key: string;
  /** 앞 줄에서 이어지는 코드 */
  carried?: boolean;
  x: number;
  y: number;
  text: string;
}

/** 마디를 흐리게 할 때 덮는 자리 */
export interface Cover {
  bar: number;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface Layout {
  view: ScoreView;
  /** 그린 크기의 배율 */
  scale: number;
  /** 더 키우면 연주하는 줄이 화면 밖으로 잘리는 크기인지 */
  largest: boolean;
  /** 줄이 없이 옆으로 길게 이어지는 악보 */
  strip: boolean;
  systems: Span[];
  /** 마디마다 몇 번째 줄에 있는지 */
  systemOfBar: number[];
  paths: TimePath[];
  bars: Span[];
  covers: Cover[];
  chords: Label[];
  sections: Label[];
  /** 악기마다 첫 보표의 세로 위치 */
  partTops: number[];
}

/** alphaTab은 그리는 일만 맡습니다. 소리와 재생 위치는 이 앱의 재생 시계만 씁니다. */
export class Sheet {
  private readonly at: AlphaTabModule;
  private readonly api: AlphaTab.AlphaTabApi;
  private readonly frame: HTMLElement;
  private readonly resize: ResizeObserver;
  private view: ScoreView | null = null;
  private strip = false;
  private zoom = 1;
  private largest = false;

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
      // 악기를 빠르게 바꾸면 앞서 그리던 악보의 결과가 늦게 올 수 있습니다. 지금 악보의 것만 씁니다.
      if (!view || !lookup || !matches(view, lookup, this.strip) || this.fit(lookup)) return;
      const { scale } = this.api.settings.display;
      onLayout({ ...measure(view, lookup, this.strip, scale), scale, largest: this.largest });
    });
    this.resize = new ResizeObserver(() => {
      // 화면이 커지면 옆으로 길게 그리던 악보도 다시 여러 줄로 그릴 수 있습니다.
      if (this.view && this.api.boundsLookup) this.show(this.view);
    });
    this.resize.observe(frame);
  }

  /** zoom은 화면에 맞춘 크기에 곱하는 배율입니다. */
  show(view: ScoreView, palette?: Palette, zoom = this.zoom): void {
    this.view = view;
    this.zoom = zoom;
    if (palette) this.paint(palette);
    // 여러 악기를 함께 그리면 한 줄이 화면만큼 높아서 두 줄이 들어가지 않습니다.
    this.setStrip(view.parts.length > 1);
    this.draw();
  }

  destroy(): void {
    this.resize.disconnect();
    this.api.destroy();
  }

  private palette: Palette = "normal";

  private draw(): void {
    if (!this.view) return;
    this.api.updateSettings();
    const score = buildScore(this.at, this.view, this.api.settings, PALETTES[this.palette].fret);
    this.api.renderScore(
      score,
      score.tracks.map((track) => track.index),
    );
  }

  private paint(palette: Palette): void {
    this.palette = palette;
    const { resources } = this.api.settings.display;
    const color = (hex: string) => this.at.model.Color.fromJson(hex) as AlphaTab.model.Color;
    const { ink, staff, bar } = PALETTES[palette];
    resources.mainGlyphColor = color(ink);
    resources.secondaryGlyphColor = color(ink);
    resources.staffLineColor = color(staff);
    resources.barSeparatorColor = color(bar);
    resources.barNumberColor = color(bar);
    const { Font, FontStyle, FontWeight } = this.at.model;
    resources.tablatureFont =
      palette === "contrast"
        ? new Font(TAB_FONT, 16, FontStyle.Plain, FontWeight.Bold)
        : new Font(TAB_FONT, 14, FontStyle.Plain, FontWeight.Regular);
  }

  private setStrip(strip: boolean): void {
    this.strip = strip;
    this.api.settings.display.layoutMode = strip ? this.at.LayoutMode.Horizontal : this.at.LayoutMode.Page;
    this.reserveHead();
  }

  /** 줄 위쪽 자리를 비웁니다. 옆으로 긴 악보는 줄 여백을 쓰지 않아 종이 여백으로 비웁니다. */
  private reserveHead(): void {
    const { display } = this.api.settings;
    // 줄 여백은 확대에 맞춰 커지지만 종이 여백은 그대로입니다.
    const head = HEAD_ROOM / display.scale;
    display.padding = [16, this.strip ? HEAD_ROOM : 0, 16, 0];
    display.systemPaddingTop = this.strip ? 0 : head;
    display.firstSystemPaddingTop = this.strip ? 0 : head;
  }

  /**
   * 넘길 때 연주 중인 곳이 남도록 크기를 맞춥니다. 여러 줄이면 두 줄이, 옆으로 길면 전체 높이가
   * 들어가게 합니다. 두 줄이 들어가지 않는 작은 화면에서는 옆으로 길게 그립니다. 다시 그리면 true입니다.
   */
  private fit(lookup: AlphaTab.rendering.BoundsLookup): boolean {
    const tallest = Math.max(...lookup.staffSystems.map((system) => notesHeight(system, this.strip)));
    const { display } = this.api.settings;
    const room = this.frame.clientHeight / (this.strip ? 1 : 2) - HEAD_ROOM;
    const wanted = (display.scale * room) / tallest;
    const drawnLargest = display.scale <= SMALLEST_PAGE_SCALE * Math.max(1, this.zoom);
    if (!this.strip && wanted < SMALLEST_PAGE_SCALE && drawnLargest) {
      this.setStrip(true);
      this.draw();
      return true;
    }
    const smallest = this.strip ? SMALLEST_STRIP_SCALE : SMALLEST_PAGE_SCALE;
    const fitted = Math.min(LARGEST_SCALE, Math.max(smallest, wanted)) * this.zoom;
    // 직접 키우더라도 연주하는 한 줄은 위아래가 잘리지 않아야 합니다.
    const limit = this.strip ? wanted : (display.scale * (this.frame.clientHeight - HEAD_ROOM)) / tallest;
    this.largest = this.zoom > 1 && fitted >= limit;
    const scale = Math.floor(Math.min(fitted, Math.max(limit, smallest)) * 20) / 20;
    if (Math.abs(scale - display.scale) < 0.049) return false;
    // 크기를 바꾸면 줄 나눔이 달라져 높이도 조금 변하므로, 커지는 쪽은 여유가 있을 때만 바꿉니다.
    if (scale > display.scale && scale - display.scale < 0.12) return false;
    display.scale = scale;
    this.reserveHead();
    this.api.updateSettings();
    this.api.render();
    return true;
  }
}

function matches(view: ScoreView, lookup: AlphaTab.rendering.BoundsLookup, strip: boolean): boolean {
  const { staffSystems } = lookup;
  const staves = view.parts.map((part) => (part.strings.length > 0 ? 2 : part.staves.length));
  return (
    staffSystems.length > 0 &&
    (!strip || staffSystems.length === 1) &&
    staffSystems.reduce((count, system) => count + system.bars.length, 0) === view.bars.length &&
    staffSystems[0].bars[0].bars.length === staves.reduce((sum, count) => sum + count, 0)
  );
}

/** 위쪽 자리를 뺀 한 줄의 높이. 줄 여백으로 자리를 비웠을 때만 alphaTab의 높이에 그 자리가 들어 있습니다. */
function notesHeight(system: AlphaTab.rendering.StaffSystemBounds, strip: boolean): number {
  return system.realBounds.h - (strip ? 0 : HEAD_ROOM);
}

function createSettings(at: AlphaTabModule): AlphaTab.Settings {
  const settings = new at.Settings();
  settings.core.fontDirectory = FONT_DIRECTORY;
  settings.core.engine = "svg";
  settings.core.enableLazyLoading = false;
  settings.player.playerMode = at.PlayerMode.Disabled;
  const { notation } = settings;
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

function measure(
  view: ScoreView,
  lookup: AlphaTab.rendering.BoundsLookup,
  strip: boolean,
  scale: number,
): Omit<Layout, "scale" | "largest"> {
  const systems: Span[] = [];
  const systemOfBar: number[] = [];
  const paths: TimePath[] = [];
  const bars: Span[] = [];
  const covers: Cover[] = [];
  const partTops: number[] = [];
  const written = view.parts.map((part) => part.staves.map((staff) => staff.bars.map(writtenSymbols)));
  lookup.staffSystems.forEach((system, index) => {
    // alphaTab의 y는 위쪽 자리를 지난 뒤의 위치입니다.
    const top = system.realBounds.y - HEAD_ROOM;
    const bottom = system.realBounds.y + notesHeight(system, strip);
    systems.push({ from: top, to: bottom });
    const points = new Map<number, number>();
    for (const master of system.bars) {
      const { x, w } = master.realBounds;
      const info = view.bars[master.index];
      systemOfBar[master.index] = index;
      bars[master.index] = { from: x, to: x + w };
      let drawn = 0;
      for (const { beats } of master.bars) {
        for (const beat of beats) {
          const staff = beat.beat.voice.bar.staff;
          const symbols = written[staff.track.index][staff.index][master.index];
          const symbol = symbols[beat.beat.index];
          // 온쉼표는 마디 가운데에 그려져서 시각과 맞지 않습니다.
          if (!symbol || (symbols.length === 1 && symbol.notes.length === 0)) continue;
          const known = points.get(symbol.time_sec);
          points.set(symbol.time_sec, Math.min(known ?? Infinity, beat.onNotesX));
          drawn++;
        }
      }
      if (drawn === 0) points.set(info.start_sec, x + Math.min(16, w / 4));
      if (master === system.bars.at(-1)) points.set(info.end_sec, x + w);

      // 구간 이름과 코드도 함께 흐려지도록 줄 맨 위부터 덮습니다.
      const cover = { bar: master.index, x, y: top, width: w, height: bottom - top };
      if (index > 0) {
        covers.push(cover);
        continue;
      }
      // alphaTab 표기가 있을 수 있는 자리(첫 보표 위 오른쪽 끝)는 덮지 않습니다.
      const mark = Math.min(w, MARK_WIDTH * scale);
      const staffTop = Math.max(top + HEAD_ROOM, master.bars[0].visualBounds.y);
      covers.push(
        { ...cover, width: w - mark },
        { ...cover, x: x + w - mark, width: mark, height: HEAD_ROOM },
        { ...cover, x: x + w - mark, y: staffTop, width: mark, height: bottom - staffTop },
      );
    }
    if (index === 0) {
      for (const { beats, visualBounds } of system.bars[0].bars) {
        const track = beats[0]?.beat.voice.bar.staff.track.index;
        if (track !== undefined) partTops[track] ??= visualBounds.y;
      }
    }
    let furthest = -Infinity;
    paths.push(
      new TimePath(
        [...points]
          .sort(([a], [b]) => a - b)
          .filter(([, x]) => {
            if (x < furthest) return false;
            furthest = x;
            return true;
          }),
      ),
    );
  });
  const place = (bar: number, time: number) => {
    const system = systemOfBar[bar];
    return { x: paths[system].xAt(time), y: systems[system].from };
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
    strip,
    systems,
    systemOfBar,
    paths,
    bars,
    covers,
    chords: [...visible, ...carriedChords(visible, systems, paths)],
    sections: view.sections.map(({ id, bar, label }) => {
      const { y } = place(bar, view.bars[bar].start_sec);
      return { key: id, x: bars[bar].from, y: y + 2, text: label };
    }),
    partTops,
  };
}

/** 줄이 바뀌어도 지금 코드를 알 수 있게, 앞 줄에서 이어지는 코드를 줄 처음에 한 번 더 적습니다. */
function carriedChords(chords: Label[], systems: Span[], paths: TimePath[]): Label[] {
  return systems.flatMap(({ from, to }, index) => {
    const before = chords.findLast((chord) => chord.y < from);
    const x = paths[index].start - 4;
    const crowded = chords.some((chord) => chord.y >= from && chord.y < to && chord.x - x < CARRIED_WIDTH);
    if (!before || crowded) return [];
    return [{ key: `carried-${index}`, carried: true, x, y: from + CHORD_TOP, text: before.text }];
  });
}
