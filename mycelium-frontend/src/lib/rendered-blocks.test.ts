// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import {
  RENDER_KEY,
  argumentOf,
  captionOf,
  countOf,
  detailsOf,
  failedExit,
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

  it("lists a block's details: the command, its type, and only the facts that were recorded", () => {
    const facts = { head: "8be41d0c7a2f9e14", branch: "fix/x", dirty: true, exit_code: 1, at: "t", handle: "builder" };
    const run: FrozenBlock = { source: "", type: "test-run", command: "pnpm test", facts, data: {} };
    expect(detailsOf(run, () => "Dec 12, 09:00")).toEqual([
      ["Command", "pnpm test"],
      ["Type", "test-run"],
      ["Commit", "8be41d0"],
      ["Branch", "fix/x"],
      ["Checkout", "Uncommitted changes"],
      ["By", "@builder"],
      ["Ran", "Dec 12, 09:00"],
      ["Exit code", "1"],
    ]);
    // A git command that ran has no exit code, and nothing unrecorded is listed.
    expect(detailsOf({ ...run, type: "git-tree", facts: { exit_code: null } }, () => "")).toEqual([
      ["Command", "pnpm test"],
      ["Type", "git-tree"],
    ]);
    // An excerpt also says which commit and lines it shows.
    const show: FrozenBlock = {
      ...run,
      type: "git-show",
      facts: {},
      data: { path: "a.ts", at: "8be41d0c7a2f", file_lines: 40, lines: [{ n: 12, text: "x" }, { n: 13, text: "y" }] },
    };
    expect(detailsOf(show, () => "").slice(2)).toEqual([
      ["Shown at", "8be41d0"],
      ["Lines", "12–13 of 40"],
    ]);
  });

  it("draws an exit code only when the run failed", () => {
    const run = (exit_code: number | null): FrozenBlock => ({ source: "", type: "test-run", command: "", facts: { exit_code }, data: {} });
    expect(failedExit(run(1))).toBe(1);
    expect(failedExit(run(128))).toBe(128);
    expect(failedExit(run(0))).toBeNull();
    expect(failedExit(run(null))).toBeNull();
  });

  it("reads a fence's own argument, such as a log's range", () => {
    expect(argumentOf("type: git-log\nrange: 3f9a2c1..8be41d0", "range")).toBe("3f9a2c1..8be41d0");
    expect(argumentOf("type: git-log", "range")).toBeNull();
  });
});
