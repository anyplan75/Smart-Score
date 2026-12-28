// Copyright (c) 2026 anyplan75. All rights reserved.
import { useState } from "react";
import {
  ACTION_NAMES,
  assign,
  DEFAULT_PEDAL,
  inputName,
  PEDAL_ACTIONS,
  type PedalAction,
  type PedalMap,
  remove,
} from "@/controls/pedal";
import { openMidi, useMidi, useNextInput } from "@/controls/use-pedal";
import { changeSettings, useDeviceSettings } from "@/설정/device-settings";
import { Button } from "./controls";

/** 블루투스 페달과 MIDI 페달에 동작을 맡깁니다. 이 기기에만 저장합니다. */
export function PedalSettings() {
  const { pedal } = useDeviceSettings();
  const [waiting, setWaiting] = useState<PedalAction | null>(null);
  const save = (map: PedalMap) => changeSettings((now) => ({ ...now, pedal: map }));

  useNextInput(waiting !== null, (input) => {
    if (waiting) save(assign(pedal, waiting, input));
    setWaiting(null);
  });

  return (
    <div className="flex flex-col gap-4">
      {PEDAL_ACTIONS.map((action) => (
        <div key={action} role="group" aria-label={ACTION_NAMES[action]} className="flex flex-col gap-2">
          <div className="flex items-center justify-between">
            <strong className="text-lg">{ACTION_NAMES[action]}</strong>
            <Button
              on={waiting === action}
              color="bg-solo"
              onClick={() => setWaiting(waiting === action ? null : action)}
            >
              {waiting === action ? "페달을 밟으세요" : "등록"}
            </Button>
          </div>
          <ul className="flex flex-wrap gap-2">
            {pedal[action].map((input) => (
              <li key={input}>
                <button
                  type="button"
                  aria-label={`${inputName(input)} 빼기`}
                  onClick={() => save(remove(pedal, input))}
                  className="h-11 rounded-lg border border-line px-3 text-base font-bold"
                >
                  {inputName(input)} <span aria-hidden>×</span>
                </button>
              </li>
            ))}
          </ul>
        </div>
      ))}
      <Button onClick={() => save(DEFAULT_PEDAL)}>처음 설정으로</Button>
      <MidiSettings />
    </div>
  );
}

function MidiSettings() {
  const midi = useMidi();
  const open = () => {
    changeSettings((now) => ({ ...now, midi: true }));
    void openMidi();
  };
  return (
    <div role="group" aria-label="MIDI" className="flex flex-col gap-2 border-t border-line pt-4">
      <div className="flex items-center justify-between">
        <strong className="text-lg">MIDI 페달</strong>
        {(midi.state === "off" || midi.state === "refused") && <Button onClick={open}>켜기</Button>}
        {midi.state === "on" && <span className="text-lg font-bold text-play">켜짐</span>}
      </div>
      <p role="status" className="text-base text-dim">
        {midi.state === "unsupported" &&
          "이 화면에서는 MIDI 페달을 쓸 수 없습니다. HTTPS 접속과 크롬·엣지가 필요하고, 아이폰과 아이패드는 지원하지 않습니다. 키보드 방식 페달은 쓸 수 있습니다."}
        {midi.state === "asking" && "브라우저가 묻는 창에서 허용을 눌러 주세요."}
        {midi.state === "refused" && "MIDI를 허용하지 않았습니다. 주소창의 사이트 설정에서 허용해 주세요."}
        {midi.state === "on" && (midi.devices.join(", ") || "연결된 MIDI 기기가 없습니다.")}
      </p>
    </div>
  );
}
