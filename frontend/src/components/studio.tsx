// Copyright (c) 2026 anyplan75. All rights reserved.
"use client";

import { useEffect, useState } from "react";
import { ServerError, uploadSong, watchSongs } from "@/서버연결/api";
import type { SongSummary } from "@/서버연결/types";
import { SongList } from "./song-list";
import { SongLoader } from "./song-loader";

export function Studio() {
  const [songs, setSongs] = useState<Map<string, SongSummary>>(new Map());
  const [connected, setConnected] = useState<boolean | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(
    () =>
      watchSongs((song) => setSongs((known) => new Map(known).set(song.id, song)), setConnected),
    [],
  );

  const ordered = [...songs.values()].sort((a, b) => b.created_at.localeCompare(a.created_at));
  const selected = (selectedId && songs.get(selectedId)) || ordered[0];

  const upload = async (file: File) => {
    setUploading(true);
    setError(null);
    try {
      const project = await uploadSong(file);
      setSelectedId(project.id);
    } catch (reason) {
      setError(reason instanceof ServerError ? reason.message : "음원을 올리지 못했습니다.");
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="flex h-dvh min-h-[640px]">
      <SongList
        songs={ordered}
        selectedId={selected?.id ?? null}
        uploading={uploading}
        canUpload={connected === true}
        onSelect={setSelectedId}
        onUpload={upload}
      />
      <main className="flex min-w-0 flex-1 flex-col">
        {connected === false && <Notice>서버에 연결할 수 없습니다. 다시 연결하는 중입니다.</Notice>}
        {error && <Notice onClose={() => setError(null)}>{error}</Notice>}
        {selected?.processing.status === "completed" && (
          <SongLoader key={selected.id} songId={selected.id} />
        )}
        {selected && selected.processing.status !== "completed" && <SongProgress song={selected} />}
      </main>
    </div>
  );
}

export function Notice({ children, onClose }: { children: React.ReactNode; onClose?: () => void }) {
  return (
    <div
      role="alert"
      className="flex items-center justify-between gap-4 bg-mute/20 px-6 py-3 text-lg text-ink"
    >
      <span>{children}</span>
      {onClose && (
        <button type="button" onClick={onClose} className="h-11 rounded-lg bg-raised px-5 font-bold">
          닫기
        </button>
      )}
    </div>
  );
}

function SongProgress({ song }: { song: SongSummary }) {
  const { status, progress, message, error, fallback_reason } = song.processing;
  if (status === "failed") {
    return (
      <div role="alert" className="m-auto max-w-xl px-6 text-center">
        <h1 className="text-2xl font-bold">{song.title}</h1>
        <p className="mt-4 text-xl text-mute">{error}</p>
      </div>
    );
  }
  return (
    <div className="m-auto w-full max-w-2xl px-8">
      <h1 className="truncate text-2xl font-bold">{song.title}</h1>
      <div className="mt-6 flex items-end justify-between text-xl">
        <span className="text-dim">
          {message}
          {fallback_reason && ` · ${fallback_reason}`}
        </span>
        <span className="text-5xl font-bold tabular-nums">{progress}%</span>
      </div>
      <div
        role="progressbar"
        aria-label="처리 진행률"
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
    </div>
  );
}
