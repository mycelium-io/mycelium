// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The app's copy of contracts/chat-events.json: every kind a room can show in
// its chat, its group, label, values and default, and the memory saves that
// never get a line. The settings screen and the chat both read this copy.

import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { CHAT_EVENT_GROUPS, CHAT_EVENTS_SETTING, MEMORY_NOT_IN_CHAT } from "@/lib/chat-events";

const contract = JSON.parse(readFileSync(path.resolve(__dirname, "../../../contracts/chat-events.json"), "utf-8")) as {
  setting: string;
  groups: { id: string; label: string; kinds: { id: string; label: string; values: string[]; default: string }[] }[];
  not_in_chat: { memory_prefixes: Record<string, string> };
};

describe("chat events contract", () => {
  it("names the same setting", () => {
    expect(CHAT_EVENTS_SETTING).toBe(contract.setting);
  });

  it("has every group and kind, in order, with its label, values and default", () => {
    const ours = CHAT_EVENT_GROUPS.map((g) => ({
      id: g.id,
      label: g.label,
      kinds: g.kinds.map((k) => ({ id: k.id, label: k.label, values: [...k.values], default: k.default })),
    }));
    const theirs = contract.groups.map((g) => ({
      id: g.id,
      label: g.label,
      kinds: g.kinds.map((k) => ({ id: k.id, label: k.label, values: k.values, default: k.default })),
    }));
    expect(ours).toEqual(theirs);
  });

  it("leaves out the same memory saves", () => {
    expect([...MEMORY_NOT_IN_CHAT]).toEqual(Object.keys(contract.not_in_chat.memory_prefixes));
  });
});
