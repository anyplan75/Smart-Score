// Copyright (c) 2026 anyplan75. All rights reserved.
"use client";

import { useEffect, useState, useSyncExternalStore } from "react";
import { SongCache } from "@/session/song-cache";
import { neighbor } from "@/stage/names";
import { StageHost } from "@/stage/host";
import {
  fetchRuntime,
  retryModels,
  type RuntimeStatus,
  ServerError,
  uploadSong,
  watchSongs,
} from "@/서버연결/api";
import type { SongSummary } from "@/서버연결/types";
import { AppSettings } from "./app-settings";
import { Notice } from "./notice";
import { ProgressBar } from "./progress-bar";
import { SongList } from "./song-list";
import { SongLoader } from "./song-loader";

// 태블릿처럼 이보다 좁은 화면에서는 곡을 여는 동안 곡 목록을 접어 둡니다.
const WIDE_SCREEN = "(min-width: 1280px)";

export function Studio() {
  const wide = useSyncExternalStore(watchWidth, isWide, () => true);
  /** 사용자가 직접 펴거나 접었으면 그 상태, 아니면 null */
  const [listChoice, setListChoice] = useState<boolean | null>(null);
  const [songs, setSongs] = useState<Map<string, SongSummary>>(new Map());
  const [connected, setConnected] = useState<boolean | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [uploading, setUploading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [runtime, setRuntime] = useState<RuntimeStatus | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [host] = useState(() => new StageHost(setSelectedId));
  const [cache] = useState(() => new SongCache());
  const staged = useSyncExternalStore(host.subscribe, host.snapshot, host.snapshot);

  useEffect(
    () => watchSongs((song) => setSongs((known) => new Map(known).set(song.id, song)), setConnected),
    [],
  );
  useEffect(() => {
    let closed = false;
    const load = () => {
      fetchRuntime()
        .then((next) => {
          if (!closed) setRuntime(next);
        })
        .catch(() => {});
    };
    load();
    const timer = setInterval(load, 800);
    return () => {
      closed = true;
      clearInterval(timer);
    };
  }, []);

  const ordered = [...songs.values()].sort((a, b) => b.created_at.localeCompare(a.created_at));
  const selected = (selectedId && songs.get(selectedId)) || ordered[0];

  const ready = selected?.processing.status === "completed";
  const listOpen = listChoice ?? wide;
  const openId = ready ? selected.id : null;

  useEffect(() => {
    host.start();
    return () => host.stop();
  }, [host]);
  useEffect(() => host.choose(openId), [host, openId]);
  // 셋리스트의 다음 곡을 미리 받아 두고, 지난 곡은 버립니다.
  const nextId = neighbor(staged.snapshot?.setlist ?? [], openId, 1);
  useEffect(() => {
    if (!openId) return;
    cache.keep([openId, nextId]);
    const preload = new URLSearchParams(location.search).get("preload") !== "0";
    if (nextId && preload) void cache.prepare(nextId).catch(() => {});
  }, [cache, openId, nextId]);

  const select = (id: string) => {
    setSelectedId(id);
    if (!wide) setListChoice(null);
  };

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

  const deviceLabel = runtime
    ? `${runtime.device.toUpperCase()} · ${runtime.mode_name}`
    : "장치 확인 중";
  const models = runtime?.models;

  return (
    <div className="relative flex h-dvh min-h-[640px] flex-col">
      <div className="flex shrink-0 items-center gap-3 border-b border-line bg-panel px-4 py-2">
        <p className="text-lg font-bold" data-testid="runtime-mode">
          {deviceLabel}
        </p>
        <button
          type="button"
          onClick={() => setSettingsOpen(true)}
          className="ml-auto h-12 rounded-xl bg-raised px-4 text-lg font-bold"
        >
          설정
        </button>
      </div>
      {models && models.state !== "ready" && (
        <div className="border-b border-line bg-panel px-4 py-2">
          <p className="text-lg">
            {models.message} {models.progress}%
          </p>
          {models.state === "failed" && (
            <button
              type="button"
              onClick={() => void retryModels()}
              className="mt-2 h-12 rounded-xl bg-raised px-4 text-lg font-bold"
            >
              다시 받기
            </button>
          )}
        </div>
      )}
      <div className="flex min-h-0 flex-1">
      {(listOpen || !ready) && (
        <SongList
          songs={ordered}
          selectedId={selected?.id ?? null}
          uploading={uploading}
          canUpload={connected === true}
          onSelect={select}
          onUpload={upload}
          onClose={ready ? () => setListChoice(false) : undefined}
        />
      )}
      <main className="flex min-w-0 flex-1 flex-col">
        {connected === false && <Notice>서버에 연결할 수 없습니다. 다시 연결하는 중입니다.</Notice>}
        {error && <Notice onClose={() => setError(null)}>{error}</Notice>}
        {ready && (
          <SongLoader
            key={selected.id}
            songId={selected.id}
            host={host}
            cache={cache}
            onOpenSong={select}
            transcription={selected.transcription}
            onOpenList={listOpen ? undefined : () => setListChoice(true)}
          />
        )}
        {selected && !ready && <SongProgress song={selected} />}
      </main>
      </div>
      {settingsOpen && (
        <AppSettings
          runtime={runtime}
          onRuntime={setRuntime}
          onClose={() => setSettingsOpen(false)}
          onFail={setError}
        />
      )}
    </div>
  );
}

function watchWidth(listener: () => void): () => void {
  const query = matchMedia(WIDE_SCREEN);
  query.addEventListener("change", listener);
  return () => query.removeEventListener("change", listener);
}

function isWide(): boolean {
  return matchMedia(WIDE_SCREEN).matches;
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
