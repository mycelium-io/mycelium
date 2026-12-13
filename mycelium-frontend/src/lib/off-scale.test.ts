// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// What the lint rule against one-off sizes and gaps catches, and what it lets
// through (eslint/off-scale.mjs, used by eslint.config.mjs).

import { describe, expect, it } from "vitest";
import { OFF_SCALE } from "../../eslint/off-scale.mjs";

const offScale = new RegExp(OFF_SCALE);

describe("the off-scale lint pattern", () => {
  it.each([
    "text-[11px]",
    "text-[0.92em]",
    "text-[1.35rem]",
    "leading-[1.4]",
    "leading-[22px]",
    "mt-[40px]",
    "-mx-[9px]",
    "px-[5px]",
    "gap-[3px]",
    "gap-x-[6px]",
    "space-y-[2px]",
    // The logical forms, start and end.
    "ms-[7px]",
    "me-[2px]",
    "ps-[14px]",
    "pe-[22px]",
    // A size with a made-up line height after a slash.
    "text-label/[22px]",
    "text-sm/[1.4]",
  ])("refuses %s", (cls) => {
    expect(offScale.test(`flex ${cls} text-faint`)).toBe(true);
  });

  it("catches one at the start of a class string, or after a variant", () => {
    expect(offScale.test("text-[11px] font-mono")).toBe(true);
    expect(offScale.test("flex hover:mt-[3px]")).toBe(true);
  });

  it.each([
    "text-micro",
    "text-label/5",
    "leading-5",
    "mt-2",
    "ps-3.5",
    "-mx-3",
    "text-[var(--accent)]",
    "text-[#5cc7d2]",
    "mt-[12vh]",
    "w-[96px]",
    "grid-cols-[14px_1fr]",
    "ml-under-icon",
  ])("lets %s through", (cls) => {
    expect(offScale.test(`flex ${cls} text-faint`)).toBe(false);
  });
});
