// Copyright (c) 2026 anyplan75. All rights reserved.
import type { SongSession } from "@/session/song-session";
import type { Loop } from "@/timing/clock";
import { SERVER_URL } from "@/서버연결/api";
import { Link } from "./link";
import { CLOSED, type Command, HOST, type OpenSession, type StageSnapshot } from "./messages";
import { SessionClock } from "./session-clock";

/** 소리의 시계와 세션 시계가 이만큼 벌어지면 팀원 화면을 다시 맞춥니다. */
const DRIFT_SEC = 0.015;
const CHECK_MS = 250;

export interface HostState {
  snapshot: StageSnapshot | null;
  /** 다른 창이 합주를 맡고 있어 이 창은 물러나 있습니다. */
  displaced: boolean;
  error: string | null;
}

interface Sent {
  position: number;
  at: number;
  loop: Loop | null;
}

/**
 * 리더 PC에서 합주 세션을 맡습니다.
 *
 * 소리는 이 컴퓨터에서만 나오므로, 소리가 실제로 움직인 때와 위치를 팀원에게 알리는 일도 여기서만
 * 합니다. 다른 기기가 리더이면 그 기기의 명령대로 소리를 움직이고 결과를 알립니다.
 */
export class StageHost {
  private state: HostState = { snapshot: null, displaced: false, error: null };
  private readonly listeners = new Set<() => void>();
  private readonly clock = new SessionClock();
  private readonly link: Link;
  private takeOver = false;
  private timer: ReturnType<typeof setInterval> | undefined;
  private songId: string | null = null;
  private session: SongSession | null = null;
  private jumping: string | null = null;
  private sent: Sent | null = null;
  /** 시계를 맞추기 전에 바뀐 것이 있어 곧 알려야 하는지 */
  private pending = false;
  private drifted = false;
  private answers = 0;
  /** 다른 기기의 리더가 곡을 바꿀 때 부릅니다. */
  private readonly onSong: (id: string) => void;

  constructor(onSong: (id: string) => void) {
    this.onSong = onSong;
    this.link = new Link({
      url: () => `${SERVER_URL.replace(/^http/, "ws")}/ws/stage${this.takeOver ? "?take_over=true" : ""}`,
      clock: this.clock,
      onMessage: (message) => {
        if (message.type === "session") this.receive(message);
        else if (message.type === "command") this.follow(message, message.number);
        else if (message.type === "error") this.set({ error: message.message });
      },
      onStatus: (status) => {
        if (status === "lost") this.sent = null;
      },
      onRefused: (code) => {
        if (code === CLOSED.replaced) this.set({ displaced: true, snapshot: null });
      },
    });
  }

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  readonly snapshot = (): HostState => this.state;

  start(): void {
    this.link.start();
    this.timer = setInterval(() => this.check(), CHECK_MS);
  }

  stop(): void {
    clearInterval(this.timer);
    this.link.stop();
  }

  /** 다른 창이 맡은 합주를 이 창으로 가져옵니다. */
  claim(): void {
    this.takeOver = true;
    this.set({ displaced: false });
    this.link.start();
    this.takeOver = false;
  }

  dismissError(): void {
    this.set({ error: null });
  }

  fail(message: string): void {
    this.set({ error: message });
  }

  /** 곡을 고르면 소리를 다 불러오기 전이라도 팀원에게 먼저 알려 악보를 준비하게 합니다. */
  choose(songId: string | null): void {
    if (songId === this.songId) return;
    this.songId = songId;
    this.session = null;
    this.report();
  }

  attach(songId: string, session: SongSession): () => void {
    this.songId = songId;
    this.session = session;
    this.lock();
    const unsubscribe = session.engine.subscribe(() => this.report());
    this.report();
    return () => {
      unsubscribe();
      if (this.session === session) this.session = null;
    };
  }

  /** 구간의 첫 박으로 바로 갑니다. 재생 중이면 소리도 함께 갑니다. */
  jump(name: string, seconds: number): void {
    const { session } = this;
    if (!session || session.engine.locked) return;
    this.leaveLoop(session, seconds);
    this.jumping = name;
    session.engine.seek(seconds);
    this.jumping = null;
  }

  answer(member: number, allowed: boolean): void {
    this.link.send({ type: "answer", member, allowed });
  }

  reclaim(): void {
    this.link.send({ type: "reclaim" });
  }

  private get open(): OpenSession | null {
    return this.state.snapshot?.open ? this.state.snapshot : null;
  }

  private receive(snapshot: StageSnapshot): void {
    const before = this.open;
    this.set({ snapshot });
    this.lock();
    if (!snapshot.open) {
      this.sent = null;
      return;
    }
    this.answers = Math.max(this.answers, snapshot.transport.number);
    if (!before) this.answers = snapshot.transport.number;
    if (!before || !this.sent) this.report();
  }

  private lock(): void {
    const { open } = this;
    if (this.session) this.session.engine.locked = open !== null && open.leader !== HOST;
  }

  private follow(command: Command, number: number): void {
    this.answers = number;
    const { session } = this;
    if (command.action === "song") {
      if (command.song_id) this.onSong(command.song_id);
      return;
    }
    if (!session) return this.report();
    const { engine } = session;
    engine.obey(() => {
      if (command.action === "pause") engine.pause();
      else if (command.action === "seek" && command.position !== undefined) {
        this.leaveLoop(session, command.position);
        engine.seek(command.position);
      } else if (command.action === "play") {
        engine.play().catch(() => {
          this.set({ error: "재생을 시작하지 못했습니다. 이 화면을 한 번 눌러 주세요." });
          this.report();
        });
      }
    });
  }

  private leaveLoop({ engine, setLooping }: SongSession, seconds: number): void {
    const { loop } = engine;
    if (loop && (seconds < loop.from || seconds >= loop.to)) setLooping(false);
  }

  /** 지금 소리의 위치를 알립니다. */
  private report(): void {
    if (!this.open || !this.songId) return;
    if (!this.clock.ready) {
      this.pending = true;
      return;
    }
    const engine = this.session?.engine;
    const { position, delay } = engine?.anchor() ?? { position: 0, delay: 0 };
    const at = this.clock.now() + delay;
    const loop = engine?.loop ?? null;
    this.pending = !this.link.send({
      type: "report",
      song_id: this.songId,
      playing: engine?.isPlaying() ?? false,
      position,
      at,
      loop: loop && { start: loop.from, end: loop.to },
      jump: this.jumping,
      ready: engine !== undefined,
      answers: this.answers,
    });
    this.sent = { position, at, loop };
    this.drifted = false;
  }

  private check(): void {
    const engine = this.session?.engine;
    if (this.pending) this.report();
    if (!this.open || !this.sent || !engine?.isPlaying()) return;
    const { position, at, loop } = this.sent;
    let expected = position + Math.max(0, this.clock.now() - at);
    if (loop && expected >= loop.to) {
      expected = loop.from + ((expected - loop.from) % (loop.to - loop.from));
    }
    const gap = Math.abs(engine.position() - expected);
    // 되돌아가는 순간에는 한쪽만 구간 처음에 가 있을 수 있습니다.
    const off = gap > DRIFT_SEC && (!loop || Math.abs(gap - (loop.to - loop.from)) > DRIFT_SEC);
    // 소리 장치의 시계는 조금씩 뛰면서 가므로 두 번 이어서 벌어졌을 때만 고칩니다.
    if (off && this.drifted) this.report();
    else this.drifted = off;
  }

  private set(change: Partial<HostState>): void {
    this.state = { ...this.state, ...change };
    for (const listener of this.listeners) listener();
  }
}
