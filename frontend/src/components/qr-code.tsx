// Copyright (c) 2026 anyplan75. All rights reserved.
import { useMemo } from "react";
import { encode } from "uqr";

/** 휴대폰 카메라로 찍어 들어올 수 있는 QR 코드 */
export function QrCode({ text, label }: { text: string; label: string }) {
  const { size, path } = useMemo(() => {
    const { size, data } = encode(text, { ecc: "M", border: 3 });
    const cells = data.flatMap((row, y) => row.flatMap((on, x) => (on ? [`M${x} ${y}h1v1h-1z`] : [])));
    return { size, path: cells.join("") };
  }, [text]);
  return (
    <svg
      role="img"
      aria-label={label}
      viewBox={`0 0 ${size} ${size}`}
      shapeRendering="crispEdges"
      className="w-full rounded-xl bg-white"
    >
      <path d={path} fill="#000" />
    </svg>
  );
}
