// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The desktop app's shell sets the mark (`src-tauri/src/motion.rs`) and the
// page reads it; both assert contracts/reduce-motion.json.

import { readFileSync } from "node:fs";
import path from "node:path";
import { afterEach, describe, expect, it, vi } from "vitest";
import { REDUCE_MOTION_ATTR, reduceMotion } from "@/lib/reduce-motion";

const CONTRACT = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../contracts/reduce-motion.json"), "utf-8"),
) as { attr: string };

describe("reduce-motion contract", () => {
  it("reads the attribute the shell sets", () => {
    expect(REDUCE_MOTION_ATTR).toBe(CONTRACT.attr);
  });

  it("stills the endless animations under the mark", () => {
    const css = readFileSync(path.resolve(__dirname, "../app/globals.css"), "utf-8");
    for (const target of [".square-dot.pulse", ".avatar-halo.pulse::after", ".responding-shimmer"]) {
      expect(css).toContain(`html[${CONTRACT.attr}] ${target}`);
    }
  });
});

describe("reduceMotion", () => {
  afterEach(() => {
    document.documentElement.removeAttribute(REDUCE_MOTION_ATTR);
    vi.unstubAllGlobals();
  });

  const media = (matches: boolean) =>
    vi.stubGlobal("matchMedia", (query: string) => ({ matches, media: query }) as MediaQueryList);

  it("is still when the shell marked the page", () => {
    media(false);
    document.documentElement.setAttribute(REDUCE_MOTION_ATTR, "");
    expect(reduceMotion()).toBe(true);
  });

  it("is still when the person asked for reduced motion", () => {
    media(true);
    expect(reduceMotion()).toBe(true);
  });

  it("moves otherwise", () => {
    media(false);
    expect(reduceMotion()).toBe(false);
  });
});
