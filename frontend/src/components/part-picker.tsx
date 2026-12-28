// Copyright (c) 2026 anyplan75. All rights reserved.
import type { Project, StemId } from "@/서버연결/types";
import { Button } from "./controls";
import { TRACK_COLORS } from "./tracks";

interface Props {
  project: Project;
  selected: StemId | null;
  onSelect: (id: StemId) => void;
  /** 악기 이름 대신 적을 이름 */
  names?: Partial<Record<StemId, string>>;
  /** 모든 악기를 함께 보는 총보. 악보 화면에만 있습니다. */
  all?: { on: boolean; onSelect: () => void };
}

/** 음표가 있는 악기를 고릅니다. 음표가 없는 악기는 이유를 보여 줍니다. */
export function PartPicker({ project, selected, onSelect, names, all }: Props) {
  return (
    <div role="group" aria-label="악기" className="flex shrink-0 gap-2">
      {project.performances.map((part) => {
        const name = names?.[part.stem_id] ?? project.stems.find((stem) => stem.id === part.stem_id)?.name ?? part.stem_id;
        const empty = part.notes.length === 0;
        return (
          <Button
            key={part.stem_id}
            on={part.stem_id === selected}
            disabled={empty}
            onClick={() => onSelect(part.stem_id)}
            className={empty ? "w-24 px-1! whitespace-normal!" : ""}
            style={{ borderBottom: `4px solid ${TRACK_COLORS[part.stem_id]}` }}
          >
            {name}
            {empty && (
              <span className="block text-xs leading-tight font-normal">{part.empty_reason}</span>
            )}
          </Button>
        );
      })}
      {all && (
        <Button on={all.on} onClick={all.onSelect} style={{ borderBottom: "4px solid var(--color-ink)" }}>
          통합 총보
        </Button>
      )}
    </div>
  );
}

/** 고른 악기에 음표가 없으면 음표가 있는 첫 악기를 씁니다. */
export function usablePart(project: Project, wanted: StemId): StemId | null {
  const usable = project.performances.filter((part) => part.notes.length > 0);
  const found = usable.find((part) => part.stem_id === wanted) ?? usable[0];
  return found?.stem_id ?? null;
}
