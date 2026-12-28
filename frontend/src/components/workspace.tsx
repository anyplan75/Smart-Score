// Copyright (c) 2026 anyplan75. All rights reserved.
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import { type BandEngine, type OutputMode, PlaybackError } from "@/audio/engine";
import { dbToGain, faderToDb, type Mix, trackGains, type TrackMix, UNITY_FADER } from "@/audio/mix";
import { usePedal } from "@/controls/use-pedal";
import type { SongCache } from "@/session/song-cache";
import type { SongSession } from "@/session/song-session";
import type { StageHost } from "@/stage/host";
import { HOST } from "@/stage/messages";
import { findSection, sectionsOf } from "@/timing/sections";
import type { StemId, Transcription } from "@/서버연결/types";
import { useDeviceSettings } from "@/설정/device-settings";
import { isTyping } from "./controls";
import { ExportPanel } from "./export-panel";
import { LiveBar, type View } from "./live-bar";
import { Mixer } from "./mixer";
import { NoteEditor } from "./note-editor";
import { Notice } from "./notice";
import { ScorePanel } from "./score-panel";
import { SectionBar } from "./section-bar";
import { StageBar } from "./stage-bar";
import { StagePanel } from "./stage-panel";
import { StageStatus } from "./stage-status";
import { Timeline } from "./timeline";
import { TransportBar } from "./transport-bar";

const INITIAL_TRACK: TrackMix = {
  source: "original",
  fader: UNITY_FADER,
  muted: false,
  soloed: false,
};

interface Props {
  session: SongSession;
  host: StageHost;
  cache: SongCache;
  onOpenSong: (id: string) => void;
  transcription: Transcription;
  onOpenList?: () => void;
}

export function Workspace({ session, host, cache, onOpenSong, transcription, onOpenList }: Props) {
  const { engine } = session;
  const state = useSyncExternalStore(session.subscribe, session.snapshot, session.snapshot);
  const { project, grid, midiReady, guide } = state;
  const { stage } = useDeviceSettings();
  const noticeRef = useRef<string | null>(null);
  const [mix, setMix] = useState<Mix>(
    () => Object.fromEntries(project.stems.map((stem) => [stem.id, INITIAL_TRACK])) as Mix,
  );
  const [cueFader, setCueFader] = useState(UNITY_FADER);
  const [click, setClick] = useState(false);
  const [output, setOutput] = useState<OutputMode>("stereo");
  const [view, setView] = useState<View>("wave");
  const [mixerOpen, setMixerOpen] = useState(true);
  /** 단추 줄을 숨기고 악보를 크게 봅니다. */
  const [large, setLarge] = useState(false);
  const [exporting, setExporting] = useState(false);
  const closeExport = useCallback(() => setExporting(false), []);
  const playing = useSyncExternalStore(engine.subscribe, engine.isPlaying, () => false);
  const gains = trackGains(mix);
  const [staging, setStaging] = useState(false);
  const staged = useSyncExternalStore(host.subscribe, host.snapshot, host.snapshot);
  const locked = staged.snapshot?.open === true && staged.snapshot.leader !== HOST;
  const sections = useMemo(() => sectionsOf(project.song_form, grid), [project.song_form, grid]);

  useEffect(() => host.attach(project.id, session), [host, project.id, session]);
  // 수정 화면에서는 화살표 글쇠로 음표를 옮기므로 페달을 쓰지 않습니다.
  usePedal((action) => {
    if (locked) return;
    if (action === "play") {
      if (engine.isPlaying()) engine.pause();
      else void startPlayback(session);
      return;
    }
    const target = findSection(sections, engine.position(), action);
    if (target) host.jump(target.name, target.time);
  }, view !== "edit");

  useEffect(() => engine.setGains(trackGains(mix)), [engine, mix]);
  useEffect(() => {
    engine.setSources(
      Object.fromEntries(Object.entries(mix).map(([id, track]) => [id, track.source])) as Record<
        StemId,
        TrackMix["source"]
      >,
    );
  }, [engine, mix, midiReady]);
  useEffect(() => {
    engine.setCueGains({
      click: click ? 1 : 0,
      guide: guide === "on" ? 1 : 0,
      all: dbToGain(faderToDb(cueFader)),
    });
  }, [engine, click, guide, cueFader]);
  useEffect(() => engine.setOutput(output), [engine, output]);
  useSpaceKey(session);

  // 음표를 새로 찾거나 파일을 다시 만들기 시작하고 끝낼 때마다 곡 내용을 다시 읽습니다.
  const progress = `${transcription.status}/${transcription.task}/${transcription.revision}`;
  const seen = useRef(progress);
  useEffect(() => {
    if (progress === seen.current) return;
    seen.current = progress;
    session.refresh();
  }, [session, progress]);

  const changeView = (next: View) => {
    setView(next);
    setMixerOpen(next === "wave");
  };

  return (
    <>
      {state.error && <Notice onClose={() => session.dismissError()}>{state.error}</Notice>}
      <TransportBar
        project={project}
        grid={grid}
        engine={engine}
        playing={playing}
        locked={locked}
        onPlay={() => void startPlayback(session)}
        exporting={exporting}
        onExport={() => setExporting((open) => !open)}
        onShrink={large ? () => setLarge(false) : undefined}
      />
      {!large && (
        <LiveBar
          session={session}
          state={state}
          onOpenList={onOpenList}
          view={view}
          onView={changeView}
          mixerOpen={mixerOpen}
          onMixer={setMixerOpen}
          click={click}
          onClick={setClick}
          output={output}
          onOutput={setOutput}
          staging={staging}
          onStaging={setStaging}
          hubLost={staged.snapshot?.cue?.state === "lost"}
          smartcue={staged.snapshot?.smartcue ?? null}
        />
      )}
      <StageStatus host={host} state={staged} />
      {view !== "edit" && (
        <SectionBar
          session={session}
          state={state}
          sections={sections}
          host={host}
          snapshot={staged.snapshot}
          locked={locked}
          editable={!large}
          onOpenSong={onOpenSong}
        />
      )}
      <div className="relative flex min-h-0 flex-1 flex-col">
        {staging && !large && (
          <StagePanel
            host={host}
            snapshot={staged.snapshot}
            songId={project.id}
            title={project.title}
            locked={locked}
            onOpenSong={onOpenSong}
            onClose={() => setStaging(false)}
          />
        )}
        {view === "wave" && (
          <Timeline stems={project.stems} engine={engine} gains={gains} loop={engine.loop} />
        )}
        {view === "score" && (
          <ScorePanel
            session={session}
            state={state}
            sections={sections}
            noticeRef={noticeRef}
            cached={cache.scoreOf(project.id)}
            locked={locked}
            large={large}
            onEnlarge={() => setLarge(true)}
          />
        )}
        {view === "edit" && <NoteEditor session={session} state={state} />}
        {mixerOpen && !large && (
          <Mixer
            project={project}
            engine={engine}
            transcription={transcription}
            midiReady={midiReady}
            mix={mix}
            onMix={(id, change) => setMix((current) => ({ ...current, [id]: { ...current[id], ...change } }))}
            cueFader={cueFader}
            onCueFader={setCueFader}
          />
        )}
        {exporting && <ExportPanel project={project} transcription={transcription} onClose={closeExport} />}
      </div>
      {/* 악보가 정한 예고를 같은 화면에서 바로 보여 주도록 악보 뒤에 그리고, 자리만 맨 위로 옮깁니다. */}
      {view === "score" && <StageBar grid={grid} engine={engine} stage={stage} noticeRef={noticeRef} />}
    </>
  );
}

function useSpaceKey(session: SongSession): void {
  useEffect(() => {
    const { engine } = session;
    // 글자를 적는 중이 아니면 스페이스바는 어떤 버튼이 선택돼 있어도 항상 재생·일시정지입니다.
    const isSpace = (event: KeyboardEvent) => event.code === "Space" && !isTyping(event.target);
    const onKeyDown = (event: KeyboardEvent) => {
      if (!isSpace(event)) return;
      event.preventDefault();
      if (event.repeat) return;
      if (engine.isPlaying()) engine.pause();
      else void startPlayback(session);
    };
    const onKeyUp = (event: KeyboardEvent) => {
      if (isSpace(event)) event.preventDefault();
    };
    window.addEventListener("keydown", onKeyDown);
    window.addEventListener("keyup", onKeyUp);
    return () => {
      window.removeEventListener("keydown", onKeyDown);
      window.removeEventListener("keyup", onKeyUp);
    };
  }, [session]);
}

async function startPlayback(session: SongSession): Promise<void> {
  const engine: BandEngine = session.engine;
  try {
    session.dismissError();
    await engine.play();
  } catch (reason) {
    session.report(reason instanceof PlaybackError ? reason.message : "재생을 시작하지 못했습니다.");
  }
}
