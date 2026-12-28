// Copyright (c) 2026 anyplan75. All rights reserved.
import type * as AlphaTab from "@coderline/alphatab";
import type { ScoreNote, ScorePart, ScoreStaff, ScoreSymbol, ScoreView } from "@/서버연결/types";
import type { AlphaTabModule } from "./alphatab";

// alphaTab의 벤딩 값 1은 4분의 1음이고, 음의 길이는 60으로 나누어 셉니다.
const BEND_PER_SEMITONE = 2;
const BEND_END = 60;

/** 서버가 보낸 악보 데이터를 alphaTab의 악보로 바꿉니다. */
export function buildScore(
  at: AlphaTabModule,
  view: ScoreView,
  settings: AlphaTab.Settings,
  /** 타브 숫자를 음표와 다른 색으로 적을 때의 색 */
  fretColor: string | null,
): AlphaTab.model.Score {
  const { model } = at;
  const score = new model.Score();
  for (const bar of view.bars) {
    const master = new model.MasterBar();
    master.timeSignatureNumerator = bar.numerator;
    master.timeSignatureDenominator = bar.denominator;
    score.addMasterBar(master);
  }
  for (const part of view.parts) {
    const track = new model.Track();
    track.name = part.name;
    score.addTrack(track);
    // 기타와 베이스는 보표 하나에 오선과 타브를 함께 그립니다.
    const staves = part.strings.length > 0 ? part.staves.slice(0, 1) : part.staves;
    for (const staff of staves) track.addStaff(buildStaff(at, view, part, staff, fretColor));
  }
  score.finish(settings);
  return score;
}

function buildStaff(
  { model }: AlphaTabModule,
  view: ScoreView,
  part: ScorePart,
  source: ScoreStaff,
  fretColor: string | null,
): AlphaTab.model.Staff {
  const fretStyle = fretColor && model.Color.fromJson(fretColor);
  const staff = new model.Staff();
  const fretted = part.strings.length > 0;
  staff.isPercussion = source.kind === "drums";
  staff.showStandardNotation = true;
  staff.showTablature = fretted;
  // 카포를 끼운 자리를 0프렛으로 적으므로, 카포까지 더한 음을 개방현으로 넘깁니다.
  if (fretted) staff.stringTuning = new model.Tuning("", part.strings, false);
  if (source.clef.endsWith("8vb")) staff.displayTranspositionPitch = -12;
  const latest = new Map<number, AlphaTab.model.Note>();

  source.bars.forEach((symbols, index) => {
    const info = view.bars[index];
    const bar = new model.Bar();
    bar.clef = clefOf(source.clef);
    if (!staff.isPercussion) {
      bar.keySignature = info.fifths as AlphaTab.model.KeySignature;
      bar.keySignatureType = info.minor ? model.KeySignatureType.Minor : model.KeySignatureType.Major;
    }
    staff.addBar(bar);
    const voice = new model.Voice();
    bar.addVoice(voice);
    for (const symbol of writtenSymbols(symbols)) voice.addBeat(buildBeat(symbol));
  });
  return staff;

  function clefOf(clef: ScoreStaff["clef"]): AlphaTab.model.Clef {
    if (clef === "percussion") return model.Clef.Neutral;
    return clef.startsWith("bass") ? model.Clef.F4 : model.Clef.G2;
  }

  function buildBeat(symbol: ScoreSymbol): AlphaTab.model.Beat {
    const beat = new model.Beat();
    beat.duration = symbol.base as AlphaTab.model.Duration;
    beat.dots = symbol.dotted ? 1 : 0;
    if (symbol.triplet) {
      beat.tupletNumerator = 3;
      beat.tupletDenominator = 2;
    }
    beat.text = symbol.text;
    for (const note of symbol.notes) beat.addNote(buildNote(note, symbol));
    return beat;
  }

  function buildNote(source: ScoreNote, symbol: ScoreSymbol): AlphaTab.model.Note {
    const note = new model.Note();
    if (staff.isPercussion) {
      note.percussionArticulation = source.pitch;
    } else if (source.string !== null && source.fret !== null) {
      // alphaTab은 가장 낮은 줄을 1번으로 셉니다.
      note.string = part.strings.length - source.string;
      note.fret = source.fret;
      if (fretStyle) {
        note.style = new model.NoteStyle();
        note.style.colors.set(model.NoteSubElement.GuitarTabFretNumber, fretStyle);
      }
    } else {
      note.octave = Math.floor(source.pitch / 12);
      note.tone = source.pitch % 12;
    }
    note.isTieDestination = symbol.from_previous;
    note.isGhost = source.ghost;
    note.isPalmMute = source.palm_mute;
    if (source.vibrato) note.vibrato = model.VibratoType.Slight;
    if (source.bend > 0 && !symbol.from_previous) addBend(note, source);
    if (source.string !== null) {
      const origin = latest.get(source.string);
      if (origin && source.link && !symbol.from_previous) {
        if (source.link === "slide") origin.slideOutType = model.SlideOutType.Legato;
        else origin.isHammerPullOrigin = true;
      }
      latest.set(source.string, note);
    }
    return note;
  }

  function addBend(note: AlphaTab.model.Note, source: ScoreNote): void {
    const height = Math.max(1, Math.round(source.bend * BEND_PER_SEMITONE));
    note.bendType = source.release ? model.BendType.BendRelease : model.BendType.Bend;
    note.addBendPoint(new model.BendPoint(0, 0));
    if (source.release) {
      note.addBendPoint(new model.BendPoint(BEND_END / 2, height));
      note.addBendPoint(new model.BendPoint(BEND_END, 0));
    } else {
      note.addBendPoint(new model.BendPoint(BEND_END, height));
    }
  }
}

const FULL_REST: ScoreSymbol = {
  time_sec: 0,
  base: 1,
  dotted: false,
  triplet: false,
  notes: [],
  from_previous: false,
  into_next: false,
  text: null,
};

/** 음이 없는 마디는 온쉼표 하나로 적습니다. */
export function writtenSymbols(symbols: ScoreSymbol[]): ScoreSymbol[] {
  return symbols.some((symbol) => symbol.notes.length > 0) ? symbols : [FULL_REST];
}
