// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The CLI freezes `mycelium-render` blocks, and a reader records what they did
// to a check or follow-up, in the shape contracts/render-blocks.json sets. The
// app reads that shape back, and the contract's examples are its fixtures.

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import {
  INTERACTIVE_TYPES,
  RENDER_KEY,
  RENDER_LANG,
  STATE_KEY,
  blockStatesOf,
  findFrozen,
  frozenBlocksOf,
  gitDiffData,
  gitLogData,
  gitShowData,
  gitTreeData,
  interactiveOf,
  stateFor,
  statusWord,
  testRunData,
  type FileStatus,
} from "@/lib/rendered-blocks";

const contract = JSON.parse(
  readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), "../../../contracts/render-blocks.json"), "utf8"),
) as {
  fence: string;
  key: string;
  types: string[];
  entry_fields: string[];
  statuses: FileStatus[];
  examples: Record<string, unknown>[];
  interactive: {
    key: string;
    types: string[];
    examples: { source: string; state: Record<string, unknown> }[];
  };
};

const READERS: Record<string, (data: unknown) => unknown> = {
  "git-tree": gitTreeData,
  "git-diff": gitDiffData,
  "git-show": gitShowData,
  "git-log": gitLogData,
  "test-run": testRunData,
};

describe("contracts/render-blocks.json", () => {
  it("names the fences and the frontmatter keys the app reads", () => {
    expect(RENDER_LANG).toBe(contract.fence);
    expect(RENDER_KEY).toBe(contract.key);
    expect(STATE_KEY).toBe(contract.interactive.key);
    expect([...INTERACTIVE_TYPES]).toEqual(contract.interactive.types);
  });

  it("has a word for every file status, and a reader for every type", () => {
    for (const s of contract.statuses) expect(statusWord(s)).toBeTruthy();
    expect(Object.keys(READERS).sort()).toEqual([...contract.types].sort());
  });

  it("reads every example, finds each by its source, and draws its data", () => {
    const blocks = frozenBlocksOf({ [contract.key]: contract.examples });
    expect(blocks).toHaveLength(contract.examples.length);
    for (const example of contract.examples) {
      for (const field of contract.entry_fields) expect(example).toHaveProperty(field);
      const block = findFrozen(blocks, example.source as string);
      expect(block?.command).toBe(example.command);
      // A block that couldn't run has no data, and is drawn from its text.
      if (example.data === null) expect(block?.text).toBeTruthy();
      else expect(READERS[block!.type](block!.data)).not.toBeNull();
    }
  });

  it("reads each interactive example's fields and the state recorded on it", () => {
    for (const example of contract.interactive.examples) {
      const block = interactiveOf(example.source);
      expect(block?.for).toBeTruthy();
      expect(block?.text).toBeTruthy();
      const state = stateFor(blockStatesOf({ [contract.interactive.key]: [example.state] }), example.source);
      expect(state).toEqual(example.state);
    }
  });
});
