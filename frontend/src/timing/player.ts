// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Loop } from "./clock.ts";

/**
 * 악보와 표시등이 바라보는 재생기.
 *
 * 리더 PC에서는 소리를 내는 엔진, 팀원 화면에서는 리더를 따라가는 것, 연습할 때는 기기 안의
 * 연습용 재생기가 이 모양을 갖춥니다. 악보는 누가 재생하는지 몰라도 됩니다.
 */
export interface Player {
  /** 지금 울리는 곡 위치(초) */
  position(): number;
  readonly loop: Loop | null;
  readonly isPlaying: () => boolean;
  seek(seconds: number): void;
  readonly subscribe: (listener: () => void) => () => void;
}
