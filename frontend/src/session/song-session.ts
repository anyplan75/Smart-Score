// Copyright (c) 2026 anyplan75. All rights reserved.
import { buildClick, buildGuide } from "@/audio/cue-track";
import { type BandEngine, SAMPLE_RATE, type TrackSounds } from "@/audio/engine";
import { BeatGrid } from "@/timing/beat-grid";
import { planVoiceCues, type VoiceCue } from "@/timing/cues";
import {
  fetchMidiSound,
  fetchProject,
  fetchStem,
  fetchVoice,
  saveEdits,
  ServerError,
} from "@/서버연결/api";
import type { Edits, Project, StemId } from "@/서버연결/types";

// 키 버튼을 이어서 누르는 동안에는 기다렸다가 마지막 키만 준비합니다.
const KEY_WAIT_MS = 350;
const HISTORY_LIMIT = 100;
const UNDO_KEY_WAIT_MS = 1000;

export interface SessionState {
  project: Project;
  grid: BeatGrid;
  /** 화면에 먼저 보여 줄 키. 소리가 준비되면 project의 키와 같아집니다. */
  keyTarget: number;
  canUndo: boolean;
  canRedo: boolean;
  /** 미디 소리가 준비된 악기 */
  midiReady: ReadonlySet<StemId>;
  guide: "off" | "loading" | "on";
  /** 되풀이할 구간의 처음과 끝(초). 아직 정하지 않았으면 null */
  marks: { a: number | null; b: number | null };
  looping: boolean;
  error: string | null;
}

/** 열려 있는 곡 하나의 내용과 소리를 맞춰 둡니다. 고친 내용은 서버에 차례대로 저장합니다. */
export class SongSession {
  readonly engine: BandEngine;
  private state: SessionState;
  private readonly listeners = new Set<() => void>();
  private readonly abort = new AbortController();
  private queue: Promise<void> = Promise.resolve();
  private undoStack: Edits[] = [];
  private redoStack: Edits[] = [];
  private keyTimer: ReturnType<typeof setTimeout> | undefined;
  /** 지금 엔진에 든 소리가 어떤 내용으로 만든 것인지 */
  private readonly midiKeys = new Map<StemId, string>();
  private readonly clips = new Map<string, Float32Array>();
  private clickKey = "";
  private guideKey = "";

  constructor(project: Project, engine: BandEngine) {
    this.engine = engine;
    this.state = {
      project,
      grid: gridOf(project),
      keyTarget: project.edits.transpose,
      canUndo: false,
      canRedo: false,
      midiReady: new Set(),
      guide: "off",
      marks: { a: null, b: null },
      looping: false,
      error: null,
    };
    this.updateCues();
    void this.updateMidi();
  }

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  readonly snapshot = (): SessionState => this.state;

  dispose(): void {
    clearTimeout(this.keyTimer);
    this.abort.abort();
    this.listeners.clear();
    this.engine.dispose();
  }

  dismissError(): void {
    this.set({ error: null });
  }

  report(message: string): void {
    this.set({ error: message });
  }

  /** 지금까지의 수정 내용을 받아 새 수정 내용을 돌려주는 함수로 고칩니다. */
  edit(change: (edits: Edits, project: Project) => Edits): Promise<void> {
    return this.enqueue(async () => {
      const before = this.state.project.edits;
      const next = change(before, this.state.project);
      if (next === before) return;
      await this.commit(next);
      this.dismissError();
      this.undoStack = [...this.undoStack.slice(1 - HISTORY_LIMIT), before];
      this.redoStack = [];
      this.updateHistory();
    });
  }

  undo(): void {
    void this.travel(
      () => this.undoStack,
      () => this.redoStack,
    );
  }

  redo(): void {
    void this.travel(
      () => this.redoStack,
      () => this.undoStack,
    );
  }

  /** 지금 마디의 처음을 A로, 또는 지금 마디의 끝을 B로 정합니다. 둘 다 정해지면 되풀이합니다. */
  mark(side: "a" | "b"): void {
    const { grid, marks } = this.state;
    const index = grid.barAt(this.engine.position());
    const bar = grid.bars[Math.max(0, index)];
    if (!bar) return;
    let { a, b } = marks;
    if (side === "a") {
      a = index < 0 ? 0 : bar.start;
      if (b !== null && b <= a) b = null;
    } else {
      b = Math.min(bar.end, this.engine.duration);
      if (a !== null && a >= b) a = null;
    }
    this.set({ marks: { a, b } });
    this.setLooping(a !== null && b !== null);
  }

  readonly setLooping = (on: boolean): void => {
    const { a, b } = this.state.marks;
    const loop = on && a !== null && b !== null ? { from: a, to: b } : null;
    this.engine.setLoop(loop);
    this.set({ looping: loop !== null });
  };

  setKey(semitones: number): void {
    const keyTarget = Math.min(6, Math.max(-6, semitones));
    this.set({ keyTarget });
    clearTimeout(this.keyTimer);
    this.keyTimer = setTimeout(() => {
      void this.edit((edits) =>
        edits.transpose === keyTarget ? edits : { ...edits, transpose: keyTarget },
      );
    }, KEY_WAIT_MS);
  }

  /** 서버에서 악보 작업이 끝났을 때 곡을 다시 읽습니다. */
  refresh(): void {
    void this.enqueue(async () => {
      const project = await fetchProject(this.state.project.id, this.abort.signal);
      const renewed = project.edits.revision !== this.state.project.edits.revision;
      if (renewed) {
        // 음표를 다시 찾으면 예전 음표를 고친 기록은 되살릴 수 없습니다.
        this.undoStack = [];
        this.redoStack = [];
        this.updateHistory();
      }
      this.midiKeys.clear();
      this.show(project);
    });
  }

  async setGuide(on: boolean): Promise<void> {
    if (!on) {
      this.set({ guide: "off" });
      return;
    }
    this.set({ guide: "loading" });
    try {
      await this.updateGuide();
      // 준비하는 동안 다시 껐을 수 있습니다.
      if (this.state.guide === "loading") this.set({ guide: "on" });
    } catch (reason) {
      this.fail(reason, "음성 안내를 준비하지 못했습니다.");
      this.set({ guide: "off" });
    }
  }

  private async travel(from: () => Edits[], to: () => Edits[]): Promise<void> {
    await this.enqueue(async () => {
      const target = from().at(-1);
      if (!target) return;
      const before = this.state.project.edits;
      await this.commit(target);
      from().pop();
      to().push(before);
      this.updateHistory();
    });
  }

  private enqueue(step: () => Promise<void>): Promise<void> {
    this.queue = this.queue.then(step).catch((reason) => {
      this.fail(reason, "고친 내용을 저장하지 못했습니다.");
      this.set({ keyTarget: this.state.project.edits.transpose });
    });
    return this.queue;
  }

  private async commit(edits: Edits): Promise<void> {
    const { id, edits: current } = this.state.project;
    const project = await saveEdits(id, { ...edits, revision: current.revision });
    if (project.edits.transpose !== current.transpose) {
      // 새 키의 소리를 모두 준비한 뒤 한순간에 바꿔야 조가 섞여 들리지 않습니다.
      try {
        await this.changeKey(project);
      } catch (reason) {
        // 새로고침하거나 다른 곡을 열어 멈춘 것이면 바꾼 키를 그대로 둡니다. 새로고침은 잠시 기다려 봐야 구별됩니다.
        await new Promise((resolve) => setTimeout(resolve, UNDO_KEY_WAIT_MS));
        if (this.abort.signal.aborted) throw reason;
        await saveEdits(id, { ...current, revision: project.edits.revision }).then((restored) =>
          this.show(restored),
        );
        throw reason;
      }
    }
    this.show(project);
  }

  private show(project: Project): void {
    this.set({ project, grid: gridOf(project), keyTarget: project.edits.transpose });
    this.updateCues();
    void this.updateMidi();
  }

  private async changeKey(project: Project): Promise<void> {
    const sounds = new Map<StemId, TrackSounds>();
    const keys = new Map<StemId, string>();
    await Promise.all(
      project.stems.map(async ({ id }) => {
        if (id === "drums") return;
        const [original, midi] = await Promise.all([
          this.load(fetchStem(project.id, id, project.edits.transpose, this.abort.signal)),
          this.loadMidi(project, id),
        ]);
        sounds.set(id, { original, midi });
        keys.set(id, midiKey(project, id));
      }),
    );
    this.engine.replace(sounds);
    for (const [id, key] of keys) this.midiKeys.set(id, key);
  }

  private async updateMidi(): Promise<void> {
    const { project } = this.state;
    await Promise.all(
      project.stems.map(async ({ id }) => {
        const key = midiKey(project, id);
        if (this.midiKeys.get(id) === key) return;
        this.midiKeys.set(id, key);
        try {
          const midi = await this.loadMidi(project, id);
          // 만드는 동안 또 고쳤으면 더 새로운 소리가 곧 옵니다.
          if (this.midiKeys.get(id) === key) this.engine.replace(new Map([[id, { midi }]]));
        } catch (reason) {
          this.midiKeys.delete(id);
          this.fail(reason, "미디 소리를 만들지 못했습니다.");
        }
      }),
    );
    if (this.abort.signal.aborted) return;
    this.set({
      midiReady: new Set(
        project.stems.map((stem) => stem.id).filter((id) => this.engine.hasMidi(id)),
      ),
    });
  }

  private async loadMidi(project: Project, id: StemId): Promise<AudioBuffer | null> {
    const performance = project.performances.find((item) => item.stem_id === id);
    if (!performance || performance.notes.length === 0) return null;
    return this.load(fetchMidiSound(project.id, id, this.abort.signal));
  }

  private async load(data: Promise<ArrayBuffer>): Promise<AudioBuffer> {
    return this.engine.decode(await data);
  }

  private updateCues(): void {
    const { project, grid } = this.state;
    const key = JSON.stringify([project.beats, project.meters]);
    if (key !== this.clickKey) {
      this.clickKey = key;
      this.engine.setCue("click", buildClick(grid, this.length, SAMPLE_RATE));
    }
    if (this.state.guide !== "off") {
      this.updateGuide().catch((reason) =>
        this.fail(reason, "음성 안내를 준비하지 못했습니다."),
      );
    }
  }

  private async updateGuide(): Promise<void> {
    const { project, grid } = this.state;
    const key = JSON.stringify([project.beats, project.meters, project.song_form]);
    if (key === this.guideKey) return;
    // 어떤 말이 필요한지 먼저 알아내 내려받고, 실제 길이로 시각을 다시 정합니다.
    const needed = planVoiceCues(project.song_form, grid, () => 0);
    await Promise.all(needed.map((cue) => this.loadClip(cue)));
    if (this.state.grid !== grid) return this.updateGuide();
    const cues = planVoiceCues(project.song_form, grid, (word, fast) => {
      return (this.clips.get(clipKey(word, fast))?.length ?? 0) / SAMPLE_RATE;
    });
    const clip = (cue: VoiceCue) =>
      this.clips.get(clipKey(cue.word, cue.fast)) ?? new Float32Array();
    this.engine.setCue("guide", buildGuide(cues, clip, this.length, SAMPLE_RATE));
    this.guideKey = key;
  }

  private async loadClip({ word, fast }: VoiceCue): Promise<void> {
    const key = clipKey(word, fast);
    if (this.clips.has(key)) return;
    const buffer = await this.load(fetchVoice(word, fast));
    this.clips.set(key, buffer.getChannelData(0));
  }

  private get length(): number {
    return Math.ceil(this.engine.duration * SAMPLE_RATE);
  }

  private updateHistory(): void {
    this.set({ canUndo: this.undoStack.length > 0, canRedo: this.redoStack.length > 0 });
  }

  private fail(reason: unknown, message: string): void {
    if (this.abort.signal.aborted) return;
    this.set({ error: reason instanceof ServerError ? reason.message : message });
  }

  private set(change: Partial<SessionState>): void {
    this.state = { ...this.state, ...change };
    for (const listener of this.listeners) listener();
  }
}

function gridOf(project: Project): BeatGrid {
  const base = project.analysis?.time_signature ?? { numerator: 4, denominator: 4 };
  return new BeatGrid(project.beats, project.meters, base);
}

/** 이 값이 같으면 미디 소리도 같습니다. */
function midiKey(project: Project, id: StemId): string {
  const { transpose, offset_ms: offset, notes } = project.edits;
  const edits = notes.filter((note) => note.stem_id === id);
  const count = project.performances.find((item) => item.stem_id === id)?.notes.length ?? 0;
  return JSON.stringify([id === "drums" ? 0 : transpose, offset, edits, count]);
}

function clipKey(word: string, fast: boolean): string {
  return `${word}/${fast}`;
}
