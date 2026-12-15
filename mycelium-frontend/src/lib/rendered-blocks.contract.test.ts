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
  githubLinks,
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
  links: Record<string, unknown> & {
    examples: {
      link: string;
      repo: string;
      url: string;
      sha?: string;
      head?: string;
      path?: string;
      line?: number;
      base?: string;
      tip?: string;
      branch?: string;
    }[];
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

  it("builds every links example's URL exactly", () => {
    const { links } = contract;
    expect(links.examples.length).toBeGreaterThan(0);
    for (const ex of links.examples) {
      const gh = githubLinks({ repo: ex.repo, head: ex.head, branch: ex.branch });
      const url =
        ex.link === "commit" ? gh.commit(ex.sha!)
        : ex.link === "file" ? gh.file(ex.path!)
        : ex.link === "file_line" ? gh.file(ex.path!, ex.line)
        : ex.link === "range" ? gh.range(`${ex.base}..${ex.tip}`)
        : ex.link === "branch" ? gh.branch()
        : undefined;
      expect(url, ex.link).toBe(ex.url);
    }
    // Every template the contract has, the app builds.
    const kinds = Object.keys(links).filter((k) => !k.startsWith("_") && k !== "examples");
    expect(kinds.sort()).toEqual(["branch", "commit", "file", "file_line", "range"]);
  });

  it("links nothing without a repository, and no branch for a detached HEAD", () => {
    const none = githubLinks({ head: "d9bc967", branch: "main", repo: null });
    expect([none.commit("d9bc967"), none.file("a.ts", 3), none.range("a..b"), none.branch()]).toEqual([null, null, null, null]);
    expect(githubLinks({ repo: "o/r", branch: "HEAD" }).branch()).toBeNull();
  });

  it("links nothing from a hand-edited repository or commit id that isn't shaped like one", () => {
    const head = "d9bc9671e2b04c55a0f3c1f5e8a9b7d6c4e3f2a1";
    for (const repo of ["o/r/../../evil", "o", "o/..", "-o/r", "o/r?x=1", "o/r#x", "evil.com/o/r", "o/r name", "o/r\n"]) {
      expect(githubLinks({ repo, head }).commit(head), repo).toBeNull();
    }
    expect(githubLinks({ repo: "o/r", head }).commit("../../pulls")).toBeNull();
    expect(githubLinks({ repo: "o/r", head }).commit("d9bc967")).toBe("https://github.com/o/r/commit/d9bc967");
    expect(githubLinks({ repo: "o/r", head: "../../x" }).file("a.ts")).toBeNull();
    expect(githubLinks({ repo: "my-org/repo.name_2", head }).file("a.ts")).toBe(`https://github.com/my-org/repo.name_2/blob/${head}/a.ts`);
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
