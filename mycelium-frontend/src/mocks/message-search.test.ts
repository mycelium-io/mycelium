// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import { getRoomFixture } from "@/mocks/fixtures";
import { mockMessageSearch } from "@/mocks/message-search";

const room = getRoomFixture("dependencies")!;
const episode = "urn:mycelium:episode:dependencies:f1a5c7";

describe("mock message search", () => {
  // A thread's find bar asks `thread:<episode>`, as the hub reads it.
  it("finds one thread's messages by its id or its short id", () => {
    const whole = mockMessageSearch(room, `thread:${episode}`, 50);
    expect(whole.total).toBeGreaterThan(0);
    expect(whole.hits.every((h) => h.thread === episode)).toBe(true);
    expect(mockMessageSearch(room, "thread:f1a5", 50).total).toBe(whole.total);
    expect(mockMessageSearch(room, `-thread:${episode}`, 500).hits.some((h) => h.thread === episode)).toBe(false);
  });
});
