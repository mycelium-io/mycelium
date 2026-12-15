// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Contract drift guard for the spore beside "@x is working…" (app side). The
// TUI draws the same spore from its own copy (mycelium-cli's
// `tui/render/working.py`), and both assert contracts/responding-mark.json.

import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { SPORE_FRAMES, SPORE_FRAME_MS, SPORE_STILL } from "@/components/responding-mark";

const CONTRACT = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../contracts/responding-mark.json"), "utf-8"),
) as { frames: string[]; still: string; frame_ms: number; sweep_s: number };

describe("responding-mark contract", () => {
  it("steps through the contract's glyphs at its pace", () => {
    expect([...SPORE_FRAMES]).toEqual(CONTRACT.frames);
    expect(SPORE_FRAME_MS).toBe(CONTRACT.frame_ms);
    expect(SPORE_STILL).toBe(CONTRACT.still);
  });

  it("sweeps the light across the words in the contract's time", () => {
    const css = readFileSync(path.resolve(__dirname, "../app/globals.css"), "utf-8");
    const rule = css.match(/\.responding-shimmer \{[^}]*animation: responding-sweep ([\d.]+)s/);
    expect(rule?.[1]).toBeDefined();
    expect(Number(rule?.[1])).toBe(CONTRACT.sweep_s);
  });
});
