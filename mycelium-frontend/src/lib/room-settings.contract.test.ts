// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Contract drift guard for room settings (frontend side). The hub checks every
// write to settings/ against contracts/room-settings.json; the settings page
// draws its controls from this copy, so a setting the hub added, renamed or
// gave new choices to would otherwise show the wrong control or none.

import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import type { RoomSetting } from "@/lib/api";
import { boardMovesInChat, prChangesInChat, ROOM_SETTINGS, threadMessagesInChat } from "@/lib/room-settings";

const CONTRACT_PATH = path.resolve(__dirname, "../../../contracts/room-settings.json");
const WIRE_PATH = path.resolve(__dirname, "../../../contracts/message-wire.json");

const contract = JSON.parse(readFileSync(CONTRACT_PATH, "utf-8")) as {
  settings: { id: string; kind: string; options?: string[]; default?: string[] | string }[];
};
const wire = JSON.parse(readFileSync(WIRE_PATH, "utf-8")) as { notice: { upstream_changes: string[] } };

const setting = (id: string, value: unknown) => ({ id, value }) as RoomSetting;

describe("room settings contract", () => {
  it("lists every setting the hub has, in its order", () => {
    expect(ROOM_SETTINGS.map((s) => s.id)).toEqual(contract.settings.map((s) => s.id));
  });

  it("matches each setting's kind, choices and default", () => {
    for (const ours of ROOM_SETTINGS) {
      const theirs = contract.settings.find((s) => s.id === ours.id)!;
      expect(ours.kind).toBe(theirs.kind);
      expect(ours.options ?? undefined).toEqual(theirs.options);
      expect(ours.default ?? undefined).toEqual(theirs.default);
    }
  });

  it("labels every choice of a set or a choice", () => {
    for (const s of ROOM_SETTINGS) {
      for (const option of s.options ?? []) expect(s.optionLabels?.[option]).toBeTruthy();
    }
  });

  it("offers every pull-request change the wire has", () => {
    const ours = ROOM_SETTINGS.find((s) => s.id === "chat-pr-changes")!;
    expect(ours.options).toEqual(wire.notice.upstream_changes);
  });
});

describe("boardMovesInChat", () => {
  it("is the default before the settings load", () => {
    expect([...boardMovesInChat([])]).toEqual(["filed", "resolved"]);
  });

  it("is the room's choice once they have", () => {
    expect([...boardMovesInChat([setting("chat-board-moves", ["claimed", "blocked"])])]).toEqual([
      "claimed",
      "blocked",
    ]);
  });
});

describe("prChangesInChat", () => {
  it("is opened, merged and CI going red before the settings load", () => {
    expect([...prChangesInChat([])]).toEqual(["opened", "merged", "ci_failed"]);
  });

  it("is the room's choice once they have, none included", () => {
    expect([...prChangesInChat([setting("chat-pr-changes", ["approved"])])]).toEqual(["approved"]);
    expect([...prChangesInChat([setting("chat-pr-changes", [])])]).toEqual([]);
  });
});

describe("threadMessagesInChat", () => {
  it("is every message before the settings load", () => {
    expect(threadMessagesInChat([])).toBe("each");
  });

  it.each(["off", "latest", "each"])("is %s when the room picked it", (choice) => {
    expect(threadMessagesInChat([setting("chat-thread-messages", choice)])).toBe(choice);
  });

  it("falls back to the default for a value this app doesn't know", () => {
    expect(threadMessagesInChat([setting("chat-thread-messages", "summary")])).toBe("each");
  });
});
