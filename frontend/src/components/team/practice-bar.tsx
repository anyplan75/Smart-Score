// Copyright (c) 2026 anyplan75. All rights reserved.
import { useState, useSyncExternalStore } from "react";
import type { BeatGrid } from "@/timing/beat-grid";
import { type Library, LibraryError } from "@/team/library";
import { type PracticePlayer, SLOWEST } from "@/team/practice";
import { Button, Stepper } from "../controls";

const STEP = 0.05;

interface Props {
  player: PracticePlayer;
  grid: BeatGrid;
  library: Library;
  songId: string;
  onError: (message: string) => void;
}

/** 내 기기에서만 하는 연습: 재생, 느리게, A-B 반복, 원곡 소리 */
export function PracticeBar({ player, grid, library, songId, onError }: Props) {
  const playing = useSyncExternalStore(player.subscribe, player.isPlaying);
  const rate = useSyncExternalStore(player.subscribe, () => player.rate);
  const loop = useSyncExternalStore(player.subscribe, () => player.loop);
  const sounding = useSyncExternalStore(player.subscribe, () => player.sounding);
  const [marks, setMarks] = useState<{ a: number | null; b: number | null }>({ a: null, b: null });
  const [loading, setLoading] = useState(false);

  const mark = (side: "a" | "b") => {
    const bar = grid.bars[Math.max(0, grid.barAt(player.position()))];
    if (!bar) return;
    let { a, b } = marks;
    if (side === "a") {
      a = bar.start;
      if (b !== null && b <= a) b = null;
    } else {
      b = bar.end;
      if (a !== null && a >= b) a = null;
    }
    setMarks({ a, b });
    player.setLoop(a !== null && b !== null ? { from: a, to: b } : null);
  };
  const toggleSound = async () => {
    if (sounding) {
      player.setSound(null);
      return;
    }
    setLoading(true);
    try {
      player.setSound(await library.sound(songId, new AbortController().signal));
    } catch (reason) {
      onError(reason instanceof LibraryError ? reason.message : "연습용 소리를 받지 못했습니다.");
    } finally {
      setLoading(false);
    }
  };

  const percent = Math.round(rate * 100);
  return (
    <div
      role="group"
      aria-label="연습"
      className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line bg-panel px-2 py-2"
    >
      <Button
        className={`w-24 text-stage ${playing ? "bg-solo!" : "bg-play!"}`}
        onClick={() => (playing ? player.pause() : player.play())}
      >
        {playing ? "정지" : "재생"}
      </Button>
      <Stepper
        label="속도"
        value={`${percent}%`}
        down={{
          label: "느리게",
          disabled: rate <= SLOWEST,
          onClick: () => player.setRate((percent - STEP * 100) / 100),
        }}
        up={{
          label: "빠르게",
          disabled: rate >= 1,
          onClick: () => player.setRate((percent + STEP * 100) / 100),
        }}
      />
      <Button on={marks.a !== null} aria-label="여기를 A로" onClick={() => mark("a")}>
        A
      </Button>
      <Button on={marks.b !== null} aria-label="여기를 B로" onClick={() => mark("b")}>
        B
      </Button>
      <Button
        on={loop !== null}
        color="bg-solo"
        disabled={marks.a === null || marks.b === null}
        onClick={() =>
          player.setLoop(loop || marks.a === null || marks.b === null ? null : { from: marks.a, to: marks.b })
        }
      >
        반복
      </Button>
      <Button on={sounding} color="bg-play" disabled={loading} onClick={() => void toggleSound()}>
        {loading ? "받는 중" : "소리"}
      </Button>
    </div>
  );
}
