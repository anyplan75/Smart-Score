// Copyright (c) 2026 anyplan75. All rights reserved.
import { useState } from "react";
import type { OutputMode } from "@/audio/engine";
import type { SmartCueStatus } from "@/stage/messages";
import type { SessionState, SongSession } from "@/session/song-session";
import { Button, Stepper } from "./controls";

export type View = "wave" | "score" | "edit";

const VIEWS: readonly (readonly [View, string])[] = [
  ["wave", "파형"],
  ["score", "악보"],
  ["edit", "수정"],
];

interface Props {
  session: SongSession;
  state: SessionState;
  /** 곡 목록이 접혀 있을 때만 있습니다. */
  onOpenList?: () => void;
  view: View;
  onView: (view: View) => void;
  mixerOpen: boolean;
  onMixer: (open: boolean) => void;
  click: boolean;
  onClick: (on: boolean) => void;
  output: OutputMode;
  onOutput: (mode: OutputMode) => void;
  /** 합주 창이 열려 있는지 */
  staging: boolean;
  onStaging: (open: boolean) => void;
  /** 이어 둔 스마트 큐 허브가 끊겼는지 */
  hubLost: boolean;
  smartcue: SmartCueStatus | null;
}

export function LiveBar(props: Props) {
  const { session, state, onOpenList, view, onView, mixerOpen, onMixer } = props;
  const { click, onClick, output, onOutput, staging, onStaging, hubLost, smartcue } = props;
  const [logOpen, setLogOpen] = useState(false);
  const cueOk = smartcue !== null && (smartcue.osc_on || smartcue.sockets > 0) && !smartcue.osc_error;
  const { keyTarget, project, guide } = state;
  const changing = keyTarget !== project.edits.transpose;
  return (
    <div className="flex shrink-0 flex-wrap items-center gap-x-5 gap-y-2 border-b border-line bg-panel px-4 py-2">
      <div role="group" aria-label="화면" className="flex gap-2">
        {onOpenList && <Button onClick={onOpenList}>곡 목록</Button>}
        {VIEWS.map(([id, name]) => (
          <Button key={id} on={view === id} onClick={() => onView(id)}>
            {name}
          </Button>
        ))}
        <Button on={mixerOpen} onClick={() => onMixer(!mixerOpen)}>
          믹서
        </Button>
        <Button on={staging} onClick={() => onStaging(!staging)}>
          {hubLost ? (
            <>
              <span className="block leading-tight">합주</span>
              <span className="block text-sm leading-tight text-mute">허브 끊김</span>
            </>
          ) : (
            "합주"
          )}
        </Button>
        <Button on={logOpen} onClick={() => setLogOpen(!logOpen)} aria-label="스마트큐 기록">
          <span
            aria-hidden
            className={`mr-2 inline-block h-3 w-3 rounded-full ${cueOk ? "bg-play" : "bg-mute"}`}
          />
          스마트큐
        </Button>
      </div>
      {logOpen && <CueLog status={smartcue} />}
      <Stepper
        label="키"
        width="w-10"
        value={
          <span className={changing ? "text-solo" : ""}>{keyTarget > 0 ? `+${keyTarget}` : keyTarget}</span>
        }
        down={{
          label: "반음 내리기",
          disabled: keyTarget <= -6,
          onClick: () => session.setKey(keyTarget - 1),
        }}
        up={{
          label: "반음 올리기",
          disabled: keyTarget >= 6,
          onClick: () => session.setKey(keyTarget + 1),
        }}
      />
      <div role="group" aria-label="박자 안내" className="flex gap-2">
        <Button on={click} color="bg-play" onClick={() => onClick(!click)}>
          클릭
        </Button>
        <Button
          on={guide !== "off"}
          color={guide === "loading" ? "bg-solo" : "bg-play"}
          onClick={() => void session.setGuide(guide === "off")}
        >
          {guide === "loading" ? "준비 중" : "음성 안내"}
        </Button>
      </div>
      <div role="group" aria-label="출력" className="flex gap-2">
        <Button on={output === "stereo"} onClick={() => onOutput("stereo")}>
          스테레오 일반 모드
        </Button>
        <Button on={output === "split"} color="bg-solo" onClick={() => onOutput("split")}>
          <span className="block leading-tight">라이브 분리 모드</span>
          <span className="block text-sm leading-tight">L: 클릭+가이드 / R: 대타 미디 반주</span>
        </Button>
      </div>
    </div>
  );
}

function CueLog({ status }: { status: SmartCueStatus | null }) {
  if (!status) return <p className="w-full text-base text-dim">서버에 연결하는 중입니다.</p>;
  const line = status.osc_error
    ? status.osc_error
    : status.osc_on
      ? `OSC ${status.osc_port}번에서 받는 중`
      : "OSC를 받지 않습니다";
  return (
    <div aria-label="스마트큐 기록" className="flex w-full flex-col gap-1 text-base">
      <p className="font-bold">
        {line}
        {status.sockets > 0 ? ` · 웹소켓 ${status.sockets}개` : ""}
      </p>
      <ul className="max-h-32 overflow-y-auto">
        {status.log.length === 0 && <li className="text-dim">아직 받은 신호가 없습니다.</li>}
        {status.log.map((item, index) => (
          <li key={`${item.at}-${index}`} className={item.ok ? "" : "text-mute"}>
            {item.at} {item.source} · {item.text}
          </li>
        ))}
      </ul>
    </div>
  );
}
