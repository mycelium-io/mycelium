// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The git types beyond the tree, and the two blocks a reader acts on: ticking a
// check and filing a follow-up each save a new version of the memory, at the
// version the reader saw.

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ createMemories: vi.fn(), createTask: vi.fn() }));
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));
vi.mock("@/components/current-user", () => ({ usePrincipal: () => "julia" }));
vi.mock("@/lib/room-data", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  useRoomRevalidate: () => () => {},
}));

import { MarkdownContent } from "@/components/markdown-content";
import { FrozenBlocks, type BlocksMemory } from "@/components/rendered-block";
import { ApiError } from "@/lib/api";
import { ACTIONS_KEY, RENDER_KEY, frozenBlocksOf } from "@/lib/rendered-blocks";

const fence = (source: string, lang = "mycelium-render") => "```" + lang + "\n" + source + "\n```";
const facts = { head: "b2c3d4e5f6", branch: "fix/x", dirty: false, exit_code: null, at: "2026-12-12T09:00:00Z", handle: "builder" };

function page(body: string, { entries = [] as unknown[], meta = {} as Record<string, unknown>, onOpen = vi.fn() } = {}) {
  const memory: BlocksMemory = { key: "context/review", value: body, version: 7, meta: { ...meta, [RENDER_KEY]: entries } };
  render(
    <FrozenBlocks blocks={frozenBlocksOf(memory.meta)} room="checkout" memory={memory} onOpen={onOpen}>
      <MarkdownContent links={null}>{body}</MarkdownContent>
    </FrozenBlocks>,
  );
  return onOpen;
}

beforeEach(() => {
  api.createMemories.mockReset().mockResolvedValue([]);
  api.createTask.mockReset().mockResolvedValue({ key: "work/refund-a-timeout", version: 1 });
});

describe("git-diff, git-show and git-log", () => {
  it("folds a diff to a row per file, and opens one to its lines", async () => {
    const source = "type: git-diff\nrange: a..b";
    page(fence(source), {
      entries: [
        {
          source,
          type: "git-diff",
          command: "git diff a..b",
          facts,
          data: {
            files: [
              { path: "charge.ts", status: "modified", added: 1, deleted: 1, hunks: [{ header: "@@ -41 +41 @@", lines: [{ kind: "del", old: 41, new: null, text: "const key = uuid();" }, { kind: "add", old: null, new: 41, text: "const key = keyOf(order);" }] }] },
              { path: "logo.png", status: "modified", added: null, deleted: null, hunks: [] },
            ],
          },
        },
      ],
    });
    expect(screen.queryByText("const key = keyOf(order);")).toBeNull();
    expect(screen.getByText("binary")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /charge\.ts/ }));
    expect(screen.getByText("const key = keyOf(order);").parentElement).toHaveClass("text-green");
    expect(screen.getByText("const key = uuid();").parentElement).toHaveClass("text-red");
  });

  it("shows an excerpt with its real line numbers", () => {
    const source = "type: git-show\nat: b2\npath: keys.ts\nlines: 12-13";
    page(fence(source), {
      entries: [{ source, type: "git-show", command: "git show b2:keys.ts", facts, data: { path: "keys.ts", at: "b2c3d4e5f6", lines: [{ n: 12, text: "export function key() {" }, { n: 13, text: "}" }] } }],
    });
    const line = screen.getByText("export function key() {").parentElement!;
    expect(within(line).getByText("12")).toBeInTheDocument();
    expect(screen.getByText(/at b2c3d4e/)).toBeInTheDocument();
  });

  it("lists commits by short SHA, with the handle from the trailer when there is one", () => {
    const source = "type: git-log\nrange: a..b";
    page(fence(source), {
      entries: [
        {
          source,
          type: "git-log",
          command: "git log a..b",
          facts,
          data: {
            commits: [
              { sha: "8be41d0c7a2f", subject: "Refund once", author: "Morgan Reyes", handle: "builder" },
              { sha: "9d04b3f2e8a1", subject: "Drop the banner", author: "Ada Lindqvist", handle: null },
            ],
          },
        },
      ],
    });
    expect(screen.getByText("8be41d0")).toBeInTheDocument();
    expect(screen.getByText("@builder")).toBeInTheDocument();
    expect(screen.getByText("Ada Lindqvist")).toBeInTheDocument();
  });
});

describe("check", () => {
  const source = "for: julia\nRefunds over $50 go to support";
  const check = (s: string) => fence(s, "mycelium-check");

  it("lets its reader tick it, saving the tick at the version they read", async () => {
    page(check(source));
    expect(screen.getByText("Refunds over $50 go to support")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox"));
    const [room, [item]] = api.createMemories.mock.calls[0];
    expect(room).toBe("checkout");
    expect(item).toMatchObject({ key: "context/review", base_version: 7, created_by: "julia" });
    expect(item.meta[ACTIONS_KEY]).toEqual([{ source, kind: "check", by: "julia", at: expect.any(String) }]);
  });

  it("can't be ticked by anyone else", () => {
    page(check("for: builder\nLooks right"));
    expect(screen.getByRole("checkbox")).toBeDisabled();
    expect(screen.getByText("For @builder")).toBeInTheDocument();
  });

  it("shows who ticked it, and unticking takes the tick away", async () => {
    page(check(source), { meta: { [ACTIONS_KEY]: [{ source, kind: "check", by: "julia", at: "2026-12-12T09:00:00Z" }] } });
    expect(screen.getByRole("checkbox")).toBeChecked();
    expect(screen.getByText(/^Checked by @julia/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox"));
    expect(api.createMemories.mock.calls[0][1][0].meta[ACTIONS_KEY]).toEqual([]);
  });

  it("says so when the memory changed while it was read", async () => {
    page(check(source));
    api.createMemories.mockRejectedValueOnce(new ApiError("conflict", 409));
    await userEvent.click(screen.getByRole("checkbox"));
    expect(await screen.findByText("This memory changed while you read it. Reopen it and try again.")).toBeInTheDocument();
  });
});

describe("follow-up", () => {
  const source = "for: builder\ntitle: Refund a charge that times out\nThe test at refunds.test.ts:142 shows it.";
  const followUp = (s: string) => fence(s, "mycelium-follow-up");

  it("files its task once, with its description, and records the task's key on the block", async () => {
    page(followUp(source));
    expect(screen.getByText("The test at refunds.test.ts:142 shows it.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "File" }));
    expect(api.createTask).toHaveBeenCalledWith("checkout", {
      title: "Refund a charge that times out",
      handle: "julia",
      content: "The test at refunds.test.ts:142 shows it.",
      assignee: "builder",
    });
    const [, [item]] = api.createMemories.mock.calls[0];
    expect(item.base_version).toBe(7);
    expect(item.meta[ACTIONS_KEY]).toEqual([
      { source, kind: "follow-up", by: "julia", at: expect.any(String), task: "work/refund-a-timeout" },
    ]);
  });

  it("links to the task once filed, with no File to press again", async () => {
    const onOpen = page(followUp(source), {
      meta: { [ACTIONS_KEY]: [{ source, kind: "follow-up", by: "julia", at: "2026-12-12T09:00:00Z", task: "work/refund-a-timeout" }] },
    });
    expect(screen.queryByRole("button", { name: "File" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "work/refund-a-timeout" }));
    expect(onOpen).toHaveBeenCalledWith("work/refund-a-timeout");
  });
});
