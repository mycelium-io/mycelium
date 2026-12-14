// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Contract drift guard for a page inside a message (app side). The TUI reads
// contracts/page-blocks.json too, to show a page's alt line where it can't
// draw one, so the two never disagree on the fence, its keys or the alt.

import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { PAGE_CAP, PAGE_KEYS, PAGE_LANG, pageAlt, pageBlockOf, withPageAlts } from "@/lib/page-blocks";

const contract = JSON.parse(readFileSync(path.resolve(__dirname, "../../../contracts/page-blocks.json"), "utf-8")) as {
  fence: string;
  keys: string[];
  cap_px: number;
  alt_default: string;
  blocks: { body: string; uses: string[]; unknown: string[]; alt: string | null; html: string }[];
  texts: { text: string; plain: string }[];
};

describe("page blocks contract", () => {
  it("uses the contract's fence, keys, cap and default alt", () => {
    expect(PAGE_LANG).toBe(contract.fence);
    expect([...PAGE_KEYS]).toEqual(contract.keys);
    expect(PAGE_CAP).toBe(contract.cap_px);
    expect(pageAlt({ alt: null })).toBe(contract.alt_default);
  });

  it.each(contract.blocks)("reads $body", ({ body, ...read }) => {
    expect(pageBlockOf(body)).toEqual(read);
  });

  it.each(contract.texts)("swaps each page for its alt in $text", ({ text, plain }) => {
    expect(withPageAlts(text)).toBe(plain);
  });
});
