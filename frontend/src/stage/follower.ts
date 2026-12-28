// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Loop } from "../timing/clock.ts";
import { PlaybackClock } from "../timing/clock.ts";
import type { Player } from "../timing/player.ts";
import type { Command, Transport } from "./messages.ts";
import type { SessionClock } from "./session-clock.ts";

/**
 * 리더의 재생 위치를 세션 시각으로 계산해 따라갑니다.
 * 연결이 끊겨도 마지막으로 받은 신호로 계속 흐르고, 다시 붙으면 새 신호의 위치로 바로 갑니다.
 */
export class Follower implements Player {
  private readonly session: SessionClock;
  private readonly playback = new PlaybackClock();
  private readonly listeners = new Set<() => void>();
  private duration = Infinity;
  private repeat: Loop | null = null;
  /** 이 기기가 리더일 때만 있습니다. */
  command: ((command: Command) => void) | null = null;

  constructor(session: SessionClock) {
    this.session = session;
  }

  get loop(): Loop | null {
    return this.repeat;
  }

  readonly isPlaying = (): boolean => this.playback.running;

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  position(): number {
    return Math.min(this.duration, this.playback.songAt(this.session.now()));
  }

  seek(seconds: number): void {
    this.command?.({ action: "seek", position: seconds });
  }

  setDuration(seconds: number): void {
    this.duration = seconds;
  }

  follow({ playing, position, at, loop }: Transport): void {
    this.repeat = loop && { from: loop.start, to: loop.end };
    if (playing) this.playback.start(at, position, this.repeat);
    else this.playback.stop(position);
    for (const listener of this.listeners) listener();
  }
}
