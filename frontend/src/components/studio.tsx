// Copyright (c) 2026 anyplan75. All rights reserved.
"use client";

import { useEffect, useState } from "react";
import { ServerError, uploadSong, watchSongs } from "@/서버연결/api";
import type { SongSummary } from "@/서버연결/types";
import { Notice } from "./notice";
import { ProgressBar } from "./progress-bar";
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
          <SongLoader
            key={selected.id}
            songId={selected.id}
            transcription={selected.transcription}
          />
        )}
        {selected && selected.processing.status !== "completed" && <SongProgress song={selected} />}
      </main>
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
      <div className="mt-6">
        <ProgressBar
          label="처리 진행률"
          message={fallback_reason ? `${message} · ${fallback_reason}` : message}
          progress={progress}
        />
      </div>
    </div>
  );
}
