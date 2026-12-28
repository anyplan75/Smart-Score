// Copyright (c) 2026 anyplan75. All rights reserved.
import { useState } from "react";
import type { StageHost } from "@/stage/host";
import { HOST, type OpenSession, type StageSnapshot } from "@/stage/messages";
import { memberName } from "@/stage/names";
import { closeStage, openStage, saveCue, saveSetlist, ServerError } from "@/서버연결/api";
import { Button } from "./controls";
import { CueTab } from "./cue-tab";
import { PedalSettings } from "./pedal-settings";
import { QrCode } from "./qr-code";

const TABS = [
  ["session", "세션"],
  ["setlist", "셋리스트"],
  ["pedal", "페달"],
  ["cue", "허브"],
] as const;
type Tab = (typeof TABS)[number][0];

interface Props {
  host: StageHost;
  snapshot: StageSnapshot | null;
  songId: string;
  title: string;
  locked: boolean;
  onOpenSong: (id: string) => void;
  onClose: () => void;
}

/** 합주 세션, 셋리스트, 페달. 악보 오른쪽 위의 alphaTab 표기를 가리지 않게 왼쪽에 띄웁니다. */
export function StagePanel(props: Props) {
  const [tab, setTab] = useState<Tab>("session");
  return (
    <section
      aria-label="합주"
      className="absolute inset-y-0 left-0 z-20 flex w-[26rem] flex-col border-r border-line bg-panel"
    >
      <div role="group" aria-label="합주 화면" className="flex gap-2 border-b border-line p-3">
        {TABS.map(([id, name]) => (
          <Button key={id} on={tab === id} onClick={() => setTab(id)}>
            {name}
          </Button>
        ))}
        <Button className="ml-auto px-3!" onClick={props.onClose}>
          닫기
        </Button>
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto p-4">
        {tab === "session" && <SessionTab {...props} />}
        {tab === "setlist" && <SetlistTab {...props} />}
        {tab === "pedal" && <PedalSettings />}
        {tab === "cue" && <CueTab {...props} />}
      </div>
    </section>
  );
}

function SessionTab({ host, snapshot }: Props) {
  const [secure, setSecure] = useState(false);
  const [busy, setBusy] = useState(false);
  const run = async (work: () => Promise<void>) => {
    setBusy(true);
    try {
      await work();
    } catch (reason) {
      host.fail(reason instanceof ServerError ? reason.message : "세션을 바꾸지 못했습니다.");
    } finally {
      setBusy(false);
    }
  };

  if (!snapshot) return <p className="text-lg text-dim">서버에 연결하는 중입니다.</p>;
  if (!snapshot.open) {
    return (
      <div className="flex flex-col gap-3">
        <Button
          className="h-16! bg-play! text-xl! text-stage"
          disabled={busy}
          onClick={() => run(() => openStage(secure))}
        >
          합주 세션 열기
        </Button>
        <Button
          on={secure}
          color="bg-play"
          className="flex items-center justify-between"
          onClick={() => setSecure(!secure)}
        >
          오프라인용 HTTPS
          <span aria-hidden>{secure ? "켬" : "끔"}</span>
        </Button>
      </div>
    );
  }
  return (
    <div className="flex flex-col gap-5">
      <Doors addresses={snapshot.addresses ?? []} />
      <Members host={host} snapshot={snapshot} />
      <Button className="bg-mute! text-stage" disabled={busy} onClick={() => run(closeStage)}>
        세션 닫기
      </Button>
    </div>
  );
}

/** 팀원이 찍을 QR 코드. HTTPS로 열었으면 인증서를 받는 QR도 함께 보여 줍니다. */
function Doors({ addresses }: { addresses: string[] }) {
  const [secure, setSecure] = useState(false);
  const [plain, safe] = addresses;
  if (!plain) return null;
  const shown = secure && safe ? safe : plain;
  return (
    <div className="flex flex-col gap-3">
      {safe && (
        <div role="group" aria-label="접속 방법" className="flex gap-2">
          <Button on={!secure} className="flex-1" onClick={() => setSecure(false)}>
            바로 접속
          </Button>
          <Button on={secure} className="flex-1" onClick={() => setSecure(true)}>
            오프라인용
          </Button>
        </div>
      )}
      {secure && safe && (
        <>
          <strong className="text-lg">1. 인증서 받기 (기기마다 한 번)</strong>
          <QrCode text={`${new URL(plain).origin}/stage/ca.crt`} label="인증서 QR 코드" />
          <strong className="text-lg">2. 접속</strong>
        </>
      )}
      <QrCode text={shown} label="입장 QR 코드" />
      <p data-testid="stage-address" className="text-base font-bold break-all select-all">
        {shown}
      </p>
    </div>
  );
}

function Members({ host, snapshot }: { host: StageHost; snapshot: OpenSession }) {
  const { members, leader, requests } = snapshot;
  return (
    <ul aria-label="접속한 기기" className="flex flex-col gap-2">
      <li className="flex h-12 items-center justify-between rounded-lg bg-stage px-3 text-lg font-bold">
        이 컴퓨터
        {leader === HOST && <span className="text-solo">리더</span>}
      </li>
      {members.map((member) => (
        <li
          key={member.id}
          className="flex min-h-12 items-center justify-between gap-2 rounded-lg bg-stage px-3 text-lg font-bold"
        >
          {memberName(member)}
          <span className="flex items-center gap-2 text-base">
            {member.practicing && member.connected && <span className="text-dim">연습 중</span>}
            {!member.connected && <span className="text-mute">끊김</span>}
            {member.id === leader && <span className="text-lg text-solo">리더</span>}
            {requests.includes(member.id) && (
              <Button className="bg-solo! text-stage" onClick={() => host.answer(member.id, true)}>
                리더 허락
              </Button>
            )}
          </span>
        </li>
      ))}
    </ul>
  );
}

function SetlistTab({ host, snapshot, songId, title, locked, onOpenSong }: Props) {
  const [drag, setDrag] = useState<number | null>(null);
  if (!snapshot) return <p className="text-lg text-dim">서버에 연결하는 중입니다.</p>;
  const { setlist, songs } = snapshot;
  const save = (next: string[]) => {
    saveSetlist(next).catch((reason) =>
      host.fail(reason instanceof ServerError ? reason.message : "셋리스트를 저장하지 못했습니다."),
    );
  };
  const move = (from: number, to: number) => {
    if (to < 0 || to >= setlist.length || from === to) return;
    const next = [...setlist];
    const [item] = next.splice(from, 1);
    next.splice(to, 0, item);
    save(next);
  };
  return (
    <div className="flex flex-col gap-3">
      <Button disabled={setlist.includes(songId)} onClick={() => save([...setlist, songId])}>
        <span className="block truncate">‘{title}’ 넣기</span>
      </Button>
      <ol className="flex flex-col gap-2">
        {setlist.map((id, index) => (
          <li
            key={id}
            draggable
            onDragStart={() => setDrag(index)}
            onDragOver={(event) => event.preventDefault()}
            onDrop={() => {
              if (drag !== null) move(drag, index);
              setDrag(null);
            }}
            className="flex flex-col gap-1 rounded-lg bg-stage p-1"
          >
            <div className="flex items-center gap-1">
              <button
                type="button"
                disabled={locked || !songs[id]}
                aria-current={id === songId}
                onClick={() => onOpenSong(id)}
                className="h-14 min-w-0 flex-1 truncate rounded-lg px-3 text-left text-lg font-bold disabled:opacity-50 aria-[current=true]:bg-raised"
              >
                {index + 1}. {songs[id]?.title ?? "없는 곡"}
              </button>
              <Button
                className="w-12 px-0!"
                aria-label="앞으로"
                disabled={index === 0}
                onClick={() => move(index, index - 1)}
              >
                ↑
              </Button>
              <Button className="px-3!" onClick={() => save(setlist.filter((item) => item !== id))}>
                빼기
              </Button>
            </div>
            <CueField
              key={`${id}-${songs[id]?.cue_id ?? ""}`}
              songId={id}
              value={songs[id]?.cue_id ?? ""}
              onFail={(message) => host.fail(message)}
            />
          </li>
        ))}
      </ol>
    </div>
  );
}

function CueField({
  songId,
  value,
  onFail,
}: {
  songId: string;
  value: string;
  onFail: (message: string) => void;
}) {
  const [draft, setDraft] = useState(value);
  const commit = () => {
    if (draft.trim() === value) return;
    saveCue(songId, draft.trim()).catch((reason) =>
      onFail(reason instanceof ServerError ? reason.message : "큐 아이디를 저장하지 못했습니다."),
    );
  };
  return (
    <label className="flex items-center gap-2 px-2 pb-1 text-base">
      큐
      <input
        value={draft}
        aria-label="큐 아이디"
        onChange={(event) => setDraft(event.target.value)}
        onBlur={commit}
        onKeyDown={(event) => {
          if (event.key === "Enter") (event.target as HTMLInputElement).blur();
        }}
        className="h-11 min-w-0 flex-1 rounded-lg bg-panel px-2 text-lg font-bold"
      />
    </label>
  );
}
