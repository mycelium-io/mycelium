// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import { alsoInChat, pingLinesOf, type ChatShows } from "@/lib/chat-shows";
import type { Event } from "@/lib/room-events";
import { NOTICE_TYPE, PING_TYPE } from "@/lib/threads";

const PIN = "urn:mycelium:episode:dependencies:t1";
const TOKENS = "urn:mycelium:episode:dependencies:t2";

const ping = (id: string, thread: string, message: string) =>
  ({ id, type: PING_TYPE, thread, raw: { pingMessage: message } }) as unknown as Event;

const said = (content: string, sender = "design") => ({ type: "broadcast", sender, content }) as unknown as Event;

const notice = (subkind: string, change?: string) =>
  ({ id: `n-${subkind}-${change}`, type: NOTICE_TYPE, raw: { subkind, change } }) as unknown as Event;

const shows = (over: Partial<ChatShows> = {}): ChatShows => ({
  boardMoves: new Set(["filed", "resolved"]),
  prChanges: new Set(["opened", "merged", "ci_failed"]),
  threadMessages: "each",
  ...over,
});

// Two messages in the pin's thread, then one in the tokens'.
const rows = [ping("p1", PIN, "m1"), ping("p2", PIN, "m2"), ping("p3", TOKENS, "m3")];
const loaded = new Map([
  ["m1", said("Lockfile pins 4.1.2\nmore below")],
  ["m2", said("Tests pass on 4.1.2", "builder")],
  ["m3", said("Tokens rotated")],
]);

describe("thread messages in the chat", () => {
  it("each: a line for every message, quoting its own first line", () => {
    const lines = pingLinesOf(rows, loaded, "each");
    expect([...lines.keys()]).toEqual(["p1", "p2", "p3"]);
    expect(lines.get("p1")).toMatchObject({ quote: "Lockfile pins 4.1.2", count: 1 });
    expect(lines.get("p2")?.said.sender).toBe("builder");
    expect(lines.get("p3")?.quote).toBe("Tokens rotated");
  });

  it("latest: a run from one thread is one line, quoting its newest message", () => {
    const lines = pingLinesOf(rows, loaded, "latest");
    expect([...lines.keys()]).toEqual(["p2", "p3"]);
    expect(lines.get("p2")).toMatchObject({ quote: "Tests pass on 4.1.2", count: 2 });
  });

  it("off: no line, and the ping stays on the rail alone", () => {
    expect(pingLinesOf(rows, loaded, "off").size).toBe(0);
    expect(alsoInChat(rows[0], shows({ threadMessages: "off" }))).toBe(false);
    expect(alsoInChat(rows[0], shows({ threadMessages: "latest" }))).toBe(true);
    expect(alsoInChat(rows[0], shows())).toBe(true);
  });

  it("draws nothing for a message it hasn't loaded", () => {
    const lines = pingLinesOf([ping("p9", TOKENS, "unloaded")], loaded, "each");
    expect(lines.size).toBe(0);
  });
});

describe("pull-request changes in the chat", () => {
  it("shows the changes the room picked, and only those", () => {
    expect(alsoInChat(notice("upstream", "merged"), shows())).toBe(true);
    expect(alsoInChat(notice("upstream", "approved"), shows())).toBe(false);
    const picked = shows({ prChanges: new Set(["approved"]) });
    expect(alsoInChat(notice("upstream", "approved"), picked)).toBe(true);
    expect(alsoInChat(notice("upstream", "merged"), picked)).toBe(false);
    expect(alsoInChat(notice("upstream", "merged"), shows({ prChanges: new Set() }))).toBe(false);
  });
});

describe("board moves in the chat", () => {
  it("still follow their own setting", () => {
    expect(alsoInChat(notice("filed"), shows())).toBe(true);
    expect(alsoInChat(notice("claimed"), shows())).toBe(false);
    expect(alsoInChat(notice("claimed"), shows({ boardMoves: new Set(["claimed"]) }))).toBe(true);
  });
});
