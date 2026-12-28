// Copyright (c) 2026 anyplan75. All rights reserved.
import { gainToDb, METER_FLOOR_DB } from "./mix";
import type { StemId } from "@/서버연결/types";

// 스템과 같은 샘플레이트를 써서 재생할 때 다시 변환하지 않게 합니다.
const SAMPLE_RATE = 44_100;
const START_DELAY_SEC = 0.06;
const RAMP_SEC = 0.012;
const RESUME_TIMEOUT_MS = 3000;
const WAVEFORM_BINS = 2400;

interface Track {
  buffer: AudioBuffer;
  gain: GainNode;
  meters: [AnalyserNode, AnalyserNode];
  peaks: Float32Array;
}

export class PlaybackError extends Error {}

/**
 * 6개 트랙을 하나의 AudioContext 시계로 재생합니다.
 * 모든 트랙에 똑같은 시작 시각과 위치를 예약하므로 샘플 단위로 맞습니다.
 */
export class MixerEngine {
  readonly duration: number;
  private readonly context: AudioContext;
  private readonly tracks: Map<StemId, Track>;
  private readonly listeners = new Set<() => void>();
  private readonly meterSamples = new Float32Array(2048);
  private sources: AudioBufferSourceNode[] = [];
  private playing = false;
  private starting = false;
  private startedAt = 0;
  private offset = 0;

  private constructor(context: AudioContext, tracks: Map<StemId, Track>) {
    this.context = context;
    this.tracks = tracks;
    this.duration = Math.max(...[...tracks.values()].map((track) => track.buffer.duration));
    // 이어폰이 빠지거나 전화가 와서 시스템이 소리를 멈추면 화면도 멈춤으로 맞춥니다.
    context.onstatechange = () => {
      if (this.playing && context.state !== "running") this.pause();
    };
  }

  static async load(
    stemIds: readonly StemId[],
    fetchStem: (id: StemId) => Promise<ArrayBuffer>,
    onLoaded: (count: number) => void,
    signal: AbortSignal,
  ): Promise<MixerEngine> {
    const context = new AudioContext({ sampleRate: SAMPLE_RATE, latencyHint: "interactive" });
    let count = 0;
    try {
      const loaded = await Promise.all(
        stemIds.map(async (id) => {
          const buffer = await context.decodeAudioData(await fetchStem(id));
          signal.throwIfAborted();
          const track = createTrack(context, buffer);
          onLoaded(++count);
          return [id, track] as const;
        }),
      );
      return new MixerEngine(context, new Map(loaded));
    } catch (error) {
      void context.close();
      throw error;
    }
  }

  readonly subscribe = (listener: () => void): (() => void) => {
    this.listeners.add(listener);
    return () => this.listeners.delete(listener);
  };

  readonly isPlaying = (): boolean => this.playing;

  /** 지금 스피커에서 들리는 위치(초) */
  position(): number {
    if (!this.playing) return this.offset;
    const heard = this.context.currentTime - (this.context.outputLatency || 0) - this.startedAt;
    return Math.min(this.duration, this.offset + Math.max(0, heard));
  }

  async play(): Promise<void> {
    if (this.playing || this.starting) return;
    this.starting = true;
    try {
      await this.resumeContext();
      this.startSources();
      this.setPlaying(true);
    } finally {
      this.starting = false;
    }
  }

  pause(): void {
    if (!this.playing) return;
    this.offset = this.position();
    this.stopSources();
    this.setPlaying(false);
  }

  seek(seconds: number): void {
    this.offset = Math.min(this.duration, Math.max(0, seconds));
    if (this.playing) {
      this.stopSources();
      this.startSources();
    }
    this.notify();
  }

  setGains(gains: Record<StemId, number>): void {
    for (const [id, track] of this.tracks) {
      // 값을 순간적으로 바꾸면 '틱' 소리가 나므로 아주 짧게 이어 줍니다.
      track.gain.gain.setTargetAtTime(gains[id], this.context.currentTime, RAMP_SEC);
    }
  }

  /** 페이더와 음소거를 거친 좌우 최고 레벨(dBFS) */
  levels(id: StemId): [number, number] {
    const track = this.tracks.get(id);
    if (!track || !this.playing) return [METER_FLOOR_DB, METER_FLOOR_DB];
    return [this.peakDb(track.meters[0]), this.peakDb(track.meters[1])];
  }

  /** 파형 그림용 최고값(0~1) 목록 */
  peaks(id: StemId): Float32Array {
    return this.tracks.get(id)?.peaks ?? new Float32Array();
  }

  dispose(): void {
    this.context.onstatechange = null;
    this.stopSources();
    this.playing = false;
    this.listeners.clear();
    void this.context.close();
  }

  private peakDb(meter: AnalyserNode): number {
    meter.getFloatTimeDomainData(this.meterSamples);
    let peak = 0;
    for (const sample of this.meterSamples) peak = Math.max(peak, Math.abs(sample));
    return Math.max(METER_FLOOR_DB, gainToDb(peak));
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

  private startSources(): void {
    if (this.offset >= this.duration) this.offset = 0;
    const when = this.context.currentTime + START_DELAY_SEC;
    this.sources = [...this.tracks.values()].map((track) => {
      const source = this.context.createBufferSource();
      source.buffer = track.buffer;
      source.connect(track.gain);
      return source;
    });
    for (const source of this.sources) source.start(when, this.offset);
    this.sources[0].onended = () => {
      this.stopSources();
      this.offset = 0;
      this.setPlaying(false);
    };
    this.startedAt = when;
  }

  private stopSources(): void {
    for (const source of this.sources) {
      source.onended = null;
      source.stop();
      source.disconnect();
    }
    this.sources = [];
  }

  private setPlaying(playing: boolean): void {
    this.playing = playing;
    this.notify();
  }

  private notify(): void {
    for (const listener of this.listeners) listener();
  }
}

function createTrack(context: AudioContext, buffer: AudioBuffer): Track {
  const gain = context.createGain();
  const splitter = context.createChannelSplitter(2);
  const meters: [AnalyserNode, AnalyserNode] = [context.createAnalyser(), context.createAnalyser()];
  gain.connect(context.destination);
  gain.connect(splitter);
  meters.forEach((meter, channel) => {
    meter.fftSize = 2048;
    splitter.connect(meter, channel);
  });
  return { buffer, gain, meters, peaks: measurePeaks(buffer) };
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
