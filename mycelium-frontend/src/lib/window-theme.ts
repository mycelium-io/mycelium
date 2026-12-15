// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The window's title bar and background in the desktop app follow the theme
 * the page resolves to: light or dark, and its page color. Read from the page
 * itself (the theme's class on <html>, and the body's background), so a
 * built-in theme, "system" and a custom theme are all the same here. Not from
 * `color-scheme`: next-themes writes `dark` there for any theme it doesn't know
 * is light, Solarized light among them.
 */

import { CUSTOM_DARK_CLASS } from "@/lib/custom-themes";
import { THEMES } from "@/lib/themes";

/** The classes on <html> that mean a dark theme: the built-in dark ones, and a dark custom theme. */
const DARK_CLASSES = [...THEMES.filter((t) => t.mode === "dark").map((t) => t.className), CUSTOM_DARK_CLASS];

export interface WindowLook {
  appearance: "light" | "dark";
  /** `#rrggbb`. */
  background: string;
}

/** `rgb(…)` or `rgba(…)` as `#rrggbb`; null for anything else, or a see-through color. */
export function hexColor(css: string): string | null {
  const m = /^rgba?\(\s*(\d+)[,\s]+(\d+)[,\s]+(\d+)(?:[,\s/]+([\d.]+))?\s*\)$/.exec(css.trim());
  if (!m) return null;
  if (m[4] !== undefined && Number(m[4]) === 0) return null;
  return `#${[m[1], m[2], m[3]].map((n) => Math.min(255, Number(n)).toString(16).padStart(2, "0")).join("")}`;
}

/** What the page draws now; null while its background isn't a color yet. */
export function readWindowLook(doc: Document = document): WindowLook | null {
  const background = hexColor(getComputedStyle(doc.body).backgroundColor);
  if (!background) return null;
  const dark = DARK_CLASSES.some((c) => doc.documentElement.classList.contains(c));
  return { appearance: dark ? "dark" : "light", background };
}
