// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useSyncExternalStore } from "react";
import { THEME_TOKENS, type ViewTheme } from "@/lib/view-page";

/** Whether a color reads as dark, from its luminance. */
function isDark(color: string): boolean {
  const m = /rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/.exec(color);
  if (!m) return false;
  const [r, g, b] = m.slice(1, 4).map(Number);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b < 128;
}

/** The app's colors and fonts as it shows them now, whatever the theme. */
export function readViewTheme(): ViewTheme {
  const root = getComputedStyle(document.documentElement);
  const colors: Record<string, string> = {};
  for (const token of THEME_TOKENS) {
    const value = root.getPropertyValue(`--${token}`).trim();
    if (value) colors[token] = value;
  }
  return {
    mode: isDark(getComputedStyle(document.body).backgroundColor) ? "dark" : "light",
    colors,
    fonts: {
      sans: root.getPropertyValue("--font-sans").trim() || "system-ui, sans-serif",
      mono: root.getPropertyValue("--font-mono").trim() || "ui-monospace, monospace",
    },
  };
}

/** One watcher for every diagram and page. A frame that mounts later reads the
 *  theme the first frame already published, instead of waiting for a change. */
const themeListeners = new Set<() => void>();
let themeObserver: MutationObserver | null = null;
let themeKey = "";
let currentTheme: ViewTheme | null = null;

function readTheme(): boolean {
  const next = readViewTheme();
  const key = JSON.stringify(next);
  if (key === themeKey && currentTheme) return false;
  themeKey = key;
  currentTheme = next;
  return true;
}

function publishTheme() {
  if (readTheme()) for (const listener of themeListeners) listener();
}

function watchTheme() {
  if (themeObserver || typeof document === "undefined") return;
  themeObserver = new MutationObserver(publishTheme);
  themeObserver.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "style", "data-theme"] });
  readTheme();
}

function releaseTheme() {
  if (themeListeners.size > 0 || !themeObserver) return;
  themeObserver.disconnect();
  themeObserver = null;
  themeKey = "";
  currentTheme = null;
}

function subscribe(listener: () => void) {
  themeListeners.add(listener);
  watchTheme();
  return () => {
    themeListeners.delete(listener);
    releaseTheme();
  };
}

/** The app's theme, read again whenever it changes. `null` until the first read. */
export function useViewTheme(): ViewTheme | null {
  return useSyncExternalStore(subscribe, () => currentTheme, () => null);
}
