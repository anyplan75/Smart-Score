// Copyright (c) 2026 anyplan75. All rights reserved.
import { useCallback, useEffect, useState } from "react";
import type { SessionState, SongSession } from "@/session/song-session";
import { fetchScore, ServerError } from "@/서버연결/api";
import type { Project, ScoreView, StemId } from "@/서버연결/types";
import type { Section } from "@/timing/sections";
import {
  changeSettings,
  type InstrumentSetup,
  STANDARD_SETUP,
  useDeviceSettings,
} from "@/설정/device-settings";
import { Button } from "./controls";
import { PartPicker, usablePart } from "./part-picker";
import { ScoreSettings } from "./score-settings";
import { ScoreSheet, type StageNotice } from "./score-sheet";
import { useNamedSections } from "./use-named-sections";

const PART_NAMES: Partial<Record<StemId, string>> = {
  guitar: "기타 타브",
  bass: "베이스 타브",
  piano: "건반",
};

interface Props {
  session: SongSession;
  state: SessionState;
  sections: readonly Section[];
  noticeRef: StageNotice;
  /** 미리 받아 둔 기타 악보. 없으면 열 때 받습니다. */
  cached: ScoreView | null;
  locked: boolean;
  large: boolean;
  onEnlarge: () => void;
}

export function ScorePanel({
  session,
  state,
  sections,
  noticeRef,
  cached,
  locked,
  large,
  onEnlarge,
}: Props) {
  const { engine } = session;
  const { project, grid, marks, looping } = state;
  const settings = useDeviceSettings();
  const [wanted, setWanted] = useState<StemId | "all">("guitar");
  const [opened, setOpened] = useState(false);
  const close = useCallback(() => setOpened(false), []);
  const single = usablePart(project, wanted === "all" ? "guitar" : wanted);
  const stem = wanted === "all" ? null : single;
  const setupKey = `${project.id}/${stem}`;
  const setup = settings.setups[setupKey] ?? STANDARD_SETUP;
  const part = wanted === "all" ? "all" : single;
  const fetched = useScore(project, part, setup, part === "guitar" ? cached : null);
  const { view: plain, error } = fetched;
  const view = useNamedSections(plain, sections);
  const unplayable = stem ? (view?.parts[0]?.unplayable ?? 0) : 0;

  const changeSetup = (change: Partial<InstrumentSetup>) =>
    changeSettings((current) => ({
      ...current,
      setups: { ...current.setups, [setupKey]: { ...setup, ...change } },
    }));

  if (!single) {
    return <p className="m-auto text-xl text-dim">악보에 적을 음이 없습니다.</p>;
  }
  return (
    <section aria-label="악보" className="flex min-h-0 flex-1 flex-col">
      {!large && (
        <div className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b border-line px-4 py-2">
          <PartPicker
            project={project}
            selected={stem}
            names={PART_NAMES}
            onSelect={setWanted}
            all={{ on: wanted === "all", onSelect: () => setWanted("all") }}
          />
          <div role="group" aria-label="구간 반복" className="flex gap-2">
            <Button
              disabled={locked}
              on={marks.a !== null}
              aria-label="여기를 A로"
              onClick={() => session.mark("a")}
            >
              A
            </Button>
            <Button
              disabled={locked}
              on={marks.b !== null}
              aria-label="여기를 B로"
              onClick={() => session.mark("b")}
            >
              B
            </Button>
            <Button
              on={looping}
              color="bg-solo"
              disabled={locked || marks.a === null || marks.b === null}
              onClick={() => session.setLooping(!looping)}
            >
              반복
            </Button>
          </div>
          <Button on={opened} onClick={() => setOpened((now) => !now)}>
            설정
          </Button>
          <Button
            onClick={() => {
              setOpened(false);
              onEnlarge();
            }}
          >
            크게
          </Button>
          {stem && setup.capo > 0 && <strong className="text-lg text-solo">카포 {setup.capo}</strong>}
          {unplayable > 0 && (
            <strong role="status" className="text-lg text-mute">
              연주 불가 {unplayable}개
            </strong>
          )}
        </div>
      )}
      <div className="relative flex min-h-0 flex-1 flex-col">
        {opened && <ScoreSettings stem={stem} setup={setup} onSetup={changeSetup} onClose={close} />}
        {error && (
          <p role="alert" className="m-auto text-xl text-mute">
            {error}
          </p>
        )}
        {!error && view && (
          <ScoreSheet
            view={view}
            grid={grid}
            engine={engine}
            turnBeats={settings.turnBeats}
            stage={settings.stage}
            noticeRef={noticeRef}
            zoom={settings.zoom}
          />
        )}
      </div>
    </section>
  );
}

function useScore(
  project: Project,
  part: StemId | "all" | null,
  { capo, tuning }: InstrumentSetup,
  cached: ScoreView | null,
) {
  const [result, setResult] = useState<{ view: ScoreView | null; error: string | null }>({
    view: cached,
    error: null,
  });
  const ready = cached && part === "guitar" && capo === 0 && tuning === "standard" ? cached : null;
  useEffect(() => {
    if (!part || ready) return;
    const abort = new AbortController();
    const stems = part === "all" ? project.performances.map((item) => item.stem_id) : [part];
    fetchScore(project.id, stems, capo, tuning, abort.signal)
      .then((view) => setResult({ view, error: null }))
      .catch((reason) => {
        if (abort.signal.aborted) return;
        const error = reason instanceof ServerError ? reason.message : "악보를 불러오지 못했습니다.";
        setResult({ view: null, error });
      });
    return () => abort.abort();
    // project는 고친 내용이 저장될 때마다 새 값으로 바뀝니다.
  }, [project, part, capo, tuning, ready]);
  return ready ? { view: ready, error: null } : result;
}
