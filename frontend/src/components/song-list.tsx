// Copyright (c) 2026 anyplan75. All rights reserved.
import { useRef } from "react";
import type { SongSummary } from "@/서버연결/types";
import { formatTime } from "./format";

interface Props {
  songs: SongSummary[];
  selectedId: string | null;
  uploading: boolean;
  canUpload: boolean;
  onSelect: (id: string) => void;
  onUpload: (file: File) => void;
  /** 접어도 볼 화면이 있을 때만 있습니다. */
  onClose?: () => void;
}

function statusText({ processing, transcription, duration_sec }: SongSummary): string {
  if (processing.status === "completed") {
    return transcription.status === "running"
      ? `악보 ${transcription.progress}%`
      : formatTime(duration_sec);
  }
  if (processing.status === "failed") return "실패";
  if (processing.status === "queued") return "대기 중";
  return `${processing.progress}%`;
}

export function SongList(props: Props) {
  const { songs, selectedId, uploading, canUpload, onSelect, onUpload, onClose } = props;
  const input = useRef<HTMLInputElement>(null);

  return (
    <aside className="flex w-64 shrink-0 flex-col border-r border-line bg-panel">
      <div className="px-4 pb-4 pt-5">
        <div className="flex h-11 items-center justify-between">
          <p className="text-xl font-extrabold">ScoreForge AI</p>
          {onClose && (
            <button
              type="button"
              aria-label="곡 목록 접기"
              onClick={onClose}
              className="h-11 rounded-lg bg-raised px-4 font-bold"
            >
              접기
            </button>
          )}
        </div>
        <button
          type="button"
          disabled={uploading || !canUpload}
          onClick={() => input.current?.click()}
          className="mt-4 h-14 w-full rounded-xl bg-ink text-lg font-bold text-stage disabled:opacity-40"
        >
          {uploading ? "올리는 중" : "음원 올리기"}
        </button>
        <input
          ref={input}
          type="file"
          accept=".mp3,.wav,.flac"
          aria-label="음원 파일"
          className="hidden"
          onChange={(event) => {
            const file = event.target.files?.[0];
            // 같은 파일을 다시 골라도 동작하게 비웁니다.
            event.target.value = "";
            if (file) onUpload(file);
          }}
        />
      </div>
      <ul className="flex-1 overflow-y-auto px-2 pb-4">
        {songs.map((song) => (
          <li key={song.id}>
            <button
              type="button"
              aria-current={song.id === selectedId}
              onClick={() => onSelect(song.id)}
              className="flex min-h-14 w-full items-center justify-between gap-3 rounded-lg px-3 text-left aria-[current=true]:bg-raised"
            >
              <span className="truncate font-semibold">{song.title}</span>
              <span
                className={`shrink-0 text-sm tabular-nums ${song.processing.status === "failed" ? "text-mute" : "text-dim"}`}
              >
                {statusText(song)}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </aside>
  );
}
