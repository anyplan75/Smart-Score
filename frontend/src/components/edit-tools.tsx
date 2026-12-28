// Copyright (c) 2026 anyplan75. All rights reserved.
import { type FormEvent, useState } from "react";
import * as changes from "@/session/changes";
import type { SessionState, SongSession } from "@/session/song-session";
import { Button, Group, Select } from "./controls";

// 백엔드 app/song_form.py의 SECTION_NAMES와 같아야 합니다. 음성 안내가 읽을 수 있는 이름입니다.
const SECTION_NAMES = [
  "Intro",
  "Verse",
  "Pre-Chorus",
  "Chorus",
  "Post-Chorus",
  "Bridge",
  "Interlude",
  "Solo",
  "Instrumental",
  "Breakdown",
  "Hook",
  "Tag",
  "Vamp",
  "Ending",
  "Outro",
] as const;
const COUNTS = Array.from({ length: 14 }, (_, index) => String(index + 2));
const UNITS = ["2", "4", "8", "16"];
const NUDGE_SEC = 0.01;
const INPUT = "h-14 rounded-xl bg-raised px-3 text-center text-xl font-bold tabular-nums";

const pairs = (values: readonly string[]) => values.map((value) => [value, value] as const);

interface SongToolsProps {
  session: SongSession;
  state: SessionState;
  onAddSection: () => void;
}

/** 박자, 빠르기, 첫 박, 전체 위치처럼 곡 전체에 걸친 값을 고칩니다. */
export function SongTools({ session, state, onAddSection }: SongToolsProps) {
  const { project, grid } = state;
  const { edits, analysis } = project;
  const { engine } = session;
  const meter = analysis?.time_signature ?? { numerator: 4, denominator: 4 };
  const [draft, setDraft] = useState<{ numerator: string; denominator: string } | null>(null);
  const numerator = draft?.numerator ?? String(meter.numerator);
  const denominator = draft?.denominator ?? String(meter.denominator);
  const chosen = { numerator: Number(numerator), denominator: Number(denominator) };
  const bpm = analysis?.bpm ?? 0;

  const applyMeter = (from: "all" | "here") => {
    const time = grid.times[grid.nearestBeat(engine.position())];
    setDraft(null);
    void session.edit((current) =>
      from === "all"
        ? changes.setMeter(current, chosen)
        : changes.setMeterFrom(current, time, chosen),
    );
  };
  const moveFirstBeat = (seconds: number) => {
    const first = grid.times[grid.positions.indexOf(1)] ?? 0;
    void session.edit((current) => changes.setFirstBeat(current, first + seconds));
  };

  return (
    <>
      <Group label="박자">
        <Select
          label="마디의 박 수"
          value={numerator}
          options={pairs(COUNTS)}
          onChange={(value) => setDraft({ numerator: value, denominator })}
        />
        <Select
          label="한 박의 음표"
          value={denominator}
          options={pairs(UNITS)}
          onChange={(value) => setDraft({ numerator, denominator: value })}
        />
        <Button onClick={() => applyMeter("all")}>곡 전체</Button>
        <Button onClick={() => applyMeter("here")}>여기부터</Button>
      </Group>
      <Group label="BPM">
        <NumberForm
          key={bpm}
          label="BPM"
          value={bpm.toFixed(1)}
          onSave={(value) => void session.edit((current) => changes.setBpm(current, value))}
        />
        <Button onClick={() => void session.edit((now) => changes.scaleBeats(now, 0.5))}>절반</Button>
        <Button onClick={() => void session.edit((now) => changes.scaleBeats(now, 2))}>두 배</Button>
        <Button
          disabled={edits.bpm === null && edits.beat_scale === 1}
          onClick={() => void session.edit((now) => changes.setBpm(now, null))}
        >
          찾은 빠르기
        </Button>
      </Group>
      <Group label="첫 박">
        <Button
          onClick={() => {
            const time = grid.times[grid.nearestBeat(engine.position())];
            void session.edit((current) => changes.setFirstBeat(current, time));
          }}
        >
          여기로
        </Button>
        <Button aria-label="첫 박 10ms 앞으로" onClick={() => moveFirstBeat(-NUDGE_SEC)}>
          −10ms
        </Button>
        <Button aria-label="첫 박 10ms 뒤로" onClick={() => moveFirstBeat(NUDGE_SEC)}>
          +10ms
        </Button>
      </Group>
      <Group label="전체 위치 ms">
        <Button
          aria-label="전체 10ms 앞으로"
          onClick={() => void session.edit((now) => changes.setOffset(now, now.offset_ms - 10))}
        >
          −10
        </Button>
        <NumberForm
          key={edits.offset_ms}
          label="전체 위치"
          value={String(edits.offset_ms)}
          onSave={(value) => void session.edit((now) => changes.setOffset(now, value))}
        />
        <Button
          aria-label="전체 10ms 뒤로"
          onClick={() => void session.edit((now) => changes.setOffset(now, now.offset_ms + 10))}
        >
          +10
        </Button>
      </Group>
      <Button onClick={onAddSection}>구간 추가</Button>
    </>
  );
}

interface NumberFormProps {
  label: string;
  value: string;
  onSave: (value: number) => void;
}

/** 값을 적고 엔터를 누르거나 다른 곳을 누르면 저장합니다. */
function NumberForm({ label, value, onSave }: NumberFormProps) {
  const [text, setText] = useState(value);
  const save = () => {
    const number = Number(text);
    if (text.trim() === "" || Number.isNaN(number)) setText(value);
    else if (text !== value) onSave(number);
  };
  return (
    <input
      type="text"
      inputMode="decimal"
      aria-label={label}
      value={text}
      onChange={(event) => setText(event.target.value)}
      onBlur={save}
      onKeyDown={(event) => {
        if (event.key === "Enter") event.currentTarget.blur();
      }}
      className={`${INPUT} w-24`}
    />
  );
}

interface NoteToolsProps {
  count: number;
  drums: boolean;
  onNudge: (semitones: number, seconds: number) => void;
  onDelete: () => void;
  onClose: () => void;
}

export function NoteTools({ count, drums, onNudge, onDelete, onClose }: NoteToolsProps) {
  return (
    <>
      <strong role="status" className="w-28 text-xl">
        음표 {count}개
      </strong>
      <Button onClick={() => onNudge(0, -NUDGE_SEC)}>−10ms</Button>
      <Button onClick={() => onNudge(0, NUDGE_SEC)}>+10ms</Button>
      {!drums && (
        <>
          <Button onClick={() => onNudge(-1, 0)}>반음 내림</Button>
          <Button onClick={() => onNudge(1, 0)}>반음 올림</Button>
        </>
      )}
      <Button className="bg-mute! text-stage" onClick={onDelete}>
        삭제
      </Button>
      <Button onClick={onClose}>닫기</Button>
    </>
  );
}

interface ChordToolsProps {
  symbol: string;
  onSave: (symbol: string) => void;
  onClose: () => void;
}

export function ChordTools({ symbol, onSave, onClose }: ChordToolsProps) {
  const [text, setText] = useState(symbol);
  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (text !== symbol) onSave(text);
  };
  return (
    <form onSubmit={submit} className="flex items-center gap-2">
      <Group label="코드">
        <input
          type="text"
          autoFocus
          autoCapitalize="none"
          autoComplete="off"
          spellCheck={false}
          maxLength={20}
          aria-label="코드 이름"
          value={text}
          onChange={(event) => setText(event.target.value)}
          className={`${INPUT} w-40`}
        />
      </Group>
      <Button type="submit" disabled={text === symbol}>
        저장
      </Button>
      <Button onClick={onClose}>닫기</Button>
    </form>
  );
}

interface SectionToolsProps {
  label: string;
  onRename: (label: string) => void;
  onMove: (bars: number) => void;
  onDelete: () => void;
  onClose: () => void;
}

export function SectionTools({ label, onRename, onMove, onDelete, onClose }: SectionToolsProps) {
  return (
    <>
      <Group label="구간">
        <Select label="구간 이름" value={label} options={pairs(SECTION_NAMES)} onChange={onRename} />
      </Group>
      <Button onClick={() => onMove(-1)}>한 마디 앞</Button>
      <Button onClick={() => onMove(1)}>한 마디 뒤</Button>
      <Button className="bg-mute! text-stage" onClick={onDelete}>
        삭제
      </Button>
      <Button onClick={onClose}>닫기</Button>
    </>
  );
}
