// Copyright (c) 2026 anyplan75. All rights reserved.
import { useState } from "react";
import type { SessionState, SongSession } from "@/session/song-session";
import type { StageHost } from "@/stage/host";
import type { StageSnapshot } from "@/stage/messages";
import { neighbor } from "@/stage/names";
import type { Section } from "@/timing/sections";
import { Button } from "./controls";
import { SectionTools } from "./edit-tools";
import { QuickBar } from "./quick-bar";
import { useSectionEdits } from "./use-section-edits";

interface Props {
  session: SongSession;
  state: SessionState;
  sections: readonly Section[];
  host: StageHost;
  snapshot: StageSnapshot | null;
  locked: boolean;
  /** 구간을 더하고 고치는 버튼도 보일지 */
  editable: boolean;
  onOpenSong: (id: string) => void;
}

/** 리더의 퀵바. 평소에는 누르면 그 구간으로 가고, 편집을 켜면 누른 구간을 고칩니다. */
export function SectionBar(props: Props) {
  const { session, state, sections, host, snapshot, locked, editable, onOpenSong } = props;
  const { project } = state;
  const [editing, setEditing] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);
  const edits = useSectionEdits(session, state);
  const on = editing && editable;
  const marker = on ? project.song_form.find((item) => item.id === picked) : undefined;
  const next = snapshot ? neighbor(snapshot.setlist, project.id, 1) : null;
  const inSet = snapshot?.setlist.includes(project.id);

  return (
    <>
      <QuickBar
        sections={sections}
        player={session.engine}
        disabled={locked && !on}
        selected={marker?.id}
        onPick={(section) => {
          if (on) setPicked(section.id);
          else host.jump(section.name, section.time);
        }}
      >
        {on && (
          <Button className="h-16!" onClick={() => void edits.add().then(setPicked)}>
            여기에 추가
          </Button>
        )}
        {editable && (
          <Button
            on={on}
            color="bg-solo"
            className="h-16!"
            onClick={() => {
              setEditing(!editing);
              setPicked(null);
            }}
          >
            구간 편집
          </Button>
        )}
        {inSet && (
          <Button
            className="h-16!"
            disabled={locked || !next || !snapshot?.songs[next]}
            onClick={() => next && onOpenSong(next)}
          >
            다음 곡
          </Button>
        )}
      </QuickBar>
      {marker && (
        <div className="flex shrink-0 flex-wrap items-center gap-3 border-b border-line px-4 py-2">
          <SectionTools
            label={marker.label}
            onRename={(label) => edits.rename(marker.id, label)}
            onMove={(bars) => edits.move(marker.id, bars)}
            onDelete={() => edits.remove(marker.id)}
            onClose={() => setPicked(null)}
          />
        </div>
      )}
    </>
  );
}
