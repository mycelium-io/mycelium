// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";
import { MarkdownContent } from "@/components/markdown-content";
import { FOLD_AT, FrozenBlocks } from "@/components/rendered-block";
import { RENDER_KEY, frozenBlocksOf } from "@/lib/rendered-blocks";

const TREE = "type: git-tree\nrange: a1..b2";
const RUN = "type: test-run\ncommand: pnpm test";
// A git command that ran has no exit code, as the contract says; a test run has its own.
// Run two hours ago, so its age reads "ago" whenever the tests run.
const RAN_AT = new Date(Date.now() - 2 * 60 * 60_000).toISOString();
const facts = (exit_code: number | null = null) => ({ head: "b2", branch: "fix/x", dirty: false, exit_code, at: RAN_AT, handle: "builder" });

function page(entries: unknown[], body: string) {
  render(
    <FrozenBlocks blocks={frozenBlocksOf({ [RENDER_KEY]: entries })}>
      <MarkdownContent links={null}>{body}</MarkdownContent>
    </FrozenBlocks>,
  );
}

const fence = (source: string) => "```mycelium-render\n" + source + "\n```";

describe("a frozen mycelium-render block", () => {
  it("draws a git-tree in place of its fence: files, tests under their source, its totals and its age", async () => {
    page(
      [
        {
          source: TREE,
          type: "git-tree",
          command: "git diff --numstat a1 b2",
          facts: facts(),
          data: {
            files: [
              { path: "src/stops.ts", status: "modified", added: 48, deleted: 12 },
              { path: "src/stops.test.ts", status: "added", added: 61, deleted: 0, test_of: "src/stops.ts" },
            ],
            folded: [{ label: "pnpm-lock.yaml", added: 212, deleted: 40 }],
          },
        },
      ],
      fence(TREE),
    );
    const block = screen.getByRole("figure", { name: /git-tree/ });
    expect(within(block).getByText("src/")).toBeInTheDocument();
    expect(within(block).getByText("+48 −12")).toBeInTheDocument();
    expect(within(block).getByText("new")).toBeInTheDocument();
    expect(within(block).getByText(/Folded pnpm-lock\.yaml \+212 −40/)).toBeInTheDocument();
    // Nothing about the run is on the block but its age: no command, type,
    // commit, branch or who.
    for (const fact of [/git diff/, /^git-tree$/, /\bb2\b/, /fix\/x/, /@builder/, /exit/]) {
      expect(within(block).queryByText(fact)).toBeNull();
    }
    // The source the agent wrote isn't shown once there's output for it.
    expect(screen.queryByText(/range: a1\.\.b2/)).toBeNull();
    // The age opens the rest. It goes nowhere, so nothing about it says "link".
    const age = within(block).getByRole("button", { name: /ago|yesterday/ });
    expect(age.className).not.toMatch(/hover:|underline|text-accent|cursor-pointer/);
    await userEvent.hover(age);
    const details = await screen.findByRole("tooltip");
    for (const row of ["git diff --numstat a1 b2", "git-tree", "b2", "fix/x", "Clean", "@builder"]) {
      expect(within(details).getByText(row)).toBeInTheDocument();
    }
  });

  it("folds a long tree behind a more-lines control", async () => {
    const files = Array.from({ length: FOLD_AT.tree + 4 }, (_, i) => ({ path: `f${i}.ts`, status: "modified", added: 1, deleted: 0 }));
    page([{ source: TREE, type: "git-tree", command: "git diff", facts: facts(), data: { files } }], fence(TREE));
    expect(screen.queryByText(`f${FOLD_AT.tree + 3}.ts`)).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "4 more lines" }));
    expect(screen.getByText(`f${FOLD_AT.tree + 3}.ts`)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Fewer lines" })).toHaveAttribute("aria-expanded", "true");
  });

  it("draws a passing run green and a failed one red, with exit 1 in red only on the failed one", () => {
    page(
      [
        { source: RUN, type: "test-run", command: "pnpm test", facts: facts(0), data: { summary: "42 passed" } },
        { source: `${RUN} b`, type: "test-run", command: "pnpm test b", facts: facts(1), data: { summary: "1 failed", tail: ["✗ stops keeps their old names"] } },
      ],
      `${fence(RUN)}\n\n${fence(`${RUN} b`)}`,
    );
    expect(screen.getByText("42 passed")).toHaveClass("text-green");
    expect(screen.getByText("1 failed")).toHaveClass("text-red");
    expect(screen.getByText("✗ stops keeps their old names")).toBeInTheDocument();
    expect(screen.getByText("exit 1")).toHaveClass("text-red");
    expect(screen.queryByText("exit 0")).toBeNull();
  });

  it("shows a fence with no frozen output as its source, not rendered yet", () => {
    page([], fence(RUN));
    const block = screen.getByRole("figure", { name: "A block not rendered yet" });
    expect(within(block).getByText(/command: pnpm test/)).toBeInTheDocument();
    expect(within(block).getByText("Not rendered yet")).toBeInTheDocument();
  });

  it("colors an excerpt as its file's language, with the language beside wrap", async () => {
    const SHOW = "type: git-show\npath: src/pay.py";
    const lines = [
      { n: 18, text: "def retry(order):" },
      { n: 19, text: "    return None" },
    ];
    page([{ source: SHOW, type: "git-show", command: "git show", facts: facts(), data: { path: "src/pay.py", at: "b2", lines } }], fence(SHOW));
    expect(screen.getByRole("button", { name: "Language: Python" })).toBeInTheDocument();
    await waitFor(() => expect(document.querySelector("figure .token.keyword")).toHaveTextContent("def"));
  });
});
