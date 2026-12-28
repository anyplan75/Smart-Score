// Copyright (c) 2026 anyplan75. All rights reserved.

/** 악보 색. contrast는 무대에서 쓰는 고대비 색입니다. */
export type Palette = "normal" | "contrast";

export const PALETTES = {
  normal: {
    stage: "#0b0d10",
    ink: "#eef2f6",
    staff: "#6b7885",
    bar: "#93a0ad",
    chord: "#35d07f",
    fret: null,
  },
  contrast: {
    stage: "#000000",
    ink: "#ffffff",
    staff: "#a9b6c3",
    bar: "#ffffff",
    chord: "#7dff4d",
    fret: "#ffe500",
  },
} as const;

/** 현재 마디의 형광 바탕과 진행 막대. 막대가 지나갈 때도 흰 음표가 보이는 색입니다. */
export const BAR_LIGHT = "rgb(212 255 58 / 0.2)";
export const BEAT_BAR = "#ff4d00";
