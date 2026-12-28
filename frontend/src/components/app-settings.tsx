// Copyright (c) 2026 anyplan75. All rights reserved.
"use client";

import { useEffect, useState } from "react";
import {
  fetchLicenses,
  type LicenseCatalog,
  type RuntimeStatus,
  saveRuntime,
  ServerError,
} from "@/서버연결/api";
import { Button } from "./controls";

const CHOICES: readonly (readonly [RuntimeStatus["choice"], string])[] = [
  ["auto", "자동"],
  ["precision", "고속 정밀"],
  ["compat", "일반 호환"],
];

interface Props {
  runtime: RuntimeStatus | null;
  onRuntime: (runtime: RuntimeStatus) => void;
  onClose: () => void;
  onFail: (message: string) => void;
}

/** 설정: 처리 모드와 정보 및 라이선스 */
export function AppSettings({ runtime, onRuntime, onClose, onFail }: Props) {
  const [tab, setTab] = useState<"mode" | "license">("mode");
  const [licenses, setLicenses] = useState<LicenseCatalog | null>(null);

  useEffect(() => {
    if (tab !== "license" || licenses) return;
    fetchLicenses()
      .then(setLicenses)
      .catch((reason) =>
        onFail(reason instanceof ServerError ? reason.message : "라이선스를 읽지 못했습니다."),
      );
  }, [tab, licenses, onFail]);

  const choose = (choice: RuntimeStatus["choice"]) => {
    saveRuntime(choice)
      .then(onRuntime)
      .catch((reason) =>
        onFail(reason instanceof ServerError ? reason.message : "처리 모드를 바꾸지 못했습니다."),
      );
  };

  return (
    <section
      aria-label="설정"
      className="absolute inset-0 z-30 flex flex-col bg-stage"
    >
      <div className="flex shrink-0 items-center gap-2 border-b border-line px-4 py-3">
        <h2 className="flex-1 text-2xl font-bold">설정</h2>
        <Button on={tab === "mode"} onClick={() => setTab("mode")}>
          처리 모드
        </Button>
        <Button on={tab === "license"} onClick={() => setTab("license")}>
          정보 및 라이선스
        </Button>
        <Button onClick={onClose}>닫기</Button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {tab === "mode" && runtime && (
          <div className="flex max-w-xl flex-col gap-3">
            <p className="text-lg">
              지금 {runtime.device.toUpperCase()} · {runtime.mode_name} 모드
            </p>
            <p className="text-base text-dim">
              GPU {runtime.gpu ? runtime.gpu.toUpperCase() : "없음"} · 코어 {runtime.cores} · 메모리{" "}
              {runtime.ram_gb}GB
            </p>
            <div role="group" aria-label="처리 모드" className="flex flex-wrap gap-2">
              {CHOICES.map(([id, name]) => (
                <Button key={id} on={runtime.choice === id} onClick={() => choose(id)}>
                  {name}
                </Button>
              ))}
            </div>
            <p className="text-base text-dim">
              자동은 GPU가 있고 메모리 16GB 이상, 코어 4개 이상이면 고속 정밀 모드입니다. 일반 호환
              모드는 CPU에서 소리를 짧게 나눠 처리합니다. 바꾼 모드는 다음에 분석하는 곡부터
              적용됩니다.
            </p>
          </div>
        )}
        {tab === "license" && licenses && (
          <div className="flex flex-col gap-3">
            <p className="text-lg font-bold">{licenses.notice}</p>
            <ul className="flex flex-col gap-2">
              {licenses.items.map((item) => (
                <li key={item.name} className="rounded-lg bg-panel px-3 py-2">
                  <p className="text-lg font-bold">
                    {item.name} · {item.license}
                  </p>
                  <p className="text-base text-dim">{item.source}</p>
                  <p className="text-base text-mute">{item.note}</p>
                </li>
              ))}
            </ul>
          </div>
        )}
      </div>
    </section>
  );
}
