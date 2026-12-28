// Copyright (c) 2026 anyplan75. All rights reserved.
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from "react";
import type { PedalAction } from "@/controls/pedal";
import { usePedal } from "@/controls/use-pedal";
import type { Part } from "@/stage/messages";
import { neighbor, PART_NAMES } from "@/stage/names";
import { type Joined, keepScreenOn } from "@/team/device";
import { Library, stemsOf } from "@/team/library";
import { PracticePlayer } from "@/team/practice";
import { type Refusal, TeamSession, type TeamState } from "@/team/team-session";
import { BeatGrid } from "@/timing/beat-grid";
import { findSection, type Section, sectionsOf } from "@/timing/sections";
import {
  changeSettings,
  type InstrumentSetup,
  STANDARD_SETUP,
  useDeviceSettings,
  ZOOMS,
} from "@/설정/device-settings";
import { Button, Select } from "../controls";
import { Notice } from "../notice";
import { PedalSettings } from "../pedal-settings";
import { QuickBar } from "../quick-bar";
import { ScoreSettings } from "../score-settings";
import { ScoreSheet } from "../score-sheet";
import { StageBar } from "../stage-bar";
import { useNamedSections } from "../use-named-sections";
import { NoteLayer, type Tool } from "./note-layer";
import { PracticeBar } from "./practice-bar";
import { useMarks } from "./use-marks";
import { setupKeyOf, useTeamSong } from "./use-team-song";

const PARTS = Object.entries(PART_NAMES) as [Part, string][];
const TOOLS: readonly (readonly [Tool, string])[] = [
  ["pen", "펜"],
  ["memo", "메모"],
  ["eraser", "지우개"],
];
const REFUSALS: Record<Refusal, string> = {
  ended: "합주 세션이 끝났습니다.",
  badToken: "끝난 세션입니다. 리더 화면의 QR 코드를 다시 찍어 주세요.",
  replaced: "이 기기의 다른 창에서 합주를 보고 있습니다.",
};
/** 이보다 낮은 화면(가로로 든 휴대폰)에서는 악보가 넓게 보이도록 단추 줄을 접어 둡니다. */
const LOW_SCREEN = 500;

interface Props {
  joined: Joined;
  lead: boolean;
  onPart: (part: Part) => void;
}

export function TeamStage({ joined, lead, onPart }: Props) {
  const { token, key, part } = joined;
  const [team] = useState(() => new TeamSession(token, key, part, lead));
  const [library] = useState(() => new Library(token));
  const state = useSyncExternalStore(team.subscribe, team.snapshot, team.snapshot);
  const { session } = state;
  const connected = state.link === "connected";
  const { song, view: plain, error } = useTeamSong(library, session, part, connected);
  const [practice, setPractice] = useState<PracticePlayer | null>(null);
  const [menu, setMenu] = useState(() => innerHeight >= LOW_SCREEN);
  const [panel, setPanel] = useState<"score" | "pedal" | null>(null);
  const [largest, setLargest] = useState(false);
  const [tool, setTool] = useState<Tool | null>(null);
  const [awake, setAwake] = useState<boolean | null>(null);
  const noticeRef = useRef<string | null>(null);
  const settings = useDeviceSettings();

  useEffect(() => {
    team.start();
    return () => team.stop();
  }, [team]);
  useEffect(() => team.setPart(part), [team, part]);
  useEffect(() => team.setPracticing(practice !== null), [team, practice]);
  useEffect(() => () => practice?.dispose(), [practice]);
  useEffect(() => keepScreenOn(setAwake), []);
  useEffect(() => {
    if (song) team.follower.setDuration(song.duration_sec);
  }, [team, song]);

  const grid = useMemo(
    () => (song ? new BeatGrid(song.beats, song.meters, song.time_signature) : null),
    [song],
  );
  const sections = useMemo(() => (song && grid ? sectionsOf(song.song_form, grid) : []), [song, grid]);
  const view = useNamedSections(plain, sections);
  const notes = useMarks(song ? `${song.id}/${part}` : null);

  // 리더가 곡을 바꾸면 연습하던 곡은 끝났으므로 따라갑니다.
  const songId = session?.transport.song_id ?? null;
  const [practiced, setPracticed] = useState<string | null>(null);
  if (practice && practiced !== songId) setPractice(null);

  const player = practice ?? team.follower;
  const leads = session !== null && session.leader === session.you;
  const asking = session?.requests.includes(session.you) ?? false;
  const next = session ? neighbor(session.setlist, songId, 1) : null;
  const playing = useSyncExternalStore(player.subscribe, player.isPlaying, () => false);

  const jump = (section: Section) => {
    if (practice) practice.seek(section.time);
    else if (leads) team.command({ action: "seek", position: section.time, jump: section.name });
  };
  const toggle = () => {
    if (practice) {
      if (practice.isPlaying()) practice.pause();
      else practice.play();
    } else if (leads) team.command({ action: playing ? "pause" : "play" });
  };
  usePedal((action: PedalAction) => {
    if (action === "play") return toggle();
    const target = findSection(sections, player.position(), action);
    if (target) jump(target);
  });

  const release = () => {
    if (!song) return;
    setPracticed(songId);
    setPractice(new PracticePlayer(song.duration_sec, team.follower.position()));
  };
  const closePanel = useCallback(() => setPanel(null), []);
  const stem = song && part !== "all" ? (stemsOf(song, part)[0] ?? null) : null;
  const setupKey = song ? setupKeyOf(song, part) : "";
  const setup = settings.setups[setupKey] ?? STANDARD_SETUP;
  const changeSetup = (change: Partial<InstrumentSetup>) =>
    changeSettings((now) => ({
      ...now,
      setups: { ...now.setups, [setupKey]: { ...setup, ...change } },
    }));
  const size = Math.max(0, ZOOMS.indexOf(settings.zoom));
  const resize = (index: number) => changeSettings((now) => ({ ...now, zoom: ZOOMS[index] }));

  return (
    <div className="relative flex h-dvh flex-col overflow-hidden pr-[env(safe-area-inset-right)] pl-[env(safe-area-inset-left)] select-none">
      <Status state={state} />
      {state.error && <Notice onClose={() => team.dismissError()}>{state.error}</Notice>}
      <header className="flex h-14 shrink-0 items-center gap-2 border-b border-line bg-panel px-2">
        <Button className="h-11!" on={menu} onClick={() => setMenu(!menu)}>
          메뉴
        </Button>
        <h1 data-testid="song-title" className="min-w-0 flex-1 truncate text-lg font-bold">
          {song?.title}
        </h1>
        {leads && <strong className="shrink-0 text-lg text-solo">리더</strong>}
        {practice ? (
          <Button className="h-11! bg-solo! text-stage" onClick={() => setPractice(null)}>
            리더 동기화 복귀
          </Button>
        ) : (
          <Button className="h-11!" disabled={!song} onClick={release}>
            동기화 일시 해제
          </Button>
        )}
      </header>
      {menu && (
        <div className="flex shrink-0 gap-2 overflow-x-auto border-b border-line bg-panel px-2 py-2 [scrollbar-width:none]">
          <Select label="파트" value={part} options={PARTS} onChange={onPart} />
          <Button aria-label="악보 작게" disabled={size <= 0} onClick={() => resize(size - 1)}>
            축소
          </Button>
          <Button
            aria-label="악보 크게"
            disabled={largest || size >= ZOOMS.length - 1}
            onClick={() => resize(size + 1)}
          >
            확대
          </Button>
          {TOOLS.map(([id, name]) => (
            <Button key={id} on={tool === id} onClick={() => setTool(tool === id ? null : id)}>
              {name}
            </Button>
          ))}
          <Button disabled={!notes.canUndo} onClick={notes.undo}>
            되돌리기
          </Button>
          <Button on={panel === "score"} onClick={() => setPanel(panel === "score" ? null : "score")}>
            설정
          </Button>
          <Button on={panel === "pedal"} onClick={() => setPanel(panel === "pedal" ? null : "pedal")}>
            페달
          </Button>
          <Button
            on={leads || asking}
            color="bg-solo"
            disabled={!connected}
            onClick={() => team.setLead(!leads && !asking)}
          >
            {leads ? "리더 내려놓기" : asking ? "허락 기다리는 중" : "리더 맡기"}
          </Button>
        </div>
      )}
      {menu && tool && !notes.kept && (
        <Notice>이 브라우저는 저장을 막아, 창을 닫으면 필기가 사라집니다.</Notice>
      )}
      {menu && awake === false && !settings.sleepNoticeClosed && (
        <Notice onClose={() => changeSettings((now) => ({ ...now, sleepNoticeClosed: true }))}>
          화면이 꺼지지 않게 기기 설정에서 자동 잠금을 꺼 주세요.
        </Notice>
      )}
      {practice && song && grid && (
        <PracticeBar
          player={practice}
          grid={grid}
          library={library}
          songId={song.id}
          onError={(message) => team.report(message)}
        />
      )}
      {(practice || leads) && sections.length > 0 && (
        <QuickBar sections={sections} player={player} onPick={jump}>
          {leads && !practice && (
            <>
              <Button
                className={`h-16! w-24 text-stage ${playing ? "bg-solo!" : "bg-play!"}`}
                disabled={!connected || !session?.transport.ready}
                onClick={toggle}
              >
                {!session?.transport.ready ? "준비 중" : playing ? "정지" : "재생"}
              </Button>
              {next && (
                <Button className="h-16!" onClick={() => team.command({ action: "song", song_id: next })}>
                  다음 곡
                </Button>
              )}
            </>
          )}
        </QuickBar>
      )}
      <div className="relative flex min-h-0 flex-1 flex-col">
        {panel === "score" && (
          <ScoreSettings stem={stem} setup={setup} onSetup={changeSetup} onClose={closePanel} />
        )}
        {panel === "pedal" && (
          <section
            aria-label="페달"
            className="absolute inset-y-0 left-0 z-10 flex w-80 flex-col gap-4 overflow-y-auto border-r border-line bg-panel p-4"
          >
            <PedalSettings />
            <Button onClick={closePanel}>닫기</Button>
          </section>
        )}
        {view && grid ? (
          <ScoreSheet
            view={view}
            grid={grid}
            engine={player}
            turnBeats={settings.turnBeats}
            stage={settings.stage}
            noticeRef={noticeRef}
            zoom={settings.zoom}
            onLargest={setLargest}
          >
            {(layout) => (
              <NoteLayer
                layout={layout}
                marks={notes.marks}
                tool={menu ? tool : null}
                onChange={notes.change}
              />
            )}
          </ScoreSheet>
        ) : (
          <p role="status" className="m-auto px-6 text-center text-xl text-dim">
            {error ?? (songId ? "악보를 불러오는 중입니다." : "리더가 곡을 고르면 악보가 나타납니다.")}
          </p>
        )}
      </div>
      {view && grid && <StageBar grid={grid} engine={player} stage={settings.stage} noticeRef={noticeRef} />}
      {state.jumped && !practice && (
        <div
          role="status"
          data-testid="jump-notice"
          className="pointer-events-none absolute inset-x-0 top-0 z-30 flex h-20 items-center justify-center bg-solo px-4 text-4xl font-extrabold text-black"
        >
          <span className="truncate">다음 구간: {state.jumped}</span>
        </div>
      )}
    </div>
  );
}

function Status({ state }: { state: TeamState }) {
  const { link, session, refused } = state;
  const text = refused
    ? REFUSALS[refused]
    : link === "lost"
      ? "연결이 끊겼습니다. 다시 연결하는 중입니다."
      : session && !session.host_connected
        ? "리더 화면이 닫혀 있습니다."
        : null;
  if (!text) return null;
  return (
    <p
      role="alert"
      data-testid="link-status"
      className="shrink-0 bg-mute px-4 py-1 text-center text-lg font-bold text-stage"
    >
      {text}
    </p>
  );
}
