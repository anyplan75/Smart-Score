// Copyright (c) 2026 anyplan75. All rights reserved.
import { deviceTime } from "@/stage/session-clock";
import { type Loop, PlaybackClock } from "@/timing/clock";
import type { Player } from "@/timing/player";

export const SLOWEST = 0.5;
/** 소리와 화면이 이만큼 벌어지면 화면을 소리에 맞춥니다. */
const DRIFT_SEC = 0.03;
/** 되풀이할 때 소리를 처음으로 옮기는 데 걸리는 시간만큼은 어긋나도 기다립니다. */
const SETTLE_SEC = 0.25;

/**
 * 이 기기에서만 움직이는 연습용 재생기. 리더와 다른 팀원에게는 아무 영향이 없습니다.
 *
 * 소리는 원곡을 섞은 파일 하나를 브라우저의 재생기로 틀어, 느리게 해도 음높이가 그대로입니다.
 * 소리를 켜지 않으면 화면만 움직입니다.
 */
export class PracticePlayer implements Player {
  private readonly duration: number;
  private readonly clock = new PlaybackClock();
  private readonly listeners = new Set<() => void>();
  private readonly timer: ReturnType<typeof setInterval>;
  private repeat: Loop | null = null;
  private audio: HTMLAudioElement | null = null;
  private source = "";
  private settledAt = 0;
  private speed = 1;

  constructor(duration: number, position: number) {
    this.duration = duration;
    this.clock.stop(position);
    this.timer = setInterval(() => this.tend(), 50);
  }

  get loop(): Loop | null {
    return this.repeat;
  }

  get rate(): number {
    return this.speed;
  }

  get sounding(): boolean {
    return this.audio !== null;
  }

  readonly isPlaying = (): boolean => this.clock.running;

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  position(): number {
    return Math.min(this.duration, this.clock.songAt(deviceTime()));
  }

  play(): void {
    if (this.clock.running) return;
    const position = this.position();
    this.run(position >= this.duration ? 0 : position);
    this.notify();
  }

  pause(): void {
    if (!this.clock.running) return;
    this.clock.stop(this.position());
    this.audio?.pause();
    this.notify();
  }

  seek(seconds: number): void {
    const { repeat } = this;
    const inside = !repeat || (seconds >= repeat.from && seconds < repeat.to);
    const target = Math.min(this.duration, Math.max(0, inside ? seconds : repeat.from));
    if (this.clock.running) this.run(target);
    else this.clock.stop(target);
    this.notify();
  }

  setRate(rate: number): void {
    const position = this.position();
    this.speed = Math.min(1, Math.max(SLOWEST, rate));
    if (this.audio) this.audio.playbackRate = this.speed;
    if (this.clock.running) this.clock.start(deviceTime(), position, this.repeat, this.speed);
    this.notify();
  }

  setLoop(loop: Loop | null): void {
    const position = this.position();
    this.repeat = loop;
    if (loop && (position < loop.from || position >= loop.to)) this.seek(loop.from);
    else if (this.clock.running) this.clock.start(deviceTime(), position, loop, this.speed);
    this.notify();
  }

  /** 소리를 켜거나 끕니다. 아이폰은 버튼을 누른 순간에 시작한 소리만 허용하므로 바로 틉니다. */
  setSound(sound: Blob | null): void {
    this.audio?.pause();
    if (this.source) URL.revokeObjectURL(this.source);
    this.source = "";
    this.audio = null;
    if (sound) {
      this.source = URL.createObjectURL(sound);
      this.audio = new Audio(this.source);
      this.audio.preservesPitch = true;
      this.audio.playbackRate = this.speed;
      if (this.clock.running) this.run(this.position());
    }
    this.notify();
  }

  dispose(): void {
    clearInterval(this.timer);
    this.listeners.clear();
    this.setSound(null);
    this.clock.stop(0);
  }

  private run(position: number): void {
    const now = deviceTime();
    this.clock.start(now, position, this.repeat, this.speed);
    if (!this.audio) return;
    this.settledAt = now + SETTLE_SEC;
    this.audio.currentTime = position;
    this.audio.play().catch(() => {
      // 브라우저가 소리를 막았으면 화면만 계속 움직입니다.
      this.audio = null;
      this.notify();
    });
  }

  /** 곡의 끝과 구간의 끝을 살피고, 소리가 나고 있으면 화면을 소리에 맞춥니다. */
  private tend(): void {
    if (!this.clock.running) return;
    const { audio, repeat } = this;
    if (!repeat && this.position() >= this.duration) {
      this.pause();
      this.clock.stop(0);
      this.notify();
      return;
    }
    const now = deviceTime();
    if (!audio || audio.paused || audio.seeking || now < this.settledAt) return;
    const heard = audio.currentTime;
    if (repeat && heard >= repeat.to) {
      this.run(repeat.from);
      return;
    }
    if (Math.abs(heard - this.position()) > DRIFT_SEC) {
      this.clock.start(now, heard, repeat, this.speed);
    }
  }

  private notify(): void {
    for (const listener of this.listeners) listener();
  }
}
