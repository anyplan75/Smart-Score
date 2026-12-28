// Copyright (c) 2026 anyplan75. All rights reserved.
import { useState } from "react";
import type { StageHost } from "@/stage/host";
import type { CueHub, StageSnapshot } from "@/stage/messages";
import { chooseCueHub, ServerError } from "@/서버연결/api";
import { Button } from "./controls";

interface Props {
  host: StageHost;
  snapshot: StageSnapshot | null;
}

/** 스마트 큐 허브의 주소와 연결 상태 */
export function CueTab({ host, snapshot }: Props) {
  const hub = snapshot?.cue;
  /** 고치는 중인 주소. 손대지 않았으면 null */
  const [draft, setDraft] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  if (!hub) return <p className="text-lg text-dim">서버에 연결하는 중입니다.</p>;

  const address = (draft ?? hub.address).trim();
  const choose = async (enabled: boolean) => {
    setBusy(true);
    host.dismissError();
    try {
      await chooseCueHub(enabled, enabled ? address : hub.address);
      setDraft(null);
    } catch (reason) {
      host.fail(reason instanceof ServerError ? reason.message : "허브 연결을 바꾸지 못했습니다.");
    } finally {
      setBusy(false);
    }
  };
  const [text, color] = describe(hub);

  return (
    <form
      className="flex flex-col gap-3"
      onSubmit={(event) => {
        event.preventDefault();
        if (!hub.enabled) void choose(true);
      }}
    >
      <label className="flex flex-col gap-2 text-base font-bold text-dim">
        스마트 큐 허브 주소
        <input
          value={draft ?? hub.address}
          disabled={hub.enabled || busy}
          onChange={(event) => setDraft(event.target.value)}
          inputMode="url"
          autoCapitalize="none"
          autoCorrect="off"
          spellCheck={false}
          className="h-14 rounded-lg bg-stage px-3 text-xl font-bold text-ink select-text disabled:opacity-60"
        />
      </label>
      {hub.enabled ? (
        <Button className="h-16! bg-mute! text-xl! text-stage" disabled={busy} onClick={() => choose(false)}>
          연결 끊기
        </Button>
      ) : (
        <Button
          type="submit"
          className="h-16! bg-play! text-xl! text-stage"
          disabled={busy || address === ""}
        >
          연결
        </Button>
      )}
      <strong role="status" className={`text-lg ${color}`}>
        {text}
      </strong>
    </form>
  );
}

function describe({ state, relaying }: CueHub): readonly [text: string, color: string] {
  if (state === "off") return ["연결 안 함", "text-dim"];
  if (state === "connecting") return ["연결하는 중", "text-solo"];
  if (state === "lost") return ["끊김. 다시 연결하는 중", "text-mute"];
  if (relaying === false) return ["연결됨. 허브가 박자 전달을 지원하지 않습니다.", "text-solo"];
  return [relaying ? "연결됨. 박자 전달 중" : "연결됨", "text-play"];
}
