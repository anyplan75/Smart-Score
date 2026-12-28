// Copyright (c) 2026 anyplan75. All rights reserved.
import { useEffect, useEffectEvent } from "react";

/** 화면이 새로 그려질 때마다 실행합니다. 레벨 미터처럼 빠른 표시는 React 상태를 거치지 않습니다. */
export function useFrame(draw: (elapsedSec: number) => void): void {
  const onFrame = useEffectEvent(draw);
  useEffect(() => {
    let previous = performance.now();
    let handle = requestAnimationFrame(function loop(now) {
      onFrame((now - previous) / 1000);
      previous = now;
      handle = requestAnimationFrame(loop);
    });
    return () => cancelAnimationFrame(handle);
  }, []);
}
