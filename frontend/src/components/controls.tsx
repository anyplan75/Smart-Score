// Copyright (c) 2026 anyplan75. All rights reserved.
import type { ButtonHTMLAttributes, ReactNode } from "react";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** 켜고 끄는 버튼이면 지금 상태 */
  on?: boolean;
  /** 켰을 때의 바탕색 */
  color?: string;
}

export function Button({ on, color = "bg-ink", className = "", ...rest }: ButtonProps) {
  return (
    <button
      type="button"
      aria-pressed={on}
      className={`h-14 shrink-0 rounded-xl px-4 text-lg font-bold whitespace-nowrap disabled:opacity-35 ${on ? `${color} text-stage` : "bg-raised"} ${className}`}
      {...rest}
    />
  );
}

interface GroupProps {
  label: string;
  children: ReactNode;
}

/** 이름표와 버튼 묶음 */
export function Group({ label, children }: GroupProps) {
  return (
    <div role="group" aria-label={label} className="flex shrink-0 items-center gap-2">
      <span className="text-base font-bold text-dim">{label}</span>
      {children}
    </div>
  );
}

interface StepperProps {
  label: string;
  value: ReactNode;
  width?: string;
  down: { label: string; disabled?: boolean; onClick: () => void };
  up: { label: string; disabled?: boolean; onClick: () => void };
}

export function Stepper({ label, value, width = "w-14", down, up }: StepperProps) {
  return (
    <Group label={label}>
      <Button
        aria-label={down.label}
        disabled={down.disabled}
        onClick={down.onClick}
        className="w-14 text-2xl"
      >
        −
      </Button>
      <output aria-label={`${label} 값`} className={`${width} text-center text-xl font-bold tabular-nums`}>
        {value}
      </output>
      <Button aria-label={up.label} disabled={up.disabled} onClick={up.onClick} className="w-14 text-2xl">
        +
      </Button>
    </Group>
  );
}

interface SelectProps<T extends string> {
  label: string;
  value: T;
  options: readonly (readonly [value: T, name: string])[];
  onChange: (value: T) => void;
}

export function Select<T extends string>({ label, value, options, onChange }: SelectProps<T>) {
  return (
    <select
      aria-label={label}
      value={value}
      onChange={(event) => onChange(event.target.value as T)}
      className="h-14 shrink-0 rounded-xl bg-raised px-3 text-lg font-bold"
    >
      {options.map(([key, name]) => (
        <option key={key} value={key}>
          {name}
        </option>
      ))}
    </select>
  );
}

/** 글자를 적는 칸이면 단축키를 쓰지 않습니다. */
export function isTyping(target: EventTarget | null): boolean {
  if (target instanceof HTMLTextAreaElement) return true;
  return target instanceof HTMLInputElement && target.type !== "range";
}
