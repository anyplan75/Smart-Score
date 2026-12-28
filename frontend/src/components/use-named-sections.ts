// Copyright (c) 2026 anyplan75. All rights reserved.
import { useMemo } from "react";
import type { Section } from "@/timing/sections";
import type { ScoreView } from "@/서버연결/types";

/** 악보에 적는 구간 이름도 버튼과 똑같이 V1, Chorus 2처럼 적습니다. */
export function useNamedSections(view: ScoreView | null, sections: readonly Section[]): ScoreView | null {
  return useMemo(() => {
    if (!view) return null;
    const names = new Map(sections.map((section) => [section.id, section.name]));
    return {
      ...view,
      sections: view.sections.map((item) => ({ ...item, label: names.get(item.id) ?? item.label })),
    };
  }, [view, sections]);
}
