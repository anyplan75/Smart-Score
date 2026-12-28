// Copyright (c) 2026 anyplan75. All rights reserved.
import { useEffect, useState } from "react";
import * as changes from "@/session/changes";
import type { SessionState, SongSession } from "@/session/song-session";
import type { StemId } from "@/서버연결/types";
import { Button, isTyping } from "./controls";
import { ChordTools, NoteTools, SectionTools, SongTools } from "./edit-tools";
import { PartPicker, usablePart } from "./part-picker";
import { type NoteMoves, PianoRoll, type Selected } from "./piano-roll";
import { useSectionEdits } from "./use-section-edits";

const ZOOMS = [30, 60, 110, 200, 360];
const TOOL_ROW = "flex flex-wrap items-center gap-x-5 gap-y-2 px-4 py-2";
const NOTHING: Selected = { kind: "none" };

interface Props {
  session: SongSession;
  state: SessionState;
}

export function NoteEditor({ session, state }: Props) {
  const { project, grid, canUndo, canRedo } = state;
  const { engine } = session;
  const [wanted, setWanted] = useState<StemId>("guitar");
  const [zoom, setZoom] = useState(2);
  const [picked, setSelected] = useState<Selected>(NOTHING);
  const [resetting, setResetting] = useState(false);
  const stem = usablePart(project, wanted);
  const selected = stillThere(picked, state, stem);
  const pristine = changes.isPristine(project.edits);

  const move = (moves: NoteMoves) =>
    stem ? session.edit((edits) => changes.moveNotes(edits, stem, moves)) : Promise.resolve();

  const remove = () => {
    if (selected.kind !== "notes" || !stem) return;
    const ids = [...selected.ids];
    setSelected(NOTHING);
    void session.edit((edits) => changes.deleteNotes(edits, stem, ids));
  };

  const nudge = (semitones: number, seconds: number) => {
    if (selected.kind !== "notes") return;
    void move(new Map([...selected.ids].map((id) => [id, { semitones, seconds }])));
  };

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (isTyping(event.target)) return;
      if (event.key === "Delete" || event.key === "Backspace") remove();
      else if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === "z") {
        event.preventDefault();
        if (event.shiftKey) session.redo();
        else session.undo();
      }
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  });

  const sections = useSectionEdits(session, state);
  const addSection = () => void sections.add().then((id) => id && setSelected({ kind: "section", id }));

  return (
    <section aria-label="수정" className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line px-4 py-2">
        <PartPicker
          project={project}
          selected={stem}
          onSelect={(id) => {
            setWanted(id);
            setSelected(NOTHING);
          }}
        />
        <span className="flex-1" />
        <Button disabled={zoom === 0} onClick={() => setZoom(zoom - 1)}>
          축소
        </Button>
        <Button disabled={zoom === ZOOMS.length - 1} onClick={() => setZoom(zoom + 1)}>
          확대
        </Button>
        <Button disabled={!canUndo} onClick={() => session.undo()}>
          되돌리기
        </Button>
        <Button disabled={!canRedo} onClick={() => session.redo()}>
          다시 실행
        </Button>
        <Button
          disabled={pristine}
          className={resetting ? "bg-mute! text-stage" : ""}
          onBlur={() => setResetting(false)}
          onClick={() => {
            if (resetting) void session.edit(changes.clearEdits);
            setResetting(!resetting);
          }}
        >
          {resetting ? "모두 원래대로" : "원래대로"}
        </Button>
      </div>
      {/* 고른 것에 따라 줄 높이가 바뀌면 끌던 음표가 손가락 밑에서 밀리므로, 곡 도구의 자리를 늘 남겨 둡니다. */}
      <div className="relative shrink-0 border-b border-line">
        <div className={`${TOOL_ROW} ${selected.kind === "none" ? "" : "invisible"}`}>
          <SongTools session={session} state={state} onAddSection={addSection} />
        </div>
        <div className={`${TOOL_ROW} absolute inset-0 ${selected.kind === "none" ? "hidden" : ""}`}>
          {selected.kind === "notes" && (
            <NoteTools
              count={selected.ids.size}
              drums={stem === "drums"}
              onNudge={nudge}
              onDelete={remove}
              onClose={() => setSelected(NOTHING)}
            />
          )}
          {selected.kind === "chord" && (
            <ChordTools
              key={`${selected.index}/${project.chords[selected.index].symbol}`}
              symbol={project.chords[selected.index].symbol}
              onSave={(symbol) =>
                void session.edit((edits) => changes.renameChord(edits, selected.index, symbol))
              }
              onClose={() => setSelected(NOTHING)}
            />
          )}
          {selected.kind === "section" && (
            <SectionTools
              label={project.song_form.find((item) => item.id === selected.id)?.label ?? ""}
              onRename={(label) => sections.rename(selected.id, label)}
              onMove={(bars) => sections.move(selected.id, bars)}
              onDelete={() => {
                sections.remove(selected.id);
                setSelected(NOTHING);
              }}
              onClose={() => setSelected(NOTHING)}
            />
          )}
        </div>
      </div>
      {stem && (
        <PianoRoll
          key={stem}
          project={project}
          stem={stem}
          grid={grid}
          engine={engine}
          zoom={ZOOMS[zoom]}
          selected={selected}
          onSelect={setSelected}
          onMove={move}
        />
      )}
    </section>
  );
}

/** 되돌리기로 없어진 것은 고른 상태에서도 뺍니다. */
function stillThere(selected: Selected, state: SessionState, stem: StemId | null): Selected {
  const { project } = state;
  if (selected.kind === "chord") return project.chords[selected.index] ? selected : NOTHING;
  if (selected.kind === "section") {
    return project.song_form.some((item) => item.id === selected.id) ? selected : NOTHING;
  }
  if (selected.kind === "notes") {
    const part = project.performances.find((item) => item.stem_id === stem);
    const ids = new Set(part?.notes.filter((note) => selected.ids.has(note.id)).map((note) => note.id));
    if (ids.size === selected.ids.size) return selected;
    return ids.size > 0 ? { kind: "notes", ids } : NOTHING;
  }
  return selected;
}
