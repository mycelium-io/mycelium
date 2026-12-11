// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Contract drift guard for the composer's `/` commands (app side). The TUI
// runs the same commands from its own copy (mycelium-cli's
// `tui/state/commands/`), and both assert contracts/composer-commands.json, so
// `/task fix it !` files the same task from either, and the same line is
// missing the same argument.

import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { ENGINE_KINDS } from "@/components/add-member-dialog";
import { expandPath, handleValid, normHandle, tildePath } from "@/components/launch-agent-dialog";
import { defaultName, timingEdit, timingOf, timingWords } from "@/components/schedules/schedule-form";
import { parseCapture } from "@/lib/board/capture";
import { extraFields, taskRequest } from "@/lib/board/file-capture";
import {
  COMPOSER_COMMANDS,
  SCHEDULE_TIMINGS,
  matchChoices,
  memoryKeyChoices,
  missingArg,
  parseCommand,
  scheduleDraft,
  usage,
} from "@/lib/composer-commands";
import { STANDARD_FOLDERS, keyProblem, threadKey } from "@/lib/memory-location";

const CONTRACT_PATH = path.resolve(__dirname, "../../../contracts/composer-commands.json");
const ENGINES_PATH = path.resolve(__dirname, "../../../contracts/engine-kinds.json");

// eslint-disable-next-line @typescript-eslint/no-explicit-any -- a JSON fixture, read case by case
const contract = JSON.parse(readFileSync(CONTRACT_PATH, "utf-8")) as any;
const NOW = "2026-08-28T18:00:00Z";

describe("composer-commands contract (frontend)", () => {
  it("declares the same commands and arguments", () => {
    expect(COMPOSER_COMMANDS).toEqual(contract.commands);
    expect(Object.fromEntries(COMPOSER_COMMANDS.map((c) => [c.name, usage(c)]))).toEqual(contract.usage);
  });

  it("says the same missing argument", () => {
    for (const c of contract.missing) {
      const parsed = parseCommand(c.line);
      expect(parsed ? parsed.command.name : null, c.line).toBe(c.command);
      expect(parsed ? missingArg(parsed) : null, c.line).toBe(c.missing);
    }
  });

  it("finds the same argument at the cursor", () => {
    for (const c of contract.cursor) {
      const parsed = parseCommand(c.line, c.cursor)!;
      const active = parsed.active === null ? null : parsed.command.args[parsed.active].name;
      expect({ active, word: parsed.word, args: parsed.args.map((a) => (a ? a.value : null)) }, c.line).toEqual({
        active: c.active,
        word: c.word,
        args: c.args,
      });
    }
  });

  it("files /task's line as the same task", () => {
    for (const c of contract.capture) {
      const parsed = parseCapture(c.input, "julia", NOW);
      expect(parsed.title, c.input).toBe(c.title);
      expect(taskRequest(parsed, "julia"), c.input).toEqual(c.request);
      expect(extraFields(parsed), c.input).toEqual(c.extra);
    }
  });

  it("reads /schedule's line into the same schedule", () => {
    expect(SCHEDULE_TIMINGS).toEqual(contract.schedule.timings);
    expect(timingOf(null)).toEqual(contract.schedule.default_timing);
    for (const c of contract.schedule.cases) {
      const draft = scheduleDraft(parseCommand(c.line)!);
      const timing = draft.timing ?? timingOf(null);
      expect(draft, c.line).toEqual(c.draft);
      expect(timingEdit(timing), c.line).toEqual(c.sends);
      expect(timingWords(timing), c.line).toBe(c.words);
      expect(draft.owner ? defaultName(draft.owner, "always") : null, c.line).toBe(c.name);
    }
    for (const c of contract.schedule.custom) {
      expect(timingEdit({ kind: "custom", text: c.text })).toEqual(c.sends);
      expect(timingWords({ kind: "custom", text: c.text })).toBe(c.words);
    }
  });

  it("puts memories and threads where the TUI does", () => {
    expect([...STANDARD_FOLDERS]).toEqual(contract.keys.standard_folders);
    for (const c of contract.keys.problems) expect(keyProblem(c.key), c.key).toBe(c.problem);
    for (const c of contract.keys.threads) expect(threadKey(c.title), c.title).toBe(c.key);
    for (const c of contract.keys.choices) {
      expect(matchChoices(memoryKeyChoices(contract.keys.known, STANDARD_FOLDERS, c.typed), c.typed), c.typed).toEqual(
        c.choices,
      );
    }
  });

  it("offers the hub's engines, and takes handles and folders alike", () => {
    expect(ENGINE_KINDS).toEqual(contract.engines);
    const hub = JSON.parse(readFileSync(ENGINES_PATH, "utf-8")) as { kinds: string[] };
    expect(ENGINE_KINDS.map((e) => e.kind).sort()).toEqual([...hub.kinds].sort());
    for (const c of contract.handles) {
      expect({ handle: normHandle(c.typed), valid: handleValid(c.typed) }, c.typed).toEqual({
        handle: c.handle,
        valid: c.valid,
      });
    }
    for (const c of contract.folders.expand) expect(expandPath(c.typed, c.roots), c.typed).toBe(c.path);
    for (const c of contract.folders.tilde) expect(tildePath(c.path), c.path).toBe(c.shown);
  });
});
