// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/** A room's settings, as the settings page shows them.
 *
 *  The table is the hub's (`contracts/room-settings.json`, checked on every
 *  write to `settings/`); this copy adds what a person reads: a label, a line
 *  saying what it does, and a word for each choice. `room-settings.contract.test.ts`
 *  asserts the ids, kinds and options against the contract. The kinds of event
 *  in `chat-events` are `lib/chat-events.ts`. */

export interface RoomSettingCopy {
  id: string;
  /** A `set` takes any of its options, a `choice` exactly one; `events` is a
   *  map from each kind of event to its value (`lib/chat-events.ts`). */
  kind: "bool" | "int" | "set" | "choice" | "events";
  options?: readonly string[];
  default?: readonly string[] | string;
  label: string;
  help: string;
  /** What each option of a set or a choice reads as. */
  optionLabels?: Record<string, string>;
  /** The page section it sits in. */
  section: "Chat" | "Board" | "Agents";
}

export const ROOM_SETTINGS: readonly RoomSettingCopy[] = [
  {
    id: "chat-events",
    kind: "events",
    label: "What the chat shows",
    help: "Everything stays on the activity rail and in the Stream. What's on here also gets a line in the chat.",
    section: "Chat",
  },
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
