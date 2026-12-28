// Copyright (c) 2026 anyplan75. All rights reserved.

/** 되풀이하는 구간. from부터 to 바로 앞까지(초) */
export interface Loop {
  from: number;
  to: number;
}

/**
 * 재생 시계. 바깥 시계의 시각과 곡 위치를 이어 줍니다.
 *
 * 소리, 클릭, 악보, 화면이 모두 이 시계 하나만 봅니다. 지금은 오디오 장치의 시계를 쓰지만,
 * 다른 기기의 시각에 맞출 때도 start()에 넘기는 값만 바꾸면 됩니다.
 */
export class PlaybackClock {
  private outside = 0;
  private song = 0;
  private active = false;
  private loop: Loop | null = null;
  private rate = 1;

  get running(): boolean {
    return this.active;
  }

  /** 곡이 움직이기 시작하는 바깥 시계의 시각 */
  get startsAt(): number {
    return this.outside;
  }

  /** 바깥 시계가 outsideTime일 때 곡의 songTime이 울리도록 맞춥니다. rate가 0.5이면 절반 빠르기입니다. */
  start(outsideTime: number, songTime: number, loop: Loop | null = null, rate = 1): void {
    this.outside = outsideTime;
    this.song = songTime;
    this.loop = loop;
    this.rate = rate;
    this.active = true;
  }

  stop(songTime: number): void {
    this.song = songTime;
    this.active = false;
  }

  songAt(outsideTime: number): number {
    if (!this.active) return this.song;
    const time = this.song + Math.max(0, outsideTime - this.outside) * this.rate;
    if (!this.loop || time < this.loop.to) return time;
    const { from, to } = this.loop;
    return from + ((time - from) % (to - from));
  }
}
