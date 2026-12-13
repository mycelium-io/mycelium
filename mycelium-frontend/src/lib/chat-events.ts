// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/** Every kind of event a room's chat can show, and the room's choice of
 *  which do: the app's copy of `contracts/chat-events.json`, asserted by
 *  `chat-events.contract.test.ts`. The room setting `chat-events` maps each
 *  kind to `on`/`off` (`each`/`latest`/`off` for a thread's messages); the
 *  hub hands back every kind, filled in with its default, so a room that set
 *  nothing reads as today's chat. */

import type { RoomSetting } from "@/lib/api";
import type { Event } from "@/lib/room-events";
import { NOTICE_TYPE, PING_TYPE } from "@/lib/threads";

export const CHAT_EVENTS_SETTING = "chat-events";

export interface ChatEventKind {
  id: string;
  label: string;
  values: readonly string[];
  default: string;
}

export interface ChatEventGroup {
  id: string;
  label: string;
  kinds: readonly ChatEventKind[];
}

const onOff = (id: string, label: string, on = false): ChatEventKind => ({
  id,
  label,
  values: ["on", "off"],
  default: on ? "on" : "off",
});

export const CHAT_EVENT_GROUPS: readonly ChatEventGroup[] = [
  {
    id: "board",
    label: "Board",
    kinds: [
      onOff("filed", "New", true),
      onOff("claimed", "Claimed"),
      onOff("released", "Released"),
      onOff("resolved", "Resolved", true),
      onOff("blocked", "Blocked"),
      onOff("unblocked", "Unblocked"),
      onOff("expired", "Expired"),
      onOff("quiet", "Gone quiet"),
      onOff("floor", "Whose turn"),
    ],
  },
  {
    id: "threads",
    label: "Threads",
    kinds: [
      {
        id: "thread-message",
        label: "Messages in a task's thread",
        values: ["each", "latest", "off"],
        default: "each",
      },
    ],
  },
  {
    id: "pull-requests",
    label: "Pull requests",
    kinds: [
      onOff("pr-opened", "Opened", true),
      onOff("pr-review-requested", "Review requested"),
      onOff("pr-approved", "Approved"),
      onOff("pr-changes-requested", "Changes requested"),
      onOff("pr-ci-failed", "CI red", true),
      onOff("pr-ci-passed", "CI green"),
      onOff("pr-merged", "Merged", true),
      onOff("pr-closed", "Closed"),
    ],
  },
  {
    id: "memories",
    label: "Memories",
    kinds: [
      onOff("memory-created", "New memories", true),
      onOff("memory-updated", "New versions"),
      onOff("setting-changed", "Settings changed"),
      onOff("file-uploaded", "Files added", true),
    ],
  },
  {
    id: "members",
    label: "Members",
    kinds: [onOff("member-joined", "Joined", true), onOff("member-left", "Left")],
  },
  {
    id: "runs",
    label: "Runs",
    kinds: [onOff("run-started", "A flow starting", true), onOff("run-finished", "A run's outcome", true)],
  },
];

export const CHAT_EVENT_KINDS: readonly ChatEventKind[] = CHAT_EVENT_GROUPS.flatMap((g) => g.kinds);

/** What the room's chat shows: each kind's value. */
export type ChatShows = Readonly<Record<string, string>>;

/** How a room's chat shows a thread's messages. */
export type ThreadMessagesInChat = "each" | "latest" | "off";

/** Every kind at its default: a room that set nothing. */
export function chatEventDefaults(): Record<string, string> {
  return Object.fromEntries(CHAT_EVENT_KINDS.map((k) => [k.id, k.default]));
}

/** The room's choice, from its settings, over the defaults (what it shows
 *  while they load, and for a kind this app doesn't know a value of). */
export function chatShowsOf(settings: readonly RoomSetting[]): ChatShows {
  const out = chatEventDefaults();
  const value = settings.find((s) => s.id === CHAT_EVENTS_SETTING)?.value;
  if (value && typeof value === "object" && !Array.isArray(value)) {
    for (const kind of CHAT_EVENT_KINDS) {
      const chosen = (value as Record<string, unknown>)[kind.id];
      if (typeof chosen === "string" && kind.values.includes(chosen)) out[kind.id] = chosen;
    }
  }
  return out;
}

/** How the room's chat shows a thread's messages. */
export function threadMessagesOf(shows: ChatShows): ThreadMessagesInChat {
  const mode = shows["thread-message"];
  return mode === "latest" || mode === "off" ? mode : "each";
}

/** A pull request notice's `change`, as the kind it is. */
const PR_KIND: Readonly<Record<string, string>> = {
  opened: "pr-opened",
  review_requested: "pr-review-requested",
  approved: "pr-approved",
  changes_requested: "pr-changes-requested",
  ci_failed: "pr-ci-failed",
  ci_passed: "pr-ci-passed",
  merged: "pr-merged",
  closed: "pr-closed",
};

const BOARD_KINDS = new Set(CHAT_EVENT_GROUPS[0].kinds.map((k) => k.id));

/** Memory saves under these get no line of their own: a board row's notices,
 *  the members list, a run's own lines and the line under a message that
 *  started a thread already say them. */
export const MEMORY_NOT_IN_CHAT = ["work/", "decisions/", "status/", "failed/", "agents/", "log/", "threads/"] as const;

/** The kind of event `event` is, when it is one a room chooses to show; null
 *  for what was said (always shown) and for what never gets a chat line. */
export function chatEventKindOf(event: Event): string | null {
  if (event.type === PING_TYPE) return "thread-message";
  if (event.type === NOTICE_TYPE) {
    const subkind = (event.raw.subkind as string) || "filed";
    if (subkind === "upstream") return PR_KIND[(event.raw.change as string | undefined) ?? ""] ?? null;
    return BOARD_KINDS.has(subkind) ? subkind : null;
  }
  if (event.type === "envelope_knowledge") {
    const key = (event.raw.key as string | undefined) ?? "";
    if (MEMORY_NOT_IN_CHAT.some((prefix) => key.startsWith(prefix))) return null;
    if (key.startsWith("settings/")) return "setting-changed";
    if (key.startsWith("uploads/")) return "file-uploaded";
    return event.raw.created === true ? "memory-created" : "memory-updated";
  }
  if (event.type === "coordination_join") return "member-joined";
  if (event.type === "coordination_leave") return "member-left";
  if (event.type === "coordination_consensus") return "run-finished";
  if (event.conductor?.event === "open") return "run-started";
  return null;
}

/** Activity types: one of these that no kind names (a memory save under a
 *  prefix above, the verifier's flag) stays on the rail and in the Stream. */
const ACTIVITY_ONLY = new Set([PING_TYPE, NOTICE_TYPE, "envelope_knowledge"]);

/** Whether `event` gets a line in the chat: what was said always does; an
 *  event of a kind the room chooses, when the room has it on; any other
 *  activity never does. */
export function shownInChat(event: Event, shows: ChatShows): boolean {
  const kind = chatEventKindOf(event);
  if (kind === null) return !ACTIVITY_ONLY.has(event.type);
  return (shows[kind] ?? "off") !== "off";
}
