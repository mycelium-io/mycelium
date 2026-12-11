// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/** A room's settings, as the settings page shows them.
 *
 *  The table is the hub's (`contracts/room-settings.json`, checked on every
 *  write to `settings/`); this copy adds what a person reads: a label, a line
 *  saying what it does, and a word for each choice. `room-settings.contract.test.ts`
 *  asserts the ids, kinds and options against the contract. */

import type { RoomSetting } from "@/lib/api";

export interface RoomSettingCopy {
  id: string;
  /** A `set` takes any of its options, a `choice` exactly one. */
  kind: "bool" | "int" | "set" | "choice";
  options?: readonly string[];
  default?: readonly string[] | string;
  label: string;
  help: string;
  /** What each option of a set or a choice reads as. */
  optionLabels?: Record<string, string>;
  /** The page section it sits in. */
  section: "Chat" | "Board" | "Agents";
}

/** How a thread's messages show in the room's chat. */
export type ThreadMessagesInChat = "off" | "latest" | "each";

const BOARD_MOVES: RoomSettingCopy = {
  id: "chat-board-moves",
  kind: "set",
  options: ["filed", "claimed", "released", "blocked", "unblocked", "expired", "resolved"],
  default: ["filed", "resolved"],
  label: "Board moves shown in the chat",
  help: "Every move stays on the activity rail. The ones picked here also get a line in the chat.",
  optionLabels: {
    filed: "New",
    claimed: "Claimed",
    released: "Released",
    blocked: "Blocked",
    unblocked: "Unblocked",
    expired: "Expired",
    resolved: "Resolved",
  },
  section: "Chat",
};

const THREAD_MESSAGES: RoomSettingCopy = {
  id: "chat-thread-messages",
  kind: "choice",
  options: ["off", "latest", "each"],
  default: "each",
  label: "Thread messages in the chat",
  help: "A line in the chat for what's said in a task's thread: who, which task, and its first line. The whole message stays in the thread.",
  optionLabels: { off: "Off", latest: "Latest only", each: "Every message" },
  section: "Chat",
};

const PR_CHANGES: RoomSettingCopy = {
  id: "chat-pr-changes",
  kind: "set",
  options: ["opened", "review_requested", "approved", "changes_requested", "ci_failed", "ci_passed", "merged", "closed"],
  default: ["opened", "merged", "ci_failed"],
  label: "Pull request changes shown in the chat",
  help: "Every change stays on the task's activity. The ones picked here also get a line in the chat.",
  optionLabels: {
    opened: "Opened",
    review_requested: "Review requested",
    approved: "Approved",
    changes_requested: "Changes requested",
    ci_failed: "CI red",
    ci_passed: "CI green",
    merged: "Merged",
    closed: "Closed",
  },
  section: "Chat",
};

export const ROOM_SETTINGS: readonly RoomSettingCopy[] = [
  BOARD_MOVES,
  THREAD_MESSAGES,
  PR_CHANGES,
  {
    id: "dependency-gate",
    kind: "bool",
    label: "Tasks wait for what they depend on",
    help: "A task that depends on an unfinished one can't be claimed until that one is done. Claiming with force still takes it.",
    section: "Board",
  },
  {
    id: "worker-turns",
    kind: "int",
    label: "Worker turns in this room",
    help: "How many turns the hub's workers can take here in total, so workers asking each other can't run forever. A room can lower the hub's limit, not raise it.",
    section: "Agents",
  },
];

/** A set setting's value from the room's settings, or its default while they load. */
function setOf(settings: readonly RoomSetting[], copy: RoomSettingCopy): ReadonlySet<string> {
  const entry = settings.find((s) => s.id === copy.id);
  const value = entry && Array.isArray(entry.value) ? (entry.value as string[]) : null;
  return new Set(value ?? (Array.isArray(copy.default) ? copy.default : []));
}

/** The board moves this room shows in its chat, from its settings (the
 *  default while they load). */
export function boardMovesInChat(settings: readonly RoomSetting[]): ReadonlySet<string> {
  return setOf(settings, BOARD_MOVES);
}

/** The pull-request changes (an `upstream` notice's `change`) this room shows
 *  in its chat, from its settings (the default while they load). */
export function prChangesInChat(settings: readonly RoomSetting[]): ReadonlySet<string> {
  return setOf(settings, PR_CHANGES);
}

/** How this room shows its threads' messages in its chat, from its settings
 *  (the default while they load, or for a value this app doesn't know). */
export function threadMessagesInChat(settings: readonly RoomSetting[]): ThreadMessagesInChat {
  const value = settings.find((s) => s.id === THREAD_MESSAGES.id)?.value;
  return THREAD_MESSAGES.options?.includes(value as string)
    ? (value as ThreadMessagesInChat)
    : (THREAD_MESSAGES.default as ThreadMessagesInChat);
}
