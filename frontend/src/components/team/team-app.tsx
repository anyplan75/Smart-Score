// Copyright (c) 2026 anyplan75. All rights reserved.
"use client";

import { useEffect, useState } from "react";
import { type Joined, keepPageOffline, loadJoined, saveJoined, tokenFromAddress } from "@/team/device";
import type { Part } from "@/stage/messages";
import { PART_NAMES } from "@/stage/names";
import { TRACK_COLORS } from "../tracks";
import { Button } from "../controls";
import { TeamStage } from "./team-stage";

type Role = "leader" | "member";
type Entry = { token: string | null; joined: Joined | null; lead: boolean };

/** 팀원이 QR 코드로 들어오는 첫 화면. 로그인 없이 역할과 파트만 고릅니다. */
export function TeamApp() {
  const [entry, setEntry] = useState<Entry | null>(null);

  useEffect(() => {
    const read = () => {
      const saved = loadJoined();
      const token = tokenFromAddress() ?? saved?.token ?? null;
      setEntry({ token, joined: saved?.token === token ? saved : null, lead: false });
    };
    read();
    // 같은 창에서 새 QR 코드를 열면 주소의 # 뒤만 바뀝니다.
    addEventListener("hashchange", read);
    return () => removeEventListener("hashchange", read);
  }, []);
  useEffect(() => {
    if (document.readyState === "complete") keepPageOffline();
    else addEventListener("load", keepPageOffline, { once: true });
  }, []);

  if (!entry) return null;
  const { token, joined, lead } = entry;
  if (!token) {
    return (
      <p role="alert" className="flex h-dvh items-center justify-center px-6 text-center text-2xl font-bold">
        리더 화면의 QR 코드를 카메라로 찍어 주세요.
      </p>
    );
  }
  if (!joined) {
    return (
      <Join
        onJoin={(role, part) => setEntry({ token, joined: saveJoined(token, part), lead: role === "leader" })}
      />
    );
  }
  return (
    <TeamStage
      key={joined.token}
      joined={joined}
      lead={lead}
      onPart={(part) => setEntry({ ...entry, joined: saveJoined(token, part) })}
    />
  );
}

function Join({ onJoin }: { onJoin: (role: Role, part: Part) => void }) {
  const [role, setRole] = useState<Role>("member");
  return (
    <main className="flex min-h-dvh flex-col items-center justify-center gap-8 p-6">
      <div role="group" aria-label="역할" className="flex w-full max-w-xl gap-3">
        {(
          [
            ["member", "팀원"],
            ["leader", "리더"],
          ] as const
        ).map(([id, name]) => (
          <Button key={id} on={role === id} className="h-20! flex-1 text-2xl!" onClick={() => setRole(id)}>
            {name}
          </Button>
        ))}
      </div>
      <div role="group" aria-label="파트" className="grid w-full max-w-xl grid-cols-2 gap-3 sm:grid-cols-3">
        {(Object.keys(PART_NAMES) as Part[]).map((part) => (
          <Button
            key={part}
            className="h-20! text-2xl!"
            style={{ borderBottom: `6px solid ${part === "all" ? "var(--color-ink)" : TRACK_COLORS[part]}` }}
            onClick={() => onJoin(role, part)}
          >
            {PART_NAMES[part]}
          </Button>
        ))}
      </div>
    </main>
  );
}
