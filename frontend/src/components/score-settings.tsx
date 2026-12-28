// Copyright (c) 2026 anyplan75. All rights reserved.
import { useEffect } from "react";
import type { StemId, TuningName } from "@/서버연결/types";
import {
  changeSettings,
  type InstrumentSetup,
  MAX_TURN_BEATS,
  ZOOMS,
  type StageSettings,
  useDeviceSettings,
} from "@/설정/device-settings";
import { Button, Select, Stepper } from "./controls";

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
const STAGE_NAMES: readonly (readonly [keyof StageSettings, string])[] = [
  ["bar", "현재 마디 강조"],
  ["focus", "집중 모드"],
  ["notice", "전환 예고"],
  ["lights", "박자 표시등"],
  ["contrast", "고대비 모드"],
];

interface Props {
  /** 악기를 하나만 볼 때 그 악기 */
  stem: StemId | null;
  setup: InstrumentSetup;
  onSetup: (change: Partial<InstrumentSetup>) => void;
  onClose: () => void;
}

/** 악보 화면 설정. 악보 오른쪽 위의 alphaTab 표기를 가리지 않게 왼쪽에 띄웁니다. */
export function ScoreSettings({ stem, setup, onSetup, onClose }: Props) {
  const { stage, turnBeats, zoom } = useDeviceSettings();
  const size = Math.max(0, ZOOMS.indexOf(zoom));
  const tunings = stem ? TUNINGS[stem] : undefined;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const turn = (beats: number) => changeSettings((now) => ({ ...now, turnBeats: beats }));
  const resize = (index: number) => changeSettings((now) => ({ ...now, zoom: ZOOMS[index] }));
  return (
    <section
      aria-label="악보 설정"
      className="absolute inset-y-0 left-0 z-10 flex w-80 flex-col gap-2 overflow-y-auto border-r border-line bg-panel p-4"
    >
      {STAGE_NAMES.map(([key, name]) => (
        <Button
          key={key}
          on={stage[key]}
          color="bg-play"
          className="flex w-full items-center justify-between"
          onClick={() =>
            changeSettings((now) => ({ ...now, stage: { ...now.stage, [key]: !now.stage[key] } }))
          }
        >
          {name}
          <span aria-hidden>{stage[key] ? "켬" : "끔"}</span>
        </Button>
      ))}
      <Row>
        <Stepper
          label="먼저 넘김"
          width="w-12"
          value={`${turnBeats}박`}
          down={{ label: "늦게 넘기기", disabled: turnBeats <= 0, onClick: () => turn(turnBeats - 1) }}
          up={{
            label: "일찍 넘기기",
            disabled: turnBeats >= MAX_TURN_BEATS,
            onClick: () => turn(turnBeats + 1),
          }}
        />
      </Row>
      <Row>
        <Stepper
          label="악보 크기"
          width="w-14"
          value={`${Math.round(zoom * 100)}%`}
          down={{ label: "악보 작게", disabled: size <= 0, onClick: () => resize(size - 1) }}
          up={{
            label: "악보 크게",
            disabled: size >= ZOOMS.length - 1,
            onClick: () => resize(size + 1),
          }}
        />
      </Row>
      {tunings && (
        <>
          <Row>
            <Stepper
              label="카포"
              width="w-12"
              value={setup.capo}
              down={{
                label: "카포 내리기",
                disabled: setup.capo <= 0,
                onClick: () => onSetup({ capo: setup.capo - 1 }),
              }}
              up={{
                label: "카포 올리기",
                disabled: setup.capo >= HIGHEST_CAPO,
                onClick: () => onSetup({ capo: setup.capo + 1 }),
              }}
            />
          </Row>
          <Row>
            <span aria-hidden className="text-base font-bold text-dim">
              조율
            </span>
            <Select
              label="조율"
              value={setup.tuning}
              options={tunings}
              onChange={(tuning) => onSetup({ tuning })}
            />
          </Row>
        </>
      )}
      <Button className="mt-auto" onClick={onClose}>
        닫기
      </Button>
    </section>
  );
}

function Row({ children }: { children: React.ReactNode }) {
  return <div className="flex items-center justify-between pt-2">{children}</div>;
}
