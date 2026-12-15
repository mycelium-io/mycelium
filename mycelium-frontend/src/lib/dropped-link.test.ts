// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";

import { carriesLink, droppedLink, insertLink } from "@/lib/dropped-link";

const data = (items: Record<string, string>) => ({ getData: (type: string) => items[type] ?? "" });

describe("a dropped link", () => {
  it("is a drag with an address and no files", () => {
    expect(carriesLink(["text/uri-list", "text/plain"])).toBe(true);
    expect(carriesLink(["Files", "text/uri-list"])).toBe(false);
    expect(carriesLink(["text/plain"])).toBe(false);
  });

  it("is the first address in the list, skipping its comment lines", () => {
    expect(droppedLink(data({ "text/uri-list": "# a title\r\nhttps://example.com/a\r\nhttps://example.com/b" }))).toBe(
      "https://example.com/a",
    );
  });

  it("falls back to plain text only when that is a web address", () => {
    expect(droppedLink(data({ "text/plain": " https://example.com/a " }))).toBe("https://example.com/a");
    expect(droppedLink(data({ "text/plain": "some words" }))).toBeNull();
    expect(droppedLink(data({}))).toBeNull();
  });

  it("goes in where the caret is, with a space where it would run into a word", () => {
    expect(insertLink("see here", 4, 4, "https://x.y")).toEqual({ text: "see https://x.y here", caret: 15 });
    expect(insertLink("see", 3, 3, "https://x.y")).toEqual({ text: "see https://x.y", caret: 15 });
    expect(insertLink("", 0, 0, "https://x.y")).toEqual({ text: "https://x.y", caret: 11 });
    // A selection is replaced.
    expect(insertLink("see THIS now", 4, 8, "https://x.y")).toEqual({ text: "see https://x.y now", caret: 15 });
  });
});
