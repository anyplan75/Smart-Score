// Copyright (c) 2026 anyplan75. All rights reserved.
interface Props {
  label: string;
  message: string;
  progress: number;
}

export function ProgressBar({ label, message, progress }: Props) {
  return (
    <>
      <div className="flex items-end justify-between text-xl">
        <span className="text-dim">{message}</span>
        <span className="text-5xl font-bold tabular-nums">{progress}%</span>
      </div>
      <div
        role="progressbar"
        aria-label={label}
        aria-valuenow={progress}
        aria-valuemin={0}
        aria-valuemax={100}
        className="mt-4 h-4 overflow-hidden rounded-full bg-raised"
      >
        <div
          className="h-full bg-play transition-[width] duration-300"
          style={{ width: `${progress}%` }}
        />
      </div>
    </>
  );
}
