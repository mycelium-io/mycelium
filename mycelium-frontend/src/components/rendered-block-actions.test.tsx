// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The git types beyond the tree, and the two blocks a reader acts on: ticking a
// check and filing a follow-up each save a new version of the memory, at the
// version the reader saw.

import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const api = vi.hoisted(() => ({ writeFields: vi.fn(), createTask: vi.fn() }));
const refetch = vi.hoisted(() => vi.fn());
vi.mock("@/lib/api", async (importOriginal) => ({ ...(await importOriginal<object>()), ...api }));
vi.mock("@/components/current-user", () => ({ usePrincipal: () => "julia" }));
vi.mock("@/lib/room-data", async (importOriginal) => ({
  ...(await importOriginal<object>()),
  useRoomRevalidate: () => refetch,
  // @builder runs in a terminal, so its @ tag opens it; nobody else's does.
  useRoomRoster: () => ({ agents: [{ handle: "builder", adapter: "claude_code", runner: "studio-mini" }] }),
}));
vi.mock("@/components/agent-screen-window", () => ({
  AgentScreenWindow: ({ handle }: { handle: string }) => <div data-testid="window">{handle}</div>,
}));
vi.mock("@/components/agent-card", () => ({
  AgentCardHover: ({ children }: { children: React.ReactNode }) => <>{children}</>,
}));

import { AgentOpenerProvider } from "@/components/agent-opener";
import { MarkdownContent } from "@/components/markdown-content";
import { FrozenBlocks, type BlocksMemory } from "@/components/rendered-block";
import { ApiError } from "@/lib/api";
import { RENDER_KEY, STATE_KEY, frozenBlocksOf } from "@/lib/rendered-blocks";

const fence = (source: string) => "```mycelium-render\n" + source + "\n```";
const facts = { head: "b2c3d4e5f6", branch: "fix/x", dirty: false, exit_code: null, at: "2026-12-12T09:00:00Z", handle: "builder" };

function page(body: string, { entries = [] as unknown[], meta = {} as Record<string, unknown>, onOpen = vi.fn() } = {}) {
  const memory: BlocksMemory = { key: "context/review", value: body, version: 7, meta: { ...meta, [RENDER_KEY]: entries } };
  render(
    <AgentOpenerProvider roomName="dependencies">
      <FrozenBlocks blocks={frozenBlocksOf(memory.meta)} room="dependencies" memory={memory} onOpen={onOpen}>
        <MarkdownContent links={null}>{body}</MarkdownContent>
      </FrozenBlocks>
    </AgentOpenerProvider>,
  );
  return onOpen;
}

beforeEach(() => {
  api.writeFields.mockReset().mockResolvedValue({ key: "context/review", fields: {}, version: 8 });
  refetch.mockReset();
  api.createTask.mockReset().mockResolvedValue({ key: "work/pin-strcase-utils", version: 1 });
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
              { path: "export.ts", status: "modified", added: 1, deleted: 1, hunks: [{ header: "@@ -41 +41 @@", lines: [{ kind: "del", old: 41, new: null, text: "const version = latest();" }, { kind: "add", old: null, new: 41, text: "const version = pinned(lock);" }] }] },
              { path: "logo.png", status: "modified", added: null, deleted: null, hunks: [] },
            ],
          },
        },
      ],
    });
    // A line's text, whole: once colored, it's split into its language's spans.
    const line = (text: string) => (_: string, el: Element | null) => el?.tagName === "SPAN" && el.textContent === text;
    expect(screen.queryByText(line("const version = pinned(lock);"))).toBeNull();
    expect(screen.getByText("binary")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /export\.ts/ }));
    expect(screen.getByText(line("const version = pinned(lock);")).parentElement).toHaveClass("text-green");
    expect(screen.getByText(line("const version = latest();")).parentElement).toHaveClass("text-red");
  });

  it("shows an excerpt with its real line numbers", () => {
    const source = "type: git-show\nat: b2\npath: keys.ts\nlines: 12-13";
    page(fence(source), {
      entries: [{ source, type: "git-show", command: "git show b2:keys.ts", facts, data: { path: "keys.ts", at: "b2c3d4e5f6", lines: [{ n: 12, text: "export function key() {" }, { n: 13, text: "}" }] } }],
    });
    const line = screen.getByText("export function key() {").parentElement!;
    expect(within(line).getByText("12")).toBeInTheDocument();
    // Labeled by its path alone; the commit it was shown at is in the details.
    expect(screen.getByText("keys.ts")).toBeInTheDocument();
    expect(screen.queryByText(/b2c3d4e/)).toBeNull();
  });

  it("wraps an excerpt's long line beside its one number, and keeps it whole on a click", async () => {
    const long = "export const KEY = " + "x".repeat(300) + ";";
    const source = "type: git-show\nat: b2\npath: keys.ts\nlines: 12";
    page(fence(source), {
      entries: [{ source, type: "git-show", command: "git show b2:keys.ts", facts, data: { path: "keys.ts", at: "b2c3d4e5f6", lines: [{ n: 12, text: long }] } }],
    });
    const text = screen.getByText(long);
    const row = text.parentElement!;
    // The number stays in its own gutter, so the text's continuation has none.
    expect(within(row).getByText("12")).not.toBe(text);
    expect(row.children).toHaveLength(2);
    expect(text).toHaveClass("whitespace-pre-wrap");
    await userEvent.click(screen.getByRole("button", { name: "Wrap long lines" }));
    expect(text).not.toHaveClass("whitespace-pre-wrap");
    expect(row).toHaveClass("whitespace-pre", "min-w-max");
  });

  it("labels a log with its range, from the fence", () => {
    const source = "type: git-log\nrange: 3f9a2c1..8be41d0";
    page(fence(source), {
      entries: [{ source, type: "git-log", command: "git log --format=%H 3f9a2c1..8be41d0", facts, data: { commits: [{ sha: "8be41d0c7a2f", subject: "Pin strcase-utils to 4.1.2", author: "M", handle: null }] } }],
    });
    expect(screen.getByText("3f9a2c1..8be41d0")).toBeInTheDocument();
    expect(screen.queryByText(/git log/)).toBeNull();
  });

  it("lists commits by short SHA, with the handle from the trailer when there is one", async () => {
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
              { sha: "8be41d0c7a2f", subject: "Pin strcase-utils to 4.1.2", author: "Beth Mercer", handle: "builder" },
              { sha: "9d04b3f2e8a1", subject: "Drop the banner", author: "Carol Dunn", handle: null },
            ],
          },
        },
      ],
    });
    // A SHA goes nowhere, so it's plain, not the accent links are drawn in.
    expect(screen.getByText("8be41d0")).not.toHaveClass("text-accent");
    // A commit's agent opens, as an @ tag does anywhere in the room; an author
    // with no handle is plain text.
    await userEvent.click(screen.getByRole("button", { name: "Open @builder" }));
    expect(screen.getByTestId("window")).toHaveTextContent("builder");
    expect(screen.getByText("Carol Dunn").tagName).not.toBe("BUTTON");
  });
});

/** What a tick or a File wrote through `/fields`. */
const written = () => {
  const [room, body] = api.writeFields.mock.calls[0];
  return { room, body, states: body.fields[STATE_KEY] };
};

describe("check", () => {
  const source = "type: check\nfor: julia\ntext: The lockfile pins strcase-utils to 4.1.2";

  it("lets its reader tick it, saving only the readers' state at the version they read", async () => {
    page(fence(source));
    expect(screen.getByText("The lockfile pins strcase-utils to 4.1.2")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox"));
    const { room, body, states } = written();
    expect(room).toBe("dependencies");
    expect(body).toMatchObject({ key: "context/review", handle: "julia", base_version: 7 });
    expect(Object.keys(body.fields)).toEqual([STATE_KEY]);
    expect(states).toEqual([{ source, checked: { by: "julia", at: expect.any(String), version: 7 } }]);
  });

  it("takes its text from the lines after for:, too", () => {
    page(fence("type: check\nfor: julia\nThe detour notice reads right on a phone."));
    expect(screen.getByText("The detour notice reads right on a phone.")).toBeInTheDocument();
  });

  it("can't be ticked by anyone else, and its agent's @ tag opens the agent", async () => {
    page(fence("type: check\nfor: builder\ntext: Looks right"));
    expect(screen.getByRole("checkbox")).toBeDisabled();
    await userEvent.click(screen.getByRole("button", { name: "Open @builder" }));
    expect(screen.getByTestId("window")).toHaveTextContent("builder");
  });

  it("leaves an @ tag plain when there's nothing to open", () => {
    // @operator isn't an agent with a terminal in this room.
    page(fence("type: check\nfor: operator\ntext: Looks right"));
    expect(screen.queryByRole("button", { name: "Open @operator" })).toBeNull();
    expect(screen.getByText("For @operator")).toBeInTheDocument();
  });

  it("shows who ticked it, and unticking takes the tick away", async () => {
    page(fence(source), { meta: { [STATE_KEY]: [{ source, checked: { by: "julia", at: "2026-12-12T09:00:00Z", version: 6 } }] } });
    expect(screen.getByRole("checkbox")).toBeChecked();
    expect(screen.getByText(/^Checked by @julia/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox"));
    expect(written().states).toEqual([]);
  });

  it("fetches the memory's new version when it changed while it was read, and asks for another look", async () => {
    page(fence(source));
    api.writeFields.mockRejectedValueOnce(new ApiError("conflict", 409));
    await userEvent.click(screen.getByRole("checkbox"));
    expect(await screen.findByText("This memory changed while you read it. Read it again, then tick it.")).toBeInTheDocument();
    expect(refetch).toHaveBeenCalled();
  });
});

describe("follow-up", () => {
  const source = "type: follow-up\nfor: builder\ntitle: Pin strcase-utils to 4.1.2\nThe test at lockfile.test.ts:142 shows it.";

  it("files its task once, with its description, and records the task's key on the block", async () => {
    page(fence(source));
    expect(screen.getByText("The test at lockfile.test.ts:142 shows it.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "File" }));
    expect(api.createTask).toHaveBeenCalledWith("dependencies", {
      title: "Pin strcase-utils to 4.1.2",
      handle: "julia",
      content: "The test at lockfile.test.ts:142 shows it.",
      assignee: "builder",
    });
    const { body, states } = written();
    expect(body.base_version).toBe(7);
    expect(states).toEqual([{ source, filed: { key: "work/pin-strcase-utils", by: "julia", at: expect.any(String) } }]);
  });

  it("says where the task is when the block can't be marked, and marks it again without filing twice", async () => {
    page(fence(source));
    api.writeFields.mockRejectedValueOnce(new ApiError("conflict", 409));
    await userEvent.click(screen.getByRole("button", { name: "File" }));
    expect(await screen.findByText(/It isn.t marked on this block yet\./)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "work/pin-strcase-utils" })).toBeInTheDocument();
    // The block fetched the new version, and says the way on is right here.
    expect(screen.getByText("This memory changed while you read it. Press Mark as filed to mark it now.")).toBeInTheDocument();
    expect(refetch).toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Mark as filed" }));
    expect(api.createTask).toHaveBeenCalledTimes(1);
    expect(api.writeFields).toHaveBeenCalledTimes(2);
    expect(api.writeFields.mock.calls[1][1].fields[STATE_KEY]).toEqual([
      { source, filed: { key: "work/pin-strcase-utils", by: "julia", at: expect.any(String) } },
    ]);
  });

  it("links to the task once filed, with no File to press again", async () => {
    const onOpen = page(fence(source), {
      meta: { [STATE_KEY]: [{ source, filed: { key: "work/pin-strcase-utils", by: "julia", at: "2026-12-12T09:00:00Z" } }] },
    });
    expect(screen.queryByRole("button", { name: "File" })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "work/pin-strcase-utils" }));
    expect(onOpen).toHaveBeenCalledWith("work/pin-strcase-utils");
  });
});
