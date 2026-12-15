// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import { FONT_SIZES, cn } from "@/lib/utils";

describe("cn", () => {
  it("keeps one of this app's font sizes alongside a text color", () => {
    // Both are `text-*`; only a merge that knows the size scale keeps both.
    expect(cn("text-label text-muted-foreground")).toBe("text-label text-muted-foreground");
    expect(cn("text-micro", "text-text")).toBe("text-micro text-text");
  });

  it("knows every size in the scale as a size, not a color", () => {
    for (const size of FONT_SIZES) expect(cn(`text-${size} text-faint`)).toBe(`text-${size} text-faint`);
  });

  it("still collapses two sizes, or two colors, to the last one", () => {
    expect(cn("text-label text-body")).toBe("text-body");
    expect(cn("text-text text-muted-foreground")).toBe("text-muted-foreground");
  });
});
