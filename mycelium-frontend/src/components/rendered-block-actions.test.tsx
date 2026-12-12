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
import { RENDER_KEY, STATE_KEY, frozenBlocksOf } from "@/lib/rendered-blocks";

const fence = (source: string) => "```mycelium-render\n" + source + "\n```";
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
  const source = "type: check\nfor: julia\ntext: Refunds over $50 go to support";

  it("lets its reader tick it, saving the tick at the version they read", async () => {
    page(fence(source));
    await userEvent.click(screen.getByRole("checkbox"));
    const [room, [item]] = api.createMemories.mock.calls[0];
    expect(room).toBe("checkout");
    expect(item).toMatchObject({ key: "context/review", base_version: 7, created_by: "julia" });
    expect(item.meta[STATE_KEY]).toEqual([{ source, checked: { by: "julia", at: expect.any(String), version: 7 } }]);
  });

  it("can't be ticked by anyone else", () => {
    page(fence("type: check\nfor: builder\ntext: Looks right"));
    expect(screen.getByRole("checkbox")).toBeDisabled();
    expect(screen.getByText("For @builder")).toBeInTheDocument();
  });

  it("shows who ticked it, and says so when the memory changed meanwhile", async () => {
    page(fence(source), { meta: { [STATE_KEY]: [{ source, checked: { by: "julia", at: "2026-12-12T09:00:00Z", version: 6 } }] } });
    expect(screen.getByRole("checkbox")).toBeChecked();
    expect(screen.getByText(/^Checked by @julia/)).toBeInTheDocument();
    api.createMemories.mockRejectedValueOnce(new ApiError("conflict", 409));
    await userEvent.click(screen.getByRole("checkbox"));
    expect(await screen.findByText("This memory changed while you read it. Reopen it and try again.")).toBeInTheDocument();
  });
});

describe("follow-up", () => {
  const source = "type: follow-up\nfor: builder\ntitle: Refund a charge that times out";

  it("files its task once, and records the task's key on the block", async () => {
    page(fence(source));
    await userEvent.click(screen.getByRole("button", { name: "File" }));
    expect(api.createTask).toHaveBeenCalledWith("checkout", { title: "Refund a charge that times out", handle: "julia", assignee: "builder" });
    const [, [item]] = api.createMemories.mock.calls[0];
    expect(item.base_version).toBe(7);
    expect(item.meta[STATE_KEY]).toEqual([{ source, filed: { key: "work/refund-a-timeout", by: "julia", at: expect.any(String) } }]);
  });

  it("links to the task once filed, with no File to press again", async () => {
    const onOpen = page(fence(source), { meta: { [STATE_KEY]: [{ source, filed: { key: "work/refund-a-timeout", by: "julia", at: "2026-12-12T09:00:00Z" } }] } });
    expect(screen.queryByRole("button", { name: "File" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "work/refund-a-timeout" }));
    expect(onOpen).toHaveBeenCalledWith("work/refund-a-timeout");
  });
});
