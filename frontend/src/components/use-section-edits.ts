// Copyright (c) 2026 anyplan75. All rights reserved.
import * as changes from "@/session/changes";
import type { SessionState, SongSession } from "@/session/song-session";
import type { SongFormMarker } from "@/서버연결/types";

/** 구간을 더하고 고칩니다. 수정 화면과 퀵바가 같은 곡 자료를 고칩니다. */
export function useSectionEdits(session: SongSession, { grid }: SessionState) {
  const change = (id: string, edit: (section: SongFormMarker) => SongFormMarker | null) =>
    void session.edit((edits, current) =>
      changes.changeSections(edits, current, (sections) =>
        sections.flatMap((section) => {
          if (section.id !== id) return [section];
          const changed = edit(section);
          return changed ? [changed] : [];
        }),
      ),
    );

  return {
    /** 지금 마디에 구간을 만들고 그 번호를 돌려줍니다. */
    add: async (): Promise<string | null> => {
      const bar = grid.bars[Math.max(0, grid.barAt(session.engine.position()))];
      if (!bar) return null;
      const id = crypto.randomUUID().slice(0, 12);
      await session.edit((edits, current) =>
        changes.changeSections(edits, current, (sections) => [
          ...sections.filter((section) => Math.abs(section.time_sec - bar.start) > 0.05),
          { id, cue_id: null, time_sec: bar.start, label: "Verse" },
        ]),
      );
      return id;
    },
    rename: (id: string, label: string) => change(id, (section) => ({ ...section, label })),
    move: (id: string, bars: number) =>
      change(id, (section) => {
        const target = grid.bars[grid.barAt(section.time_sec) + bars];
        return target ? { ...section, time_sec: target.start } : section;
      }),
    remove: (id: string) => change(id, () => null),
  };
}
