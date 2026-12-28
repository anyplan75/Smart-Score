// Copyright (c) 2026 anyplan75. All rights reserved.
import type { OutputMode } from "@/audio/engine";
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
}

export function LiveBar(props: Props) {
  const { session, state, onOpenList, view, onView, mixerOpen, onMixer } = props;
  const { click, onClick, output, onOutput, staging, onStaging, hubLost } = props;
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
      </div>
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
