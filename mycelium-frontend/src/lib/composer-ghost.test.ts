// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import { ghostOf } from "./composer-ghost";

/** The ghost for `text` typed with the cursor at its end, the trigger from `start`. */
const at = (text: string, start: number, insert: string) => ghostOf(text, text.length, { start, end: text.length }, { insert });

describe("ghostOf", () => {
  it("is the rest of the highlighted completion", () => {
    expect(at("@", 0, "@lead")).toBe("lead");
    expect(at("hi @bu", 3, "@builder")).toBe("ilder");
    expect(at("@~bu", 0, "@~builder")).toBe("ilder");
    expect(at("@!bu", 0, "@!builder")).toBe("ilder");
  });

  it("closes a memory link", () => {
    expect(at("see [[dec", 4, "[[decisions/db]]")).toBe("isions/db]]");
    expect(at("[[", 0, "[[context/goals]]")).toBe("context/goals]]");
  });

  it("finishes a command or an argument's value", () => {
    expect(at("/sum", 0, "/summarize-room")).toBe("marize-room");
    expect(at("/agent builder cl", 15, "claude")).toBe("aude");
  });

  it("matches what's typed whatever its case, and adds the candidate's own", () => {
    expect(at("@BU", 0, "@builder")).toBe("ilder");
  });

  it("is nothing when the candidate doesn't start with what's typed", () => {
    // A fuzzy match: there's nothing to put after it.
    expect(at("@der", 0, "@builder")).toBe("");
    // An emoji's insert is the emoji, not its shortcode.
    expect(at(":smi", 0, "😄")).toBe("");
  });

  it("is nothing when there's text after the cursor, so nothing has to move for it", () => {
    expect(ghostOf("@bu and more", 3, { start: 0, end: 3 }, { insert: "@builder" })).toBe("");
    // The cursor inside a word the trigger runs past.
    expect(ghostOf("@bui", 3, { start: 0, end: 4 }, { insert: "@builder" })).toBe("");
  });

  it("is nothing with no list open or no row lit", () => {
    expect(ghostOf("@bu", 3, null, { insert: "@builder" })).toBe("");
    expect(ghostOf("@bu", 3, { start: 0, end: 3 }, undefined)).toBe("");
  });

  it("is nothing once the whole token is typed", () => {
    expect(at("@builder", 0, "@builder")).toBe("");
  });
});
