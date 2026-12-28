// Copyright (c) 2026 anyplan75. All rights reserved.
import { type Loop, PlaybackClock } from "@/timing/clock";
import type { Player } from "@/timing/player";
import { gainToDb, METER_FLOOR_DB, type Source } from "./mix";
import type { StemId } from "@/서버연결/types";

// 스템과 같은 샘플레이트를 써서 재생할 때 다시 변환하지 않게 합니다.
export const SAMPLE_RATE = 44_100;
const START_DELAY_SEC = 0.06;
const RAMP_SEC = 0.012;
const FADE_SEC = 0.015;
// 되풀이할 때 구간 끝과 처음의 파형이 이어지지 않아 나는 '틱' 소리를 막는 길이
const SEAM_OUT_SEC = 0.004;
const SEAM_IN_SEC = 0.0015;
const RESUME_TIMEOUT_MS = 3000;
const WAVEFORM_BINS = 2400;
const KNEE = 0.8;
const CEILING_RANGE = 4;
// 한가운데가 정확히 0이 되도록 홀수로 둡니다.
const CEILING_POINTS = 8193;

/** stereo는 일반 재생, split은 왼쪽에 클릭과 안내, 오른쪽에 반주를 보내는 공연용 출력입니다. */
export type OutputMode = "stereo" | "split";
export type CueId = "click" | "guide";
type Levels = [number, number];

interface Track {
  original: Lane;
  midi: Lane;
  /** 페이더, 음소거, 솔로 */
  gain: GainNode;
  meters: Meters;
  peaks: Float32Array;
}

export interface TrackSounds {
  original?: AudioBuffer;
  /** null이면 연주할 음표가 없습니다. */
  midi?: AudioBuffer | null;
}

export class PlaybackError extends Error {}

/** 지금부터 delay초 뒤에 곡의 position이 들립니다. */
export interface Anchor {
  position: number;
  delay: number;
}

/**
 * 원곡 6트랙, 미디 연주, 클릭, 음성 안내를 하나의 시계로 재생합니다.
 *
 * 모든 소리는 곡과 길이가 같은 데이터이고 똑같은 시각과 위치에서 시작하므로 표본 단위로 맞습니다.
 * 원곡과 미디는 늘 함께 흐르고 들리는 쪽만 바꾸기 때문에, 재생 중에 바꿔도 위치가 밀리지 않습니다.
 */
export class BandEngine implements Player {
  readonly duration: number;
  readonly clock = new PlaybackClock();
  private readonly context: AudioContext;
  private readonly output: Output;
  private readonly tracks = new Map<StemId, Track>();
  private readonly cues: Record<CueId, Lane>;
  private readonly cueGain: GainNode;
  private readonly cueMeters: Meters;
  private readonly seam: Seam;
  private repeat: Loop | null = null;
  private readonly listeners = new Set<() => void>();
  private timer: ConstantSourceNode | null = null;
  private starting = false;
  /** 다른 기기가 리더인 동안에는 이 화면의 버튼으로 소리를 움직이지 않습니다. */
  locked = false;

  private constructor(context: AudioContext, originals: Map<StemId, AudioBuffer>) {
    this.context = context;
    this.output = new Output(context);
    this.seam = new Seam(context, this.output.music);
    this.duration = Math.max(...[...originals.values()].map((buffer) => buffer.duration));
    for (const [id, buffer] of originals) {
      const gain = new GainNode(context);
      const track: Track = {
        original: new Lane(context, gain, 1),
        midi: new Lane(context, gain, 0),
        gain,
        meters: new Meters(context, gain),
        peaks: measurePeaks(buffer),
      };
      track.original.buffer = buffer;
      gain.connect(this.seam.input);
      this.tracks.set(id, track);
    }
    this.cueGain = new GainNode(context);
    this.cueGain.connect(this.output.cue);
    this.cueMeters = new Meters(context, this.cueGain);
    this.cues = {
      click: new Lane(context, this.cueGain, 0),
      guide: new Lane(context, this.cueGain, 0),
    };
    // 이어폰이 빠지거나 전화가 와서 시스템이 소리를 멈추면 화면도 멈춤으로 맞춥니다.
    context.onstatechange = () => {
      if (this.clock.running && context.state !== "running") this.obey(() => this.pause());
    };
  }

  static async load(
    stemIds: readonly StemId[],
    fetchStem: (id: StemId) => Promise<ArrayBuffer>,
    onLoaded: (count: number) => void,
    signal: AbortSignal,
  ): Promise<BandEngine> {
    const context = new AudioContext({ sampleRate: SAMPLE_RATE, latencyHint: "interactive" });
    let count = 0;
    try {
      const loaded = await Promise.all(
        stemIds.map(async (id) => {
          const buffer = await context.decodeAudioData(await fetchStem(id));
          signal.throwIfAborted();
          onLoaded(++count);
          return [id, buffer] as const;
        }),
      );
      return new BandEngine(context, new Map(loaded));
    } catch (error) {
      void context.close();
      throw error;
    }
  }

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  readonly isPlaying = (): boolean => this.clock.running;

  /** 지금 되풀이하는 구간. 끄면 null입니다. */
  get loop(): Loop | null {
    return this.repeat;
  }

  /** 지금 스피커에서 들리는 위치(초) */
  position(): number {
    return Math.min(this.duration, this.clock.songAt(this.heardTime));
  }

  /** 다른 기기의 화면을 맞출 기준점. 소리가 스피커로 나오기까지 걸리는 시간도 들어 있습니다. */
  anchor(): Anchor {
    const delay = this.clock.running ? Math.max(0, this.clock.startsAt - this.heardTime) : 0;
    return { position: this.position(), delay };
  }

  /** 잠겨 있어도 리더의 명령은 따릅니다. */
  obey<Result>(action: () => Result): Result {
    const { locked } = this;
    this.locked = false;
    try {
      return action();
    } finally {
      this.locked = locked;
    }
  }

  async play(): Promise<void> {
    if (this.locked || this.clock.running || this.starting) return;
    this.starting = true;
    try {
      await this.resumeContext();
      this.startAll(this.position());
      this.notify();
    } finally {
      this.starting = false;
    }
  }

  pause(): void {
    if (this.locked || !this.clock.running) return;
    this.halt(this.position());
    this.notify();
  }

  seek(seconds: number): void {
    if (this.locked) return;
    const target = this.playable(seconds);
    if (this.clock.running) {
      this.halt(target);
      this.startAll(target);
    } else {
      this.clock.stop(target);
    }
    this.notify();
  }

  /**
   * 구간을 되풀이하거나 그만둡니다. 구간 밖에 있으면 구간 처음으로 갑니다.
   * 소리마다 표본 하나까지 같은 자리에서 되돌아가므로 몇 번을 돌아도 서로 밀리지 않습니다.
   */
  setLoop(loop: Loop | null): void {
    const position = this.position();
    const snap = (seconds: number) => Math.round(seconds * SAMPLE_RATE) / SAMPLE_RATE;
    this.repeat = loop && { from: snap(loop.from), to: snap(Math.min(loop.to, this.duration)) };
    if (this.playable(position) !== position) {
      this.obey(() => this.seek(position));
      return;
    }
    if (this.clock.running) {
      this.clock.start(this.heardTime, position, this.repeat);
      const when = this.context.currentTime + START_DELAY_SEC;
      const offset = this.clock.songAt(when);
      for (const lane of this.lanes) {
        lane.stop(when);
        lane.start(when, offset, this.repeat, FADE_SEC);
      }
      this.seam.stop(when);
      this.seam.start(when, offset, this.repeat);
      this.watchEnd(when, offset);
    }
    this.notify();
  }

  decode(data: ArrayBuffer): Promise<AudioBuffer> {
    return this.context.decodeAudioData(data);
  }

  hasMidi(id: StemId): boolean {
    return this.tracks.get(id)?.midi.buffer != null;
  }

  /** 여러 트랙의 소리를 한순간에 바꿉니다. 재생 중이면 위치를 지키며 짧게 이어 붙입니다. */
  replace(sounds: ReadonlyMap<StemId, TrackSounds>): void {
    const swaps: [Lane, AudioBuffer | null][] = [];
    for (const [id, { original, midi }] of sounds) {
      const track = this.tracks.get(id);
      if (track && original) swaps.push([track.original, original]);
      if (track && midi !== undefined) swaps.push([track.midi, midi]);
    }
    this.swap(swaps);
    this.notify();
  }

  setCue(id: CueId, samples: Float32Array<ArrayBuffer>): void {
    const buffer = new AudioBuffer({ length: samples.length, sampleRate: SAMPLE_RATE });
    buffer.copyToChannel(samples, 0);
    this.swap([[this.cues[id], buffer]]);
  }

  setSources(sources: Record<StemId, Source>): void {
    for (const [id, track] of this.tracks) {
      const midi = sources[id] === "midi" && track.midi.buffer !== null;
      this.ramp(track.midi.output, midi ? 1 : 0);
      this.ramp(track.original.output, midi ? 0 : 1);
    }
  }

  setGains(gains: Record<StemId, number>): void {
    for (const [id, track] of this.tracks) this.ramp(track.gain, gains[id]);
  }

  setCueGains(gains: Record<CueId | "all", number>): void {
    this.ramp(this.cues.click.output, gains.click);
    this.ramp(this.cues.guide.output, gains.guide);
    this.ramp(this.cueGain, gains.all);
  }

  setOutput(mode: OutputMode): void {
    this.output.select(mode, (node, value) => this.ramp(node, value));
  }

  /** 페이더와 음소거를 거친 좌우 최고 레벨(dBFS) */
  levels(id: StemId | "cue"): Levels {
    const meters = id === "cue" ? this.cueMeters : this.tracks.get(id)?.meters;
    if (!meters || !this.clock.running) return [METER_FLOOR_DB, METER_FLOOR_DB];
    return meters.read();
  }

  /** 파형 그림용 최고값(0~1) 목록 */
  peaks(id: StemId): Float32Array {
    return this.tracks.get(id)?.peaks ?? new Float32Array();
  }

  dispose(): void {
    this.context.onstatechange = null;
    this.halt(0);
    this.listeners.clear();
    void this.context.close();
  }

  /** 지금 스피커에서 나오는 소리를 보낸 시각 */
  private get heardTime(): number {
    return this.context.currentTime - (this.context.outputLatency || 0);
  }

  /** 되풀이하는 중이면 구간 밖의 위치를 구간 처음으로 바꿉니다. */
  private playable(seconds: number): number {
    const { repeat } = this;
    if (repeat && (seconds < repeat.from || seconds >= repeat.to)) return repeat.from;
    return Math.min(this.duration, Math.max(0, seconds));
  }

  private get lanes(): Lane[] {
    const tracks = [...this.tracks.values()].flatMap((track) => [track.original, track.midi]);
    return [...tracks, this.cues.click, this.cues.guide];
  }

  private ramp(node: GainNode, value: number): void {
    // 값을 순간적으로 바꾸면 '틱' 소리가 나므로 아주 짧게 이어 줍니다.
    node.gain.setTargetAtTime(value, this.context.currentTime, RAMP_SEC);
  }

  private async resumeContext(): Promise<void> {
    if (this.context.state === "running") return;
    // 출력 장치가 없으면 resume()이 끝나지 않으므로 기다리는 시간을 제한합니다.
    let timer: ReturnType<typeof setTimeout> | undefined;
    const timeout = new Promise<never>((_, reject) => {
      timer = setTimeout(
        () => reject(new PlaybackError("오디오 출력 장치를 열 수 없습니다.")),
        RESUME_TIMEOUT_MS,
      );
    });
    try {
      await Promise.race([this.context.resume(), timeout]);
    } finally {
      clearTimeout(timer);
    }
  }

  private startAll(from: number): void {
    const offset = this.playable(from >= this.duration ? 0 : from);
    const when = this.context.currentTime + START_DELAY_SEC;
    for (const lane of this.lanes) lane.start(when, offset, this.repeat);
    this.seam.start(when, offset, this.repeat);
    this.watchEnd(when, offset);
    this.clock.start(when, offset, this.repeat);
  }

  /** 소리를 바꿔 끼워도 곡의 끝을 놓치지 않게, 끝나는 때는 따로 잽니다. */
  private watchEnd(when: number, offset: number): void {
    this.dropTimer();
    if (this.repeat) return;
    this.timer = new ConstantSourceNode(this.context, { offset: 0 });
    this.timer.connect(this.context.destination);
    this.timer.start(when);
    this.timer.stop(when + this.duration - offset);
    this.timer.onended = () => {
      this.halt(0);
      this.notify();
    };
  }

  private dropTimer(): void {
    if (!this.timer) return;
    this.timer.onended = null;
    this.timer.stop();
    this.timer.disconnect();
    this.timer = null;
  }

  private halt(position: number): void {
    for (const lane of this.lanes) lane.stop();
    this.seam.stop();
    this.dropTimer();
    this.clock.stop(position);
  }

  private swap(swaps: readonly [Lane, AudioBuffer | null][]): void {
    const when = this.context.currentTime + START_DELAY_SEC;
    for (const [lane, buffer] of swaps) {
      lane.buffer = buffer;
      if (!this.clock.running) continue;
      lane.stop(when);
      lane.start(when, this.clock.songAt(when), this.repeat, FADE_SEC);
    }
  }

  private notify(): void {
    for (const listener of this.listeners) listener();
  }
}

/** 소리 데이터 하나가 흐르는 길 */
class Lane {
  buffer: AudioBuffer | null = null;
  readonly output: GainNode;
  private readonly context: AudioContext;
  private playing: { source: AudioBufferSourceNode; envelope: GainNode } | null = null;

  constructor(context: AudioContext, destination: AudioNode, gain: number) {
    this.context = context;
    this.output = new GainNode(context, { gain });
    this.output.connect(destination);
  }

  start(when: number, offset: number, loop: Loop | null, fade = 0): void {
    if (!this.buffer) return;
    const source = new AudioBufferSourceNode(this.context, {
      buffer: this.buffer,
      ...(loop && { loop: true, loopStart: loop.from, loopEnd: loop.to }),
    });
    const envelope = new GainNode(this.context, { gain: fade > 0 ? 0 : 1 });
    if (fade > 0) {
      envelope.gain.setValueAtTime(0, when);
      envelope.gain.linearRampToValueAtTime(1, when + fade);
    }
    source.connect(envelope).connect(this.output);
    source.onended = () => envelope.disconnect();
    source.start(when, offset);
    this.playing = { source, envelope };
  }

  stop(when = this.context.currentTime): void {
    if (!this.playing) return;
    const { source, envelope } = this.playing;
    envelope.gain.cancelScheduledValues(when);
    envelope.gain.setValueAtTime(1, when);
    envelope.gain.linearRampToValueAtTime(0, when + FADE_SEC);
    source.stop(when + FADE_SEC);
    this.playing = null;
  }
}

/** 되풀이하는 구간의 이음새에서만 반주를 아주 짧게 줄였다 키웁니다. */
class Seam {
  readonly input: GainNode;
  private readonly context: AudioContext;
  private shape: AudioBufferSourceNode | null = null;

  constructor(context: AudioContext, destination: AudioNode) {
    this.context = context;
    this.input = new GainNode(context);
    this.input.connect(destination);
  }

  /** 소리와 똑같이 되도는 크기 곡선을 만들어 음량 대신 씁니다. */
  start(when: number, offset: number, loop: Loop | null): void {
    if (!loop) return;
    const length = Math.round((loop.to - loop.from) * SAMPLE_RATE);
    const curve = new Float32Array(length).fill(1);
    const [rise, fall] = [SEAM_IN_SEC, SEAM_OUT_SEC].map((sec) => Math.round(sec * SAMPLE_RATE));
    for (let index = 0; index < rise; index++) curve[index] = index / rise;
    for (let index = 0; index < fall; index++) curve[length - 1 - index] *= index / fall;
    const buffer = new AudioBuffer({ length, sampleRate: SAMPLE_RATE });
    buffer.copyToChannel(curve, 0);
    this.shape = new AudioBufferSourceNode(this.context, { buffer, loop: true });
    this.shape.connect(this.input.gain);
    this.shape.start(when, offset - loop.from);
    this.input.gain.setValueAtTime(0, when);
  }

  stop(when = this.context.currentTime): void {
    if (!this.shape) return;
    this.shape.stop(when);
    this.shape = null;
    this.input.gain.cancelScheduledValues(when);
    this.input.gain.setValueAtTime(1, when);
  }
}

/** 일반 스테레오와 공연용 좌우 분리 출력. 두 길을 모두 이어 두고 들리는 쪽만 바꿉니다. */
class Output {
  readonly music: GainNode;
  readonly cue: GainNode;
  private readonly stereo: GainNode;
  private readonly splitMusic: GainNode;
  private readonly splitCue: GainNode;

  constructor(context: AudioContext) {
    this.music = new GainNode(context);
    this.cue = new GainNode(context);
    this.stereo = new GainNode(context);
    const mono = { gain: 0, channelCount: 1, channelCountMode: "explicit" } as const;
    this.splitMusic = new GainNode(context, mono);
    this.splitCue = new GainNode(context, mono);
    const sides = new ChannelMergerNode(context, { numberOfInputs: 2 });
    const ceiling = softCeiling(context);
    this.music.connect(this.stereo);
    this.cue.connect(this.stereo);
    this.stereo.connect(ceiling);
    this.cue.connect(this.splitCue).connect(sides, 0, 0);
    this.music.connect(this.splitMusic).connect(sides, 0, 1);
    sides.connect(ceiling);
  }

  select(mode: OutputMode, ramp: (node: GainNode, value: number) => void): void {
    ramp(this.stereo, mode === "stereo" ? 1 : 0);
    ramp(this.splitMusic, mode === "split" ? 1 : 0);
    ramp(this.splitCue, mode === "split" ? 1 : 0);
  }
}

/**
 * 여러 소리가 겹쳐 최대 크기를 넘을 때만 부드럽게 눌러 찢어지는 소리를 막습니다.
 * 그보다 작은 소리는 그대로 지나가고, 시간이 밀리지 않으며, 좌우를 따로 다룹니다.
 */
function softCeiling(context: AudioContext): AudioNode {
  const half = CEILING_POINTS >> 1;
  const curve = Float32Array.from({ length: CEILING_POINTS }, (_, index) => {
    const level = ((index - half) / half) * CEILING_RANGE;
    const over = Math.max(0, Math.abs(level) - KNEE) / (1 - KNEE);
    return Math.sign(level) * (Math.min(Math.abs(level), KNEE) + (1 - KNEE) * Math.tanh(over));
  });
  // 곡선은 -1~1만 받으므로 넣기 전에 그만큼 줄입니다.
  const input = new GainNode(context, { gain: 1 / CEILING_RANGE });
  input.connect(new WaveShaperNode(context, { curve })).connect(context.destination);
  return input;
}

class Meters {
  private readonly sides: AnalyserNode[];
  private readonly samples = new Float32Array(2048);

  constructor(context: AudioContext, source: AudioNode) {
    // 한 채널 소리도 좌우 미터에 똑같이 보이게 스테레오로 넓힙니다.
    const wide = new GainNode(context, { channelCount: 2, channelCountMode: "explicit" });
    const splitter = new ChannelSplitterNode(context, { numberOfOutputs: 2 });
    source.connect(wide).connect(splitter);
    this.sides = [0, 1].map((channel) => {
      const meter = new AnalyserNode(context, { fftSize: 2048 });
      splitter.connect(meter, channel);
      return meter;
    });
  }

  read(): Levels {
    const [left, right] = this.sides.map((meter) => {
      meter.getFloatTimeDomainData(this.samples);
      let peak = 0;
      for (const sample of this.samples) peak = Math.max(peak, Math.abs(sample));
      return Math.max(METER_FLOOR_DB, gainToDb(peak));
    });
    return [left, right];
  }
}

function measurePeaks(buffer: AudioBuffer): Float32Array {
  const peaks = new Float32Array(WAVEFORM_BINS);
  const samplesPerBin = buffer.length / WAVEFORM_BINS;
  for (let channel = 0; channel < buffer.numberOfChannels; channel++) {
    const samples = buffer.getChannelData(channel);
    for (let bin = 0; bin < WAVEFORM_BINS; bin++) {
      const end = Math.min(buffer.length, Math.floor((bin + 1) * samplesPerBin));
      let peak = peaks[bin];
      for (let index = Math.floor(bin * samplesPerBin); index < end; index++) {
        const level = Math.abs(samples[index]);
        if (level > peak) peak = level;
      }
      peaks[bin] = peak;
    }
  }
  return peaks;
}
