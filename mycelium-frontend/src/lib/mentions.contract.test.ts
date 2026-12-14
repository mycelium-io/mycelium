// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Contract drift guard for @-mentions (frontend side). The hub parses message
// text for mentions too (persister.parse_mentions / parse_silent_mentions), and
// both assert contracts/mentions.json, so the app never rings for an `@~handle`
// the hub left silent, or draws one the hub woke someone for as silent.

import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import {
  INTERRUPT_MENTION_SIGIL,
  MENTION_GROUPS,
  MENTION_SIGIL,
  SILENT_MENTION_SIGIL,
  parseGroupMentions,
  parseInterruptMentions,
  parseMentions,
  parseSilentMentions,
  pickedSigil,
} from "@/lib/mentions";

const CONTRACT_PATH = path.resolve(__dirname, "../../../contracts/mentions.json");

const contract = JSON.parse(readFileSync(CONTRACT_PATH, "utf-8")) as {
  sigils: { mention: string; silent: string; interrupt: string };
  group_names: string[];
  pick_keys: Record<string, string | string[]>;
  cases: {
    text: string;
    mentions: string[];
    silent: string[];
    interrupt: string[];
    groups?: Record<string, string>;
  }[];
};

describe("mentions contract", () => {
  it("uses the contract's sigils", () => {
    expect({
      mention: MENTION_SIGIL,
      silent: SILENT_MENTION_SIGIL,
      interrupt: INTERRUPT_MENTION_SIGIL,
    }).toEqual(contract.sigils);
  });

  it("uses the contract's group names", () => {
    expect([...MENTION_GROUPS]).toEqual(contract.group_names);
  });

  it.each(contract.cases)("parses $text", ({ text, mentions, silent, interrupt, groups }) => {
    expect(parseMentions(text)).toEqual(mentions);
    expect(parseSilentMentions(text)).toEqual(silent);
    expect(parseInterruptMentions(text)).toEqual(interrupt);
    expect(parseGroupMentions(text)).toEqual(groups ?? {});
  });

  // The key accepting an `@` row picks its form, the same in the app and the TUI.
  it.each([true, false])("picks each key's form as pick_keys says (mac: %s)", (mac) => {
    const sigilOf = { mention: MENTION_SIGIL, silent: SILENT_MENTION_SIGIL, interrupt: INTERRUPT_MENTION_SIGIL };
    const keys = Object.entries(contract.pick_keys).filter(([k]) => !k.startsWith("_"));
    expect(keys.map(([k]) => k).sort()).toEqual(["enter", "mod+enter", "shift+enter", "tab"]);
    for (const [chord, form] of keys) {
      const parts = chord.split("+");
      const key = parts.at(-1) === "tab" ? "Tab" : "Enter";
      const mod = parts.includes("mod");
      const picked = pickedSigil(
        { key, shiftKey: parts.includes("shift"), metaKey: mod && mac, ctrlKey: mod && !mac },
        mac,
      );
      // `typed` keeps whatever sigil was typed: no sigil of the key's own.
      expect(picked).toBe(form === "typed" ? null : sigilOf[form as keyof typeof sigilOf]);
    }
  });
});
