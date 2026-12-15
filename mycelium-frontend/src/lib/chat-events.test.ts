// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import type { RoomSetting } from "@/lib/api";
import {
  CHAT_EVENT_KINDS,
  chatEventDefaults,
  chatEventKindOf,
  chatShowsOf,
  shownInChat,
  threadMessagesOf,
} from "@/lib/chat-events";
import type { Event } from "@/lib/room-events";
import { NOTICE_TYPE, PING_TYPE } from "@/lib/threads";

const ev = (type: string, raw: Record<string, unknown> = {}, extra: Record<string, unknown> = {}) =>
  ({ id: `${type}-${JSON.stringify(raw)}`, type, raw, ...extra }) as unknown as Event;

const notice = (subkind: string, change?: string) => ev(NOTICE_TYPE, { subkind, change });
const saved = (key: string, created: boolean) => ev("envelope_knowledge", { key, created });

const shows = (over: Record<string, string> = {}) => ({ ...chatEventDefaults(), ...over });

// One event of every kind, as the app parses it off the wire.
const ONE_OF_EACH: Record<string, Event> = {
  filed: notice("filed"),
  claimed: notice("claimed"),
  released: notice("released"),
  resolved: notice("resolved"),
  blocked: notice("blocked"),
  unblocked: notice("unblocked"),
  expired: notice("expired"),
  quiet: notice("quiet"),
  floor: notice("floor"),
  "thread-message": ev(PING_TYPE),
  "pr-opened": notice("upstream", "opened"),
  "pr-review-requested": notice("upstream", "review_requested"),
  "pr-approved": notice("upstream", "approved"),
  "pr-changes-requested": notice("upstream", "changes_requested"),
  "pr-ci-failed": notice("upstream", "ci_failed"),
  "pr-ci-passed": notice("upstream", "ci_passed"),
  "pr-merged": notice("upstream", "merged"),
  "pr-closed": notice("upstream", "closed"),
  "memory-created": saved("reviews/sunday-trips", true),
  "memory-updated": saved("reviews/sunday-trips", false),
  "setting-changed": saved("settings/chat-events", false),
  "file-uploaded": saved("uploads/route-14-map.png", true),
  "member-joined": ev("coordination_join"),
  "member-left": ev("coordination_leave"),
  "run-started": ev("broadcast", {}, { conductor: { event: "open" } }),
  "run-finished": ev("coordination_consensus"),
};

describe("every kind of event", () => {
  it("is recognized for what it is", () => {
    expect(Object.keys(ONE_OF_EACH).sort()).toEqual(CHAT_EVENT_KINDS.map((k) => k.id).sort());
    for (const [kind, event] of Object.entries(ONE_OF_EACH)) expect(chatEventKindOf(event)).toBe(kind);
  });

  it.each(CHAT_EVENT_KINDS.map((k) => k.id))("%s can be turned on and off", (kind) => {
    const event = ONE_OF_EACH[kind];
    const on = kind === "thread-message" ? "each" : "on";
    expect(shownInChat(event, shows({ [kind]: on }))).toBe(true);
    expect(shownInChat(event, shows({ [kind]: "off" }))).toBe(false);
  });

  it("by default, today's chat plus new memories and files", () => {
    const shown = Object.entries(ONE_OF_EACH)
      .filter(([, event]) => shownInChat(event, shows()))
      .map(([kind]) => kind);
    expect(shown.sort()).toEqual(
      [
        "filed",
        "resolved",
        "thread-message",
        "pr-opened",
        "pr-ci-failed",
        "pr-merged",
        "memory-created",
        "file-uploaded",
        "member-joined",
        "run-started",
        "run-finished",
      ].sort(),
    );
  });
});

describe("what never gets a chat line", () => {
  it("a board row's save, a member's manifest, a run's record and a message's thread, whatever is on", () => {
    const all = Object.fromEntries(CHAT_EVENT_KINDS.map((k) => [k.id, k.values[0]]));
    for (const key of ["work/pin-strcase-utils", "decisions/db", "agents/design", "log/episodes/a1", "threads/route-map"]) {
      expect(chatEventKindOf(saved(key, true))).toBeNull();
      expect(shownInChat(saved(key, true), all)).toBe(false);
    }
  });

  it("the verifier's flag, and a notice no kind names", () => {
    const all = Object.fromEntries(CHAT_EVENT_KINDS.map((k) => [k.id, k.values[0]]));
    expect(shownInChat(notice("check"), all)).toBe(false);
    expect(shownInChat(notice("upstream", "pushed"), all)).toBe(false);
  });

  it("but what was said always does", () => {
    const none = Object.fromEntries(CHAT_EVENT_KINDS.map((k) => [k.id, "off"]));
    expect(shownInChat(ev("broadcast"), none)).toBe(true);
  });
});

describe("the room's choice", () => {
  const setting = (value: unknown) => [{ id: "chat-events", value } as RoomSetting];

  it("is the defaults before the settings load", () => {
    expect(chatShowsOf([])).toEqual(chatEventDefaults());
    expect(threadMessagesOf(chatShowsOf([]))).toBe("each");
  });

  it("reads what the hub hands back, over the defaults", () => {
    const read = chatShowsOf(setting({ "member-joined": "off", "thread-message": "latest" }));
    expect(read["member-joined"]).toBe("off");
    expect(threadMessagesOf(read)).toBe("latest");
    expect(read.filed).toBe("on");
  });

  it("ignores a value this app doesn't know", () => {
    expect(chatShowsOf(setting({ filed: "maybe" })).filed).toBe("on");
  });
});
