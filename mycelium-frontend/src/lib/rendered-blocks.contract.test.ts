// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The CLI freezes `mycelium-render` blocks in the shape contracts/render-blocks.json
// sets, and the app reads that shape back. Its examples are the app's fixtures.

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import {
  RENDER_KEY,
  RENDER_LANG,
  findFrozen,
  frozenBlocksOf,
  gitTreeData,
  statusWord,
  testRunData,
  treeRows,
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
};

describe("contracts/render-blocks.json", () => {
  it("names the fence and the frontmatter key the app reads", () => {
    expect(RENDER_LANG).toBe(contract.fence);
    expect(RENDER_KEY).toBe(contract.key);
  });

  it("has a word for every file status", () => {
    for (const s of contract.statuses) expect(statusWord(s)).toBeTruthy();
  });

  it("reads every example, and finds each by its source", () => {
    const blocks = frozenBlocksOf({ [contract.key]: contract.examples });
    expect(blocks).toHaveLength(contract.examples.length);
    for (const example of contract.examples) {
      for (const field of contract.entry_fields) expect(example).toHaveProperty(field);
      expect(findFrozen(blocks, example.source as string)?.command).toBe(example.command);
    }
  });

  it("draws each type's example data", () => {
    const blocks = frozenBlocksOf({ [contract.key]: contract.examples });
    expect(new Set(blocks.map((b) => b.type))).toEqual(new Set(contract.types));
    for (const b of blocks) {
      if (b.type === "git-tree") {
        const data = gitTreeData(b.data);
        expect(data?.files.length).toBeGreaterThan(0);
        expect(treeRows(data!.files).length).toBeGreaterThan(data!.files.length - 1);
        expect(data?.folded?.every((g) => Array.isArray(g.files))).toBe(true);
      } else {
        expect(testRunData(b.data)?.summary).toBeTruthy();
      }
    }
  });
});
