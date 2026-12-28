// Copyright (c) 2026 anyplan75. All rights reserved.

interface Sample {
  offset: number;
  /** 물어보고 답을 받기까지 걸린 시간. 실제 차이는 offset에서 이 절반 안에 있습니다. */
  trip: number;
  taken: number;
}

/** 이보다 오래된 측정은 버립니다. 기기마다 시계가 조금씩 다른 빠르기로 가기 때문입니다. */
const KEEP_SEC = 40;
const SLACK_SEC = 0.002;

/** 이 기기에서 흐른 시간(초). 기기의 날짜와 시각을 고쳐도 바뀌지 않습니다. */
export function deviceTime(): number {
  return performance.now() / 1000;
}

/**
 * 합주 세션의 시각. 화면은 모두 이 시각만 봅니다.
 *
 * 서버에 시각을 묻고, 답이 오가는 시간의 한가운데를 서버가 답한 때로 봅니다. 가장 빨리 오간 답이
 * 가장 정확하므로 그것을 씁니다. 스마트 큐 허브의 시각에 맞출 때는 add()에 허브의 답을 넣으면 됩니다.
 */
export class SessionClock {
  private samples: Sample[] = [];
  private offset = 0;

  get ready(): boolean {
    return this.samples.length > 0;
  }

  /** 답이 오가는 데 걸린 가장 짧은 시간(초). 시계 차이는 이 절반보다 정확합니다. */
  get trip(): number {
    return Math.min(...this.samples.map((sample) => sample.trip));
  }

  now(): number {
    return deviceTime() + this.offset;
  }

  add(sent: number, answered: number, received: number): void {
    const sample = {
      offset: answered - (sent + received) / 2,
      trip: Math.max(0, received - sent),
      taken: received,
    };
    // 기기가 잠들었다 깨면 시계가 멈춰 있던 만큼 어긋납니다. 앞의 측정과 맞을 수 없으면 새로 시작합니다.
    const best = this.best;
    if (best && Math.abs(sample.offset - best.offset) > (sample.trip + best.trip) / 2 + SLACK_SEC) {
      this.samples = [];
    }
    this.samples = [...this.samples.filter((item) => received - item.taken < KEEP_SEC), sample];
    this.offset = this.best?.offset ?? 0;
  }

  /** 연결이 새로 맺어졌습니다. 답이 올 때까지는 앞서 알던 차이를 그대로 씁니다. */
  restart(): void {
    this.samples = [];
  }

  /** 다시 켠 화면이 끊긴 채로도 앞서 알던 시각을 이어 씁니다. */
  restore(offset: number): void {
    if (!this.ready) this.offset = offset;
  }

  private get best(): Sample | undefined {
    return this.samples.reduce<Sample | undefined>(
      (best, sample) => (best && best.trip <= sample.trip ? best : sample),
      undefined,
    );
  }
}
