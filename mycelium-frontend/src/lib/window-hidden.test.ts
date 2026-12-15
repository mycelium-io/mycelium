// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { afterEach, describe, expect, it, vi } from "vitest";

import { HIDDEN_ATTR, markWhileHidden } from "@/lib/window-hidden";

afterEach(() => vi.restoreAllMocks());

describe("the hidden-window mark", () => {
  it("is on <html> while the page can't be seen, and off when it can", () => {
    let state: DocumentVisibilityState = "visible";
    vi.spyOn(document, "visibilityState", "get").mockImplementation(() => state);
    const stop = markWhileHidden();
    expect(document.documentElement.hasAttribute(HIDDEN_ATTR)).toBe(false);

    state = "hidden";
    document.dispatchEvent(new Event("visibilitychange"));
    expect(document.documentElement.hasAttribute(HIDDEN_ATTR)).toBe(true);

    state = "visible";
    document.dispatchEvent(new Event("visibilitychange"));
    expect(document.documentElement.hasAttribute(HIDDEN_ATTR)).toBe(false);

    state = "hidden";
    document.dispatchEvent(new Event("visibilitychange"));
    stop();
    // Unmounted: the mark goes, so nothing stays paused.
    expect(document.documentElement.hasAttribute(HIDDEN_ATTR)).toBe(false);
  });
});
