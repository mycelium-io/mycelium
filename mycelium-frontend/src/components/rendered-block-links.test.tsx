// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MarkdownContent } from "@/components/markdown-content";
import { FrozenBlocks } from "@/components/rendered-block";
import { RENDER_KEY, frozenBlocksOf } from "@/lib/rendered-blocks";

const HEAD = "d9bc9671e2b04c55a0f3c1f5e8a9b7d6c4e3f2a1";
const GH = "https://github.com/acme/storefront";
const facts = (repo: string | null) => ({ head: HEAD, branch: "fix/x", dirty: false, exit_code: null, at: "2026-12-12T09:00:00Z", handle: "builder", repo });
const fence = (source: string) => "```mycelium-render\n" + source + "\n```";

function page(source: string, type: string, data: unknown, repo: string | null = "acme/storefront") {
  render(
    <FrozenBlocks blocks={frozenBlocksOf({ [RENDER_KEY]: [{ source, type, command: "git", facts: facts(repo), data }] })}>
      <MarkdownContent links={null}>{fence(source)}</MarkdownContent>
    </FrozenBlocks>,
  );
}

const LOG = "type: git-log\nrange: 904c6c1..d9bc967";
const LOG_DATA = {
  commits: [{ sha: HEAD, subject: "Keep the idempotency key on retry", author: "Sam", handle: null, at: "2026-12-12T08:00:00Z" }],
  total: 1,
};

describe("a block's GitHub links", () => {
  it("opens a log's commits and its range on GitHub", () => {
    page(LOG, "git-log", LOG_DATA);
    expect(screen.getByRole("link", { name: "d9bc967" })).toHaveAttribute("href", `${GH}/commit/${HEAD}`);
    expect(screen.getByRole("link", { name: "904c6c1..d9bc967" })).toHaveAttribute("href", `${GH}/compare/904c6c1...d9bc967`);
    expect(screen.getByRole("link", { name: "d9bc967" })).toHaveAttribute("target", "_blank");
  });

  it("opens an excerpt's file at its first line", () => {
    page("type: git-show\npath: src/pay.ts", "git-show", {
      path: "src/pay.ts",
      at: HEAD,
      lines: [{ n: 12, text: "const key = idem();" }],
    });
    expect(screen.getByRole("link", { name: "src/pay.ts" })).toHaveAttribute("href", `${GH}/blob/${HEAD}/src/pay.ts#L12`);
  });

  it("opens a tree's files, but not one the change deleted", () => {
    page("type: git-tree\nrange: a..b", "git-tree", {
      files: [
        { path: "src/pay.ts", status: "modified", added: 2, deleted: 1 },
        { path: "src/old.ts", status: "deleted", added: 0, deleted: 9 },
      ],
    });
    expect(screen.getByRole("link", { name: "pay.ts" })).toHaveAttribute("href", `${GH}/blob/${HEAD}/src/pay.ts`);
    expect(screen.queryByRole("link", { name: "old.ts" })).not.toBeInTheDocument();
    expect(screen.getByText("old.ts")).toBeInTheDocument();
  });

  it("gives a diff's file a link beside the row that opens its lines", () => {
    page("type: git-diff\nrange: a..b", "git-diff", {
      files: [{ path: "docs/a b.md", status: "modified", added: 1, deleted: 0, hunks: [] }],
    });
    expect(screen.getByRole("link", { name: "docs/a b.md on GitHub" })).toHaveAttribute("href", `${GH}/blob/${HEAD}/docs/a%20b.md`);
    expect(screen.getByRole("button", { name: /docs\/a b\.md/ })).toBeInTheDocument();
  });

  it("links nothing when the block has no repository", () => {
    page(LOG, "git-log", LOG_DATA, null);
    expect(screen.queryByRole("link")).not.toBeInTheDocument();
    expect(screen.getByText("d9bc967")).toBeInTheDocument();
    expect(screen.getByText("904c6c1..d9bc967")).toBeInTheDocument();
  });
});
