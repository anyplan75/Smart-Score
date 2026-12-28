// Copyright (c) 2026 anyplan75. All rights reserved.
import { CLOSED, type ServerMessage } from "./messages.ts";
import { deviceTime, type SessionClock } from "./session-clock.ts";

const RETRY_MS = 500;
/** Wi-Fi가 끊기면 브라우저가 한참 뒤에야 알려 주므로, 답이 이만큼 없으면 끊긴 것으로 봅니다. */
const SILENCE_SEC = 2.5;
const PING_MS = 1000;
/** 연결되자마자 시계를 맞추기 위해 빠르게 여러 번 묻습니다. */
const FIRST_PINGS = 8;
const FIRST_PING_MS = 60;
/** 다시 연결하지 않고 멈추는 까닭 */
const FINAL: readonly number[] = Object.values(CLOSED);

export type LinkStatus = "connecting" | "connected" | "lost";

interface Options {
  url: () => string;
  /** 연결되면 가장 먼저 보낼 소식 */
  hello?: () => object;
  clock: SessionClock;
  onMessage: (message: Exclude<ServerMessage, { type: "pong" }>) => void;
  onStatus: (status: LinkStatus) => void;
  /** 서버가 받아 주지 않아 연결을 그만둘 때 */
  onRefused: (code: number) => void;
}

/** 끊기면 스스로 다시 붙고, 붙어 있는 동안 세션 시각을 맞추는 연결 */
export class Link {
  private readonly options: Options;
  private socket: WebSocket | null = null;
  private retry: ReturnType<typeof setTimeout> | undefined;
  private pinger: ReturnType<typeof setInterval> | undefined;
  private readonly asked = new Map<number, number>();
  private pings = 0;
  private heard = 0;
  private watched = 0;
  private status: LinkStatus = "connecting";
  private stopped = true;

  constructor(options: Options) {
    this.options = options;
  }

  start(): void {
    this.stopped = false;
    addEventListener("online", this.reconnect);
    document.addEventListener("visibilitychange", this.onVisible);
    this.connect();
  }

  stop(): void {
    this.stopped = true;
    removeEventListener("online", this.reconnect);
    document.removeEventListener("visibilitychange", this.onVisible);
    this.drop();
  }

  send(message: object): boolean {
    if (this.socket?.readyState !== WebSocket.OPEN) return false;
    this.socket.send(JSON.stringify(message));
    return true;
  }

  private readonly reconnect = (): void => {
    if (this.stopped || this.status === "connected") return;
    this.connect();
  };

  /** 화면을 다시 켰을 때 끊긴 연결을 기다리지 않고 바로 확인합니다. */
  private readonly onVisible = (): void => {
    if (document.visibilityState !== "visible" || this.stopped) return;
    if (this.status === "connected") this.ping();
    else this.connect();
  };

  private connect(): void {
    this.drop();
    const socket = new WebSocket(this.options.url());
    this.socket = socket;
    this.heard = this.watched = deviceTime();
    this.pinger = setInterval(() => this.watch(), PING_MS);
    socket.onopen = () => {
      this.heard = deviceTime();
      this.options.clock.restart();
      const hello = this.options.hello?.();
      if (hello) this.send(hello);
      for (let index = 0; index < FIRST_PINGS; index++) {
        setTimeout(() => this.socket === socket && this.ping(), index * FIRST_PING_MS);
      }
    };
    socket.onmessage = (event: MessageEvent<string>) => {
      const received = deviceTime();
      this.heard = received;
      const message = JSON.parse(event.data) as ServerMessage;
      if (message.type !== "pong") {
        this.change("connected");
        this.options.onMessage(message);
        return;
      }
      const sent = this.asked.get(message.id);
      this.asked.delete(message.id);
      if (sent !== undefined) this.options.clock.add(sent, message.at, received);
    };
    socket.onclose = ({ code }) => {
      if (FINAL.includes(code)) {
        this.stop();
        this.change("lost");
        this.options.onRefused(code);
      } else this.lose();
    };
  }

  private watch(): void {
    const now = deviceTime();
    // 악보를 그리느라 화면이 멈춰 있었으면 도착한 답을 아직 읽지 못했을 뿐이므로 한 번 더 기다립니다.
    const stalled = now - this.watched > (PING_MS / 1000) * 1.5;
    this.watched = now;
    if (!stalled && now - this.heard > SILENCE_SEC) this.lose();
    else this.ping();
  }

  private ping(): void {
    const id = ++this.pings;
    this.asked.set(id, deviceTime());
    if (!this.send({ type: "ping", id })) this.asked.delete(id);
  }

  private lose(): void {
    this.drop();
    if (this.stopped) return;
    this.change("lost");
    this.retry = setTimeout(() => this.connect(), RETRY_MS);
  }

  private drop(): void {
    clearTimeout(this.retry);
    clearInterval(this.pinger);
    this.asked.clear();
    const { socket } = this;
    this.socket = null;
    if (!socket) return;
    socket.onopen = socket.onmessage = socket.onclose = null;
    socket.close();
  }

  private change(status: LinkStatus): void {
    if (this.status === status) return;
    this.status = status;
    this.options.onStatus(status);
  }
}
