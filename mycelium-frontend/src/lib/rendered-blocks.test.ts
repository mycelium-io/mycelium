// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import {
  RENDER_KEY,
  bylineOf,
  captionOf,
  countOf,
  findFrozen,
  frozenBlocksOf,
  gitTreeData,
  testRunData,
  treeRows,
  type FrozenBlock,
  type GitTreeFile,
} from "@/lib/rendered-blocks";

const file = (path: string, extra: Partial<GitTreeFile> = {}): GitTreeFile => ({
  path,
  status: "modified",
  added: 1,
  deleted: 1,
  ...extra,
});

describe("frozenBlocksOf", () => {
  it("reads the frozen entries and leaves out one missing its source, type or command", () => {
    const blocks = frozenBlocksOf({
      [RENDER_KEY]: [
        { source: "type: test-run", type: "test-run", command: "pnpm test", facts: { exit_code: 0 }, data: {} },
        { type: "test-run", command: "pnpm test" },
        "not an entry",
      ],
    });
    expect(blocks).toHaveLength(1);
    expect(blocks[0].facts.exit_code).toBe(0);
    expect(frozenBlocksOf(null)).toEqual([]);
    expect(frozenBlocksOf({ [RENDER_KEY]: "nope" })).toEqual([]);
  });

  it("finds a fence's entry by its body, whatever trails it", () => {
    const blocks = frozenBlocksOf({
      [RENDER_KEY]: [{ source: "type: git-tree\nrange: a..b", type: "git-tree", command: "git diff", data: {} }],
    });
    expect(findFrozen(blocks, "type: git-tree\nrange: a..b\n")?.type).toBe("git-tree");
    expect(findFrozen(blocks, "type: git-tree\nrange: a..c")).toBeUndefined();
  });
});

describe("treeRows", () => {
  it("puts each folder once, its files under it, and each test under the file it tests", () => {
    const rows = treeRows([
      file("src/pay/refunds.ts"),
      file("src/pay/charge.ts"),
      file("src/pay/refunds.test.ts", { test_of: "src/pay/refunds.ts" }),
      file("docs/refunds.md"),
      file("README.md"),
    ]);
    expect(rows.map((r) => (r.kind === "dir" ? r.path : `${"  ".repeat(r.depth)}${r.name}`))).toEqual([
      "src/pay/",
      "  refunds.ts",
      "    refunds.test.ts",
      "  charge.ts",
      "docs/",
      "  refunds.md",
      "  README.md",
    ]);
  });

  it("keeps a test whose source isn't in the change in its own folder", () => {
    const rows = treeRows([file("tests/refunds.test.ts", { test_of: "src/refunds.ts" })]);
    expect(rows).toEqual([
      { kind: "dir", path: "tests/", depth: 0 },
      expect.objectContaining({ kind: "file", name: "refunds.test.ts", depth: 1, test: false }),
    ]);
  });
});

describe("a block's parts", () => {
  it("captions a command without the output format git was asked for", () => {
    const block = (command: string): FrozenBlock => ({ source: "", type: "git-log", command, facts: {}, data: {} });
    expect(captionOf(block("git log --format=%H%x09%s%x09%an 3f9a2c1..8be41d0"))).toBe("git log 3f9a2c1..8be41d0");
    expect(captionOf(block("git log --pretty=oneline a..b"))).toBe("git log a..b");
    expect(captionOf(block("git diff -M a..b -- src/x.ts"))).toBe("git diff -M a..b -- src/x.ts");
  });

  it("counts a new file's lines, a deleted file's loss, and a change both ways", () => {
    expect(countOf(file("a", { status: "added", added: 94, deleted: 0 }))).toBe("94");
    expect(countOf(file("a", { status: "deleted", added: 0, deleted: 37 }))).toBe("−37");
    expect(countOf(file("a", { added: 48, deleted: 12 }))).toBe("+48 −12");
  });

  it("reads only data with the shape it draws", () => {
    // A binary file has no line counts, and an unknown status reads as a change.
    expect(gitTreeData({ files: [{ path: "a.png", status: "weird", added: null, deleted: null }] })?.files[0]).toEqual({
      path: "a.png",
      status: "modified",
      added: null,
      deleted: null,
      test_of: null,
      from: null,
    });
    expect(countOf(file("a.png", { added: null, deleted: null }))).toBe("binary");
    expect(gitTreeData({ nope: true })).toBeNull();
    expect(testRunData({ summary: "3 passed", tail: ["ok", 4] })).toEqual({ summary: "3 passed", tail: ["ok"] });
    expect(testRunData({})).toBeNull();
  });

  it("says a test run's exit code in its byline, and a git command's only when it failed", () => {
    const facts = { head: "8be41d0c7a2f9e14", branch: "fix/x", dirty: true, exit_code: 1, at: "t", handle: "builder" };
    const run: FrozenBlock = { source: "", type: "test-run", command: "", facts, data: {} };
    expect(bylineOf(run, () => "Dec 12")).toBe(
      "frozen at save · exit 1 · as of 8be41d0 · fix/x · uncommitted changes · @builder · Dec 12",
    );
    const tree: FrozenBlock = { ...run, type: "git-tree", facts: { ...facts, exit_code: null } };
    expect(bylineOf(tree, () => "Dec 12")).not.toContain("exit");
    expect(bylineOf({ ...tree, facts: { ...facts, exit_code: 128 } }, () => "Dec 12")).toContain("exit 128");
  });
});
