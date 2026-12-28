// Copyright (c) 2026 anyplan75. All rights reserved.
export function Notice({ children, onClose }: { children: React.ReactNode; onClose?: () => void }) {
  return (
    <div
      role="alert"
      className="flex items-center justify-between gap-4 bg-mute/20 px-6 py-3 text-lg text-ink"
    >
      <span>{children}</span>
      {onClose && (
        <button
          type="button"
          onClick={onClose}
          className="h-11 shrink-0 rounded-lg bg-raised px-5 font-bold whitespace-nowrap"
        >
          닫기
        </button>
      )}
    </div>
  );
}
