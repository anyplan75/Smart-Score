// Copyright (c) 2026 anyplan75. All rights reserved.
import { type ReactNode, useEffect, useRef, useState } from "react";
import type { Player } from "@/timing/player";
import { type Section, sectionAt } from "@/timing/sections";
import { useFrame } from "./use-frame";

interface Props {
  sections: readonly Section[];
  player: Player;
  disabled?: boolean;
  /** 고치려고 고른 구간 */
  selected?: string | null;
  onPick: (section: Section) => void;
  children?: ReactNode;
}

/** 곡의 구간을 큰 버튼으로 늘어놓습니다. 누르면 그 구간으로 바로 갑니다. */
export function QuickBar({ sections, player, disabled, selected, onPick, children }: Props) {
  const list = useRef<HTMLDivElement>(null);
  const pressed = useRef(false);
  const [now, setNow] = useState(-1);

  useFrame(() => {
    const index = sectionAt(sections, player.position());
    if (index !== now) setNow(index);
  });
  useEffect(() => {
    const button = list.current?.children[now] as HTMLElement | undefined;
    // 화면 전체가 함께 움직이지 않게 이 줄만 옮깁니다.
    if (button) list.current?.scrollTo({ left: button.offsetLeft - 80, behavior: "smooth" });
  }, [now]);

  return (
    <nav
      aria-label="구간"
      className="flex shrink-0 items-center gap-2 border-b border-line bg-panel px-2 py-2"
    >
      <div ref={list} className="relative flex min-w-0 flex-1 gap-2 overflow-x-auto [scrollbar-width:none]">
        {sections.map((section, index) => (
          <button
            key={section.id}
            type="button"
            disabled={disabled}
            aria-current={index === now}
            // 버튼을 놓는 때가 아니라 누르는 때에 옮겨야 박에 맞춰 누를 수 있습니다.
            onPointerDown={(event) => {
              // 손가락은 줄을 밀어 넘기려는 것일 수 있어 뗄 때까지 기다립니다.
              pressed.current = event.button === 0 && event.pointerType === "mouse";
              if (pressed.current) onPick(section);
            }}
            onClick={(event) => {
              if (event.detail === 0 || !pressed.current) onPick(section);
            }}
            className={`h-16 min-w-24 shrink-0 rounded-xl px-5 text-xl font-extrabold whitespace-nowrap disabled:opacity-50 aria-[current=true]:bg-solo aria-[current=true]:text-stage ${selected === section.id ? "bg-ink text-stage" : "bg-raised"}`}
          >
            {section.name}
          </button>
        ))}
      </div>
      {children}
    </nav>
  );
}
