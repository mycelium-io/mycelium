// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import { pingLinesOf } from "@/lib/chat-shows";
import type { Event } from "@/lib/room-events";
import { PING_TYPE } from "@/lib/threads";

const APPLE_PAY = "urn:mycelium:episode:cafe:t1";
const MENU = "urn:mycelium:episode:cafe:t2";

const ping = (id: string, thread: string, message: string) =>
  ({ id, type: PING_TYPE, thread, raw: { pingMessage: message } }) as unknown as Event;

const said = (content: string, sender = "design") => ({ type: "broadcast", sender, content }) as unknown as Event;

// Two messages in the Apple Pay thread, then one in the menu's.
const rows = [ping("p1", APPLE_PAY, "m1"), ping("p2", APPLE_PAY, "m2"), ping("p3", MENU, "m3")];
const loaded = new Map([
  ["m1", said("Wallet button is in\nmore below")],
  ["m2", said("Tests pass on Safari", "builder")],
  ["m3", said("Prices updated")],
]);

describe("thread messages in the chat", () => {
  it("each: a line for every message, quoting its own first line", () => {
    const lines = pingLinesOf(rows, loaded, "each");
    expect([...lines.keys()]).toEqual(["p1", "p2", "p3"]);
    expect(lines.get("p1")).toMatchObject({ quote: "Wallet button is in", count: 1 });
    expect(lines.get("p2")?.said.sender).toBe("builder");
    expect(lines.get("p3")?.quote).toBe("Prices updated");
  });

  it("latest: a run from one thread is one line, quoting its newest message", () => {
    const lines = pingLinesOf(rows, loaded, "latest");
    expect([...lines.keys()]).toEqual(["p2", "p3"]);
    expect(lines.get("p2")).toMatchObject({ quote: "Tests pass on Safari", count: 2 });
  });

  it("off: no line", () => {
    expect(pingLinesOf(rows, loaded, "off").size).toBe(0);
  });

  it("draws nothing for a message it hasn't loaded", () => {
    const lines = pingLinesOf([ping("p9", MENU, "unloaded")], loaded, "each");
    expect(lines.size).toBe(0);
  });
});
