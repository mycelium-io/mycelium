// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import { mentionMode, pickedSigil, withSigil } from "@/lib/mentions";

const key = (k: string, mods: Partial<{ shiftKey: boolean; metaKey: boolean; ctrlKey: boolean; altKey: boolean }> = {}) => ({
  key: k,
  shiftKey: false,
  metaKey: false,
  ctrlKey: false,
  ...mods,
});

describe("pickedSigil", () => {
  it("interrupts on Shift+Enter, and names silently on Cmd+Enter on a Mac", () => {
    expect(pickedSigil(key("Enter", { shiftKey: true }), true)).toBe("@!");
    expect(pickedSigil(key("Enter", { metaKey: true }), true)).toBe("@~");
    // Ctrl isn't the Mac's modifier.
    expect(pickedSigil(key("Enter", { ctrlKey: true }), true)).toBeNull();
  });

  it("names silently on Ctrl+Enter elsewhere", () => {
    expect(pickedSigil(key("Enter", { ctrlKey: true }), false)).toBe("@~");
    expect(pickedSigil(key("Enter", { metaKey: true }), false)).toBeNull();
  });

  it("keeps the typed sigil for plain Enter, Tab and any other mix", () => {
    expect(pickedSigil(key("Enter"), true)).toBeNull();
    expect(pickedSigil(key("Tab", { shiftKey: true }), true)).toBeNull();
    expect(pickedSigil(key("Enter", { shiftKey: true, metaKey: true }), true)).toBeNull();
    expect(pickedSigil(key("Enter", { altKey: true }), false)).toBeNull();
  });
});

describe("withSigil", () => {
  it("writes a mention with another sigil, whatever it had", () => {
    expect(withSigil("@bob", "@!")).toBe("@!bob");
    expect(withSigil("@~bob", "@!")).toBe("@!bob");
    expect(withSigil("@!here", "@~")).toBe("@~here");
  });
});

describe("mentionMode", () => {
  it("says what @! and @~ do, and nothing for a plain @", () => {
    expect(mentionMode("@!")).toEqual({ label: "Interrupt", about: "stops a working agent", tone: "warn" });
    expect(mentionMode("@~")).toEqual({ label: "Silent", about: "names them without notifying", tone: "muted" });
    expect(mentionMode("@")).toBeNull();
    expect(mentionMode(undefined)).toBeNull();
  });
});
