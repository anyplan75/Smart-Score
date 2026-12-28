// Copyright (c) 2026 anyplan75. All rights reserved.
import { useEffect, useState } from "react";
import type { BandEngine } from "@/audio/engine";
import type { BeatGrid } from "@/timing/beat-grid";
import { fetchScore, ServerError } from "@/서버연결/api";
import type { Project, ScoreView, StemId, TuningName } from "@/서버연결/types";
import {
  changeSettings,
  type InstrumentSetup,
  MAX_TURN_BEATS,
  STANDARD_SETUP,
  useDeviceSettings,
} from "@/설정/device-settings";
import { Select, Stepper } from "./controls";
import { PartPicker, usablePart } from "./part-picker";
import { ScoreSheet } from "./score-sheet";

const HIGHEST_CAPO = 7;
const TUNINGS: Partial<Record<StemId, readonly (readonly [TuningName, string])[]>> = {
  guitar: [
    ["standard", "표준"],
    ["half_down", "반음 내림"],
    ["whole_down", "온음 내림"],
    ["drop_d", "드롭 D"],
    ["drop_c", "드롭 C"],
    ["dadgad", "DADGAD"],
  ],
  bass: [
    ["standard", "표준"],
    ["half_down", "반음 내림"],
    ["whole_down", "온음 내림"],
    ["drop_d", "드롭 D"],
    ["drop_c", "드롭 C"],
    ["five", "5현"],
  ],
};

interface Props {
  project: Project;
  grid: BeatGrid;
  engine: BandEngine;
}

export function ScorePanel({ project, grid, engine }: Props) {
  const settings = useDeviceSettings();
  const [wanted, setWanted] = useState<StemId>("guitar");
  const stem = usablePart(project, wanted);
  const setupKey = `${project.id}/${stem}`;
  const setup = settings.setups[setupKey] ?? STANDARD_SETUP;
  const { view, error } = useScore(project, stem, setup);
  const tunings = stem ? TUNINGS[stem] : undefined;
  const unplayable = view?.parts[0]?.unplayable ?? 0;

  const changeSetup = (change: Partial<InstrumentSetup>) =>
    changeSettings((current) => ({
      ...current,
      setups: { ...current.setups, [setupKey]: { ...setup, ...change } },
    }));

  if (!stem) {
    return <p className="m-auto text-xl text-dim">악보에 적을 음이 없습니다.</p>;
  }
  return (
    <section aria-label="악보" className="flex min-h-0 flex-1 flex-col">
      <div className="flex shrink-0 flex-wrap items-center gap-x-5 gap-y-2 border-b border-line px-4 py-2">
        <PartPicker project={project} selected={stem} onSelect={setWanted} />
        {tunings && (
          <>
            <Stepper
              label="카포"
              width="w-8"
              value={setup.capo}
              down={{
                label: "카포 내리기",
                disabled: setup.capo <= 0,
                onClick: () => changeSetup({ capo: setup.capo - 1 }),
              }}
              up={{
                label: "카포 올리기",
                disabled: setup.capo >= HIGHEST_CAPO,
                onClick: () => changeSetup({ capo: setup.capo + 1 }),
              }}
            />
            <Select
              label="조율"
              value={setup.tuning}
              options={tunings}
              onChange={(tuning) => changeSetup({ tuning })}
            />
          </>
        )}
        <Stepper
          label="먼저 넘김"
          width="w-12"
          value={`${settings.turnBeats}박`}
          down={{
            label: "늦게 넘기기",
            disabled: settings.turnBeats <= 0,
            onClick: () => changeSettings((now) => ({ ...now, turnBeats: now.turnBeats - 1 })),
          }}
          up={{
            label: "일찍 넘기기",
            disabled: settings.turnBeats >= MAX_TURN_BEATS,
            onClick: () => changeSettings((now) => ({ ...now, turnBeats: now.turnBeats + 1 })),
          }}
        />
        {unplayable > 0 && (
          <strong role="status" className="text-lg text-mute">
            연주 불가 {unplayable}개
          </strong>
        )}
      </div>
      {error && (
        <p role="alert" className="m-auto text-xl text-mute">
          {error}
        </p>
      )}
      {!error && view && (
        <ScoreSheet view={view} grid={grid} engine={engine} turnBeats={settings.turnBeats} />
      )}
    </section>
  );
}

function useScore(project: Project, stem: StemId | null, { capo, tuning }: InstrumentSetup) {
  const [result, setResult] = useState<{ view: ScoreView | null; error: string | null }>({
    view: null,
    error: null,
  });
  useEffect(() => {
    if (!stem) return;
    const abort = new AbortController();
    fetchScore(project.id, stem, capo, tuning, abort.signal)
      .then((view) => setResult({ view, error: null }))
      .catch((reason) => {
        if (abort.signal.aborted) return;
        const error = reason instanceof ServerError ? reason.message : "악보를 불러오지 못했습니다.";
        setResult({ view: null, error });
      });
    return () => abort.abort();
    // project는 고친 내용이 저장될 때마다 새 값으로 바뀝니다.
  }, [project, stem, capo, tuning]);
  return result;
}
