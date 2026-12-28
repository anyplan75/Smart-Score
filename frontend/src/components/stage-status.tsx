// Copyright (c) 2026 anyplan75. All rights reserved.
import type { HostState, StageHost } from "@/stage/host";
import { HOST } from "@/stage/messages";
import { memberName } from "@/stage/names";
import { Button } from "./controls";
import { Notice } from "./notice";

/** 리더를 넘겨 달라는 요청처럼 어느 화면에 있든 바로 알아야 하는 것 */
export function StageStatus({ host, state }: { host: StageHost; state: HostState }) {
  const { snapshot, displaced, error } = state;
  const open = snapshot?.open ? snapshot : null;
  const nameOf = (id: number) => {
    const member = open?.members.find((item) => item.id === id);
    return member ? memberName(member) : `${id}번`;
  };
  return (
    <>
      {error && <Notice onClose={() => host.dismissError()}>{error}</Notice>}
      {displaced && (
        <Row text="다른 창에서 합주 세션을 맡고 있습니다.">
          <Button onClick={() => host.claim()}>이 창에서 맡기</Button>
        </Row>
      )}
      {open && open.leader !== HOST && (
        <Row text={`리더: ${nameOf(open.leader)}`}>
          <Button className="bg-solo! text-stage" onClick={() => host.reclaim()}>
            리더 되찾기
          </Button>
        </Row>
      )}
      {open?.requests.map((id) => (
        <Row key={id} text={`${nameOf(id)} 기기가 리더를 맡으려고 합니다.`}>
          <Button className="bg-solo! text-stage" onClick={() => host.answer(id, true)}>
            허락
          </Button>
          <Button onClick={() => host.answer(id, false)}>거절</Button>
        </Row>
      ))}
    </>
  );
}

function Row({ text, children }: { text: string; children: React.ReactNode }) {
  return (
    <div
      role="status"
      className="flex shrink-0 items-center gap-3 border-b border-line bg-raised/50 px-4 py-2"
    >
      <strong className="min-w-0 flex-1 text-lg">{text}</strong>
      {children}
    </div>
  );
}
