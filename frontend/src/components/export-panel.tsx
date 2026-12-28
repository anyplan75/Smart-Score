// Copyright (c) 2026 anyplan75. All rights reserved.
import { useEffect, useState } from "react";
import { fetchExport, fetchProject, ServerError, startTranscription } from "@/서버연결/api";
import type { ExportedFile, Project, Transcription } from "@/서버연결/types";
import { Notice } from "./notice";
import { ProgressBar } from "./progress-bar";
import { TRACK_COLORS } from "./tracks";

interface Props {
  songId: string;
  transcription: Transcription;
  onClose: () => void;
}

export function ExportPanel({ songId, transcription, onClose }: Props) {
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const { status } = transcription;

  useEffect(() => {
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === "Escape") onClose();
    };
    window.addEventListener("keydown", onKeyDown);
    return () => window.removeEventListener("keydown", onKeyDown);
  }, [onClose]);

  const start = async () => {
    setStarting(true);
    setError(null);
    try {
      await startTranscription(songId);
    } catch (reason) {
      setError(reason instanceof ServerError ? reason.message : "시작하지 못했습니다.");
    } finally {
      setStarting(false);
    }
  };

  const idle = status === "none" || status === "failed" || status === "completed";
  return (
    <section aria-label="내보내기" className="absolute inset-0 z-10 flex flex-col bg-stage">
      {error && <Notice onClose={() => setError(null)}>{error}</Notice>}
      <div className="flex shrink-0 items-center gap-3 border-b border-line px-6 py-3">
        <h2 className="flex-1 text-2xl font-bold">내보내기</h2>
        {idle && (
          <button
            type="button"
            disabled={starting}
            onClick={() => void start()}
            className={`h-14 rounded-xl px-6 text-lg font-bold disabled:opacity-40 ${status === "completed" ? "bg-raised" : "bg-play text-stage"}`}
          >
            {status === "none" ? "미디와 악보 만들기" : "다시 만들기"}
          </button>
        )}
        <button
          type="button"
          onClick={onClose}
          className="h-14 rounded-xl bg-raised px-6 text-lg font-bold"
        >
          닫기
        </button>
      </div>
      {status === "failed" && (
        <p role="alert" className="m-auto px-6 text-center text-xl text-mute">
          {transcription.error}
        </p>
      )}
      {(status === "queued" || status === "running") && (
        <div className="m-auto w-full max-w-2xl px-8">
          <ProgressBar
            label="미디와 악보 진행률"
            message={transcription.message}
            progress={transcription.progress}
          />
        </div>
      )}
      {status === "completed" && <FileTable songId={songId} onError={setError} />}
    </section>
  );
}

const COLUMNS = ["midi", "pdf", "gp5", "musicxml"] as const;
const COLUMN_NAMES = { midi: "미디", pdf: "PDF 악보", gp5: "Guitar Pro", musicxml: "MusicXML" };
type Column = (typeof COLUMNS)[number];

interface Row {
  name: string;
  color: string | undefined;
  files: Partial<Record<Column, ExportedFile>>;
}

function toRows(project: Project): Row[] {
  const pick = (stemId: string | null): Row["files"] => {
    const files: Row["files"] = { midi: project.midi.find((file) => file.stem_id === stemId) };
    for (const file of project.scores) if (file.stem_id === stemId) files[file.format] = file;
    return files;
  };
  return [
    { name: "전체", color: undefined, files: pick(null) },
    ...project.stems.map((stem) => ({
      name: stem.name,
      color: TRACK_COLORS[stem.id],
      files: pick(stem.id),
    })),
  ];
}

function FileTable({ songId, onError }: { songId: string; onError: (message: string) => void }) {
  const [project, setProject] = useState<Project | null>(null);

  useEffect(() => {
    const abort = new AbortController();
    fetchProject(songId, abort.signal)
      .then(setProject)
      .catch((reason) => {
        if (abort.signal.aborted) return;
        onError(reason instanceof ServerError ? reason.message : "목록을 불러오지 못했습니다.");
      });
    return () => abort.abort();
  }, [songId, onError]);

  if (!project) return null;
  return (
    <div className="min-h-0 flex-1 overflow-y-auto px-6 py-4">
      <ul className="flex flex-col gap-2">
        {toRows(project).map((row) => (
          <li
            key={row.name}
            className="grid min-h-20 grid-cols-[7rem_repeat(4,minmax(0,1fr))] items-center gap-3 rounded-xl border-l-4 bg-panel px-4 py-3"
            style={{ borderColor: row.color ?? "var(--color-ink)" }}
          >
            <h3 className="text-xl font-bold">{row.name}</h3>
            {COLUMNS.map((column) => {
              const file = row.files[column];
              if (!file) return <span key={column} />;
              return (
                <FileButton
                  key={column}
                  project={project}
                  file={file}
                  label={COLUMN_NAMES[column]}
                  onError={onError}
                />
              );
            })}
          </li>
        ))}
      </ul>
    </div>
  );
}

interface FileButtonProps {
  project: Project;
  file: ExportedFile;
  label: string;
  onError: (message: string) => void;
}

function FileButton({ project, file, label, onError }: FileButtonProps) {
  const [busy, setBusy] = useState(false);
  const { path } = file;

  const download = async (from: string) => {
    setBusy(true);
    try {
      const blob = await fetchExport(project.id, file.id);
      saveAs(blob, `${project.title} - ${file.name}${from.slice(from.lastIndexOf("."))}`);
    } catch (reason) {
      onError(reason instanceof ServerError ? reason.message : "파일을 받지 못했습니다.");
    } finally {
      setBusy(false);
    }
  };

  return (
    <button
      type="button"
      disabled={path === null || busy}
      aria-label={`${file.name} 받기`}
      onClick={() => path !== null && void download(path)}
      className="flex min-h-14 flex-col items-center justify-center rounded-lg bg-raised px-3 py-1 text-lg font-bold disabled:bg-transparent disabled:text-dim"
    >
      {busy ? "받는 중" : label}
      {path === null && <span className="text-sm font-normal">{file.reason}</span>}
    </button>
  );
}

function saveAs(blob: Blob, name: string): void {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = name;
  link.click();
  // 브라우저가 저장을 시작한 뒤에 주소를 거둡니다.
  setTimeout(() => URL.revokeObjectURL(link.href), 60_000);
}
