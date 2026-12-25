"use client";

import { useSyncExternalStore } from "react";
import { Moon, Sun } from "lucide-react";
import { useTheme } from "next-themes";
import s from "./tvc-thread.module.css";

const subscribe = () => () => {};

export function ThemeSwitch() {
  const { theme, setTheme } = useTheme();
  // CSS paints the saved selection before hydration. Only expose pressed
  // states once the local preference is available to the client as well.
  const mounted = useSyncExternalStore(
    subscribe,
    () => true,
    () => false,
  );
  return (
    <div
      className={s.themes}
      role="group"
      aria-label="界面主题"
    >
      <button
        type="button"
        aria-label="日间模式"
        title="日间模式"
        aria-pressed={mounted ? theme !== "dark" : undefined}
        onClick={() => setTheme("light")}
      >
        <Sun size={16} />
      </button>
      <button
        type="button"
        aria-label="夜间模式"
        title="夜间模式"
        aria-pressed={mounted ? theme === "dark" : undefined}
        onClick={() => setTheme("dark")}
      >
        <Moon size={15} />
      </button>
    </div>
  );
}

export function StudioMark({ size = 20 }: { size?: number }) {
  return (
    <svg
      aria-hidden="true"
      width={size}
      height={size}
      viewBox="0 0 32 32"
      fill="var(--signal)"
    >
      <path d="M3 5.3C3 2.5 5.98.75 8.4 2.15L27 12.9c2.4 1.4 2.4 4.85 0 6.25L8.4 29.9C5.98 31.3 3 29.55 3 26.75V22l10.4-6L3 10Z" />
      <path
        d="M3 5.3C3 2.5 5.98.75 8.4 2.15L27 12.9c2.4 1.4 2.4 4.85 0 6.25L23.8 21 3 9Z"
        fill="var(--brand-light)"
      />
      <path
        d="M13.4 16 3 22v-12Z"
        fill="var(--canvas)"
      />
      <path d="M3 12.6 8.9 16 3 19.4Z" />
    </svg>
  );
}
