// Copyright (c) 2026 anyplan75. All rights reserved.
import { useCallback, useEffect, useRef, useState } from "react";
import { canStore } from "@/team/database";
import { loadMarks, type Mark, saveMarks } from "@/team/marks";

interface Notes {
  key: string;
  marks: readonly Mark[];
}

const NOTHING: readonly Mark[] = [];
const HISTORY = 50;

/** 곡과 파트마다의 개인 필기. 이 기기에만 저장하고 다른 기기로 보내지 않습니다. */
export function useMarks(key: string | null) {
  const [notes, setNotes] = useState<Notes | null>(null);
  const [kept, setKept] = useState(true);
  const [depth, setDepth] = useState(0);
  const latest = useRef<Notes | null>(null);
  const history = useRef<(readonly Mark[])[]>([]);

  useEffect(() => {
    void canStore().then(setKept);
  }, []);
  useEffect(() => {
    if (!key) return;
    let closed = false;
    loadMarks(key)
      .catch(() => [])
      .then((marks) => {
        if (closed) return;
        history.current = [];
        setDepth(0);
        latest.current = { key, marks };
        setNotes(latest.current);
      });
    return () => {
      closed = true;
    };
  }, [key]);

  const show = useCallback((marks: readonly Mark[]) => {
    if (!latest.current) return;
    latest.current = { ...latest.current, marks };
    setNotes(latest.current);
    setDepth(history.current.length);
    saveMarks(latest.current.key, marks).catch(() => setKept(false));
  }, []);
  const change = useCallback(
    (edit: (marks: readonly Mark[]) => Mark[]) => {
      if (!latest.current) return;
      history.current = [...history.current.slice(1 - HISTORY), latest.current.marks];
      show(edit(latest.current.marks));
    },
    [show],
  );
  const undo = useCallback(() => {
    const before = history.current.pop();
    if (before) show(before);
  }, [show]);

  const current = notes?.key === key;
  return {
    marks: current ? notes.marks : NOTHING,
    change,
    undo,
    canUndo: current && depth > 0,
    /** 이 기기에 저장되고 있는지 */
    kept,
  };
}
