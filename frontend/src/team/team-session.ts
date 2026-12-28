// Copyright (c) 2026 anyplan75. All rights reserved.
import { Follower } from "@/stage/follower";
import { Link, type LinkStatus } from "@/stage/link";
import { CLOSED, type Command, type OpenSession, type Part } from "@/stage/messages";
import { deviceTime, SessionClock } from "@/stage/session-clock";
import { read, write } from "./database";

const NOTICE_MS = 1000;
const SAVE_WAIT_MS = 500;
const SAVED = "last";

export type Refusal = "ended" | "replaced" | "badToken";

export interface TeamState {
  link: LinkStatus;
  /** 마지막으로 받은 세션 상태. 끊긴 동안에도 남아 있습니다. */
  session: OpenSession | null;
  refused: Refusal | null;
  /** 방금 옮겨 간 구간 */
  jumped: string | null;
  error: string | null;
}

interface SavedSession {
  token: string;
  session: OpenSession;
  /** 기기의 날짜 시계로 세션 시각을 다시 알아내기 위한 차이(초) */
  offset: number;
}

const wallTime = () => Date.now() / 1000;

/** 팀원 기기의 합주 접속. 리더의 신호를 받아 follower에 넘기고, 끊기면 스스로 다시 붙습니다. */
export class TeamSession {
  readonly clock = new SessionClock();
  readonly follower = new Follower(this.clock);
  private readonly token: string;
  private part: Part;
  private readonly link: Link;
  private readonly listeners = new Set<() => void>();
  private noticeTimer: ReturnType<typeof setTimeout> | undefined;
  private saveTimer: ReturnType<typeof setTimeout> | undefined;
  private wantsLead: boolean;
  /** 새로 붙어서 서버가 이 기기의 상태를 아직 모르는지 */
  private fresh = true;
  private practicing = false;
  private state: TeamState = {
    link: "connecting",
    session: null,
    refused: null,
    jumped: null,
    error: null,
  };

  constructor(token: string, key: string, part: Part, lead: boolean) {
    this.token = token;
    this.part = part;
    this.wantsLead = lead;
    this.link = new Link({
      url: () => `${location.origin.replace(/^http/, "ws")}/stage/ws`,
      hello: () => ({ type: "join", token, key, part: this.part }),
      clock: this.clock,
      onMessage: (message) => {
        if (message.type === "session" && message.open) this.receive(message);
        else if (message.type === "transport" && this.state.session) {
          const { transport } = message;
          this.follower.follow(transport);
          this.set({ session: { ...this.state.session, transport } });
          if (transport.jump) this.announce(transport.jump);
          this.saveSoon();
        } else if (message.type === "error") this.set({ error: message.message });
      },
      onStatus: (link) => {
        if (link === "connected") this.fresh = true;
        this.set({ link });
      },
      onRefused: (code) => {
        const refused = (Object.keys(CLOSED) as Refusal[]).find((name) => CLOSED[name] === code);
        this.set({ refused: refused ?? "ended" });
      },
    });
  }

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  readonly snapshot = (): TeamState => this.state;

  start(): void {
    void this.restore();
    this.link.start();
  }

  stop(): void {
    clearTimeout(this.noticeTimer);
    clearTimeout(this.saveTimer);
    this.link.stop();
  }

  setPart(part: Part): void {
    this.part = part;
    this.link.send({ type: "part", part });
  }

  setPracticing(on: boolean): void {
    this.practicing = on;
    this.link.send({ type: "practice", on });
  }

  /** 리더를 맡겠다고 묻거나, 물은 것을 거두거나, 리더에서 물러납니다. */
  setLead(want: boolean): void {
    this.wantsLead = want;
    this.link.send({ type: "lead", want });
  }

  command(command: Command): void {
    if (!this.link.send({ type: "command", ...command })) {
      this.set({ error: "연결이 끊겨 있어 보내지 못했습니다." });
    }
  }

  report(message: string): void {
    this.set({ error: message });
  }

  dismissError(): void {
    this.set({ error: null });
  }

  private receive(session: OpenSession): void {
    const { you, leader, requests, transport } = session;
    const asked = this.state.session?.requests.includes(you);
    this.follower.follow(transport);
    this.follower.command = leader === you ? (command) => this.command(command) : null;
    this.set({ session });
    if (leader === you) this.wantsLead = false;
    if (this.fresh) {
      this.fresh = false;
      if (this.wantsLead) this.link.send({ type: "lead", want: true });
      if (this.practicing) this.link.send({ type: "practice", on: true });
    } else if (this.wantsLead && asked && !requests.includes(you)) {
      this.wantsLead = false;
      this.set({ error: "리더 PC에서 허락하지 않았습니다." });
    }
    this.saveSoon();
  }

  private announce(name: string): void {
    clearTimeout(this.noticeTimer);
    this.set({ jumped: name });
    this.noticeTimer = setTimeout(() => this.set({ jumped: null }), NOTICE_MS);
  }

  private saveSoon(): void {
    clearTimeout(this.saveTimer);
    this.saveTimer = setTimeout(() => {
      const { session } = this.state;
      if (!session || !this.clock.ready) return;
      const saved: SavedSession = {
        token: this.token,
        session,
        offset: this.clock.now() - wallTime(),
      };
      void write("session", SAVED, saved).catch(() => {});
    }, SAVE_WAIT_MS);
  }

  /** 끊긴 채로 새로고침해도 마지막에 받은 신호로 악보를 이어 보여 줍니다. */
  private async restore(): Promise<void> {
    const saved = await read<SavedSession>("session", SAVED).catch(() => undefined);
    if (!saved || saved.token !== this.token || this.state.session) return;
    this.clock.restore(saved.offset + wallTime() - deviceTime());
    this.follower.follow(saved.session.transport);
    this.set({ session: saved.session });
  }

  private set(change: Partial<TeamState>): void {
    this.state = { ...this.state, ...change };
    for (const listener of this.listeners) listener();
  }
}
