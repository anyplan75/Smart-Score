// Copyright (c) 2026 anyplan75. All rights reserved.
import { PlaybackClock } from "@/timing/clock";
import { gainToDb, METER_FLOOR_DB, type Source } from "./mix";
import type { StemId } from "@/서버연결/types";

// 스템과 같은 샘플레이트를 써서 재생할 때 다시 변환하지 않게 합니다.
export const SAMPLE_RATE = 44_100;
const START_DELAY_SEC = 0.06;
const RAMP_SEC = 0.012;
const FADE_SEC = 0.015;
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

/**
 * 원곡 6트랙, 미디 연주, 클릭, 음성 안내를 하나의 시계로 재생합니다.
 *
 * 모든 소리는 곡과 길이가 같은 데이터이고 똑같은 시각과 위치에서 시작하므로 표본 단위로 맞습니다.
 * 원곡과 미디는 늘 함께 흐르고 들리는 쪽만 바꾸기 때문에, 재생 중에 바꿔도 위치가 밀리지 않습니다.
 */
export class BandEngine {
  readonly duration: number;
  readonly clock = new PlaybackClock();
  private readonly context: AudioContext;
  private readonly output: Output;
  private readonly tracks = new Map<StemId, Track>();
  private readonly cues: Record<CueId, Lane>;
  private readonly cueGain: GainNode;
  private readonly cueMeters: Meters;
  private readonly listeners = new Set<() => void>();
  private timer: ConstantSourceNode | null = null;
  private starting = false;

  private constructor(context: AudioContext, originals: Map<StemId, AudioBuffer>) {
    this.context = context;
    this.output = new Output(context);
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
      gain.connect(this.output.music);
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
      if (this.clock.running && context.state !== "running") this.pause();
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

  /** 지금 스피커에서 들리는 위치(초) */
  position(): number {
    const heard = this.context.currentTime - (this.context.outputLatency || 0);
    return Math.min(this.duration, this.clock.songAt(heard));
  }

  async play(): Promise<void> {
    if (this.clock.running || this.starting) return;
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
    if (!this.clock.running) return;
    this.halt(this.position());
    this.notify();
  }

  seek(seconds: number): void {
    const target = Math.min(this.duration, Math.max(0, seconds));
    if (this.clock.running) {
      this.halt(target);
      this.startAll(target);
    } else {
      this.clock.stop(target);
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
    const offset = from >= this.duration ? 0 : from;
    const when = this.context.currentTime + START_DELAY_SEC;
    for (const lane of this.lanes) lane.start(when, offset);
    // 소리를 바꿔 끼워도 곡의 끝을 놓치지 않게, 끝나는 때는 따로 잽니다.
    this.timer = new ConstantSourceNode(this.context, { offset: 0 });
    this.timer.connect(this.context.destination);
    this.timer.start(when);
    this.timer.stop(when + this.duration - offset);
    this.timer.onended = () => {
      this.halt(0);
      this.notify();
    };
    this.clock.start(when, offset);
  }

  private halt(position: number): void {
    for (const lane of this.lanes) lane.stop();
    if (this.timer) {
      this.timer.onended = null;
      this.timer.stop();
      this.timer.disconnect();
      this.timer = null;
    }
    this.clock.stop(position);
  }

  private swap(swaps: readonly [Lane, AudioBuffer | null][]): void {
    const when = this.context.currentTime + START_DELAY_SEC;
    for (const [lane, buffer] of swaps) {
      lane.buffer = buffer;
      if (!this.clock.running) continue;
      lane.stop(when);
      lane.start(when, this.clock.songAt(when), FADE_SEC);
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

  start(when: number, offset: number, fade = 0): void {
    if (!this.buffer) return;
    const source = new AudioBufferSourceNode(this.context, { buffer: this.buffer });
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
