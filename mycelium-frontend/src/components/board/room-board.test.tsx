// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The board for people: what is waiting on you, the epics as paths, and what
// is up next, drawn from what the hub works out. No row actions.

import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithSWR } from "@/test/swr";
import { describe, expect, it, vi } from "vitest";
import type { BoardPart, BoardRead, ClosedPage, ClosedTask, WaitingRead } from "@/lib/api";

const ep = (id: string) => `urn:mycelium:episode:dependencies:${id}`;
const AN_HOUR_AGO = new Date(Date.now() - 60 * 60 * 1000).toISOString();
const HOURS_AGO = new Date(Date.now() - 5 * 60 * 60 * 1000).toISOString();

const part = (key: string, title: string, state: BoardPart["state"], more: Partial<BoardPart> = {}): BoardPart => ({
  key,
  title,
  state,
  episode: ep(key.split("/")[1]),
  waiting_on: [],
  parts: 0,
  parts_done: 0,
  ...more,
});

let board: BoardRead = { epics: [], tasks: [] };
let waiting: WaitingRead = { handle: "julia", items: [] };
// Each read of the closed list, answered from these pages by `before`.
let closedPages: Record<string, ClosedPage> = {};
const fetchClosedTasks = vi.fn(
  async (_room: string, opts: { q?: string; before?: string | null }) =>
    closedPages[`${opts.q ?? ""}|${opts.before ?? ""}`] ?? { tasks: [], more: false, total: 0 },
);

vi.mock("@/lib/api", () => ({
  logFetchError: () => () => undefined,
  fetchRoomBoard: vi.fn(async () => board),
  fetchWaiting: vi.fn(async () => waiting),
  fetchClosedTasks: (room: string, opts: { q?: string; before?: string | null }) => fetchClosedTasks(room, opts),
  fetchRoomAgents: vi.fn().mockResolvedValue([{ handle: "builder", adapter: "claude_code" }]),
  fetchRoomMembers: vi.fn().mockResolvedValue({ members: [], floors: [] }),
  fetchRoomPeople: vi.fn().mockResolvedValue({ people: [], agents: [], engines: [], others: [] }),
  createTask: vi.fn(),
  writeFields: vi.fn(),
}));
vi.mock("@/lib/stream-hub", () => ({ useRoomStream: vi.fn() }));
vi.mock("@/components/current-user", () => ({
  useCurrentUser: () => ({ principal: "julia" }),
  usePrincipal: () => "julia",
}));

const { RoomBoard } = await import("./room-board");

const ADVISORY = {
  ...part("work/strcase-advisory", "Clean up after SC-2026-0419", "working", { holder: "builder", parts: 4, parts_done: 1 }),
  lead: "builder",
  done: 1,
  total: 4,
  steps: [["work/rotate-ci-tokens"], ["work/pin", "work/npm-ci"], ["work/cooldown"]],
  path: [
    part("work/rotate-ci-tokens", "Rotate the CI tokens the nightly build had", "done", { holder: null }),
    part("work/pin", "Pin strcase-utils to 4.1.2", "working", {
      holder: "builder",
      latest: { sender: "reviewer", text: "Approved #504.", at: AN_HOUR_AGO },
    }),
    part("work/npm-ci", "Switch the nightly build to npm ci", "working", {
      holder: "builder",
      latest: { sender: "builder", text: "Opened #502.", at: AN_HOUR_AGO },
    }),
    part("work/cooldown", "Wait seven days on new versions", "waiting", {
      assignee: "julia",
      waiting_on: ["work/npm-ci"],
    }),
  ],
};

describe("<RoomBoard />", () => {
  it("draws what is waiting on you, the epics as paths, the running tasks and what is up next", async () => {
    board = {
      epics: [ADVISORY],
      tasks: [
        part("work/alerts", "Alert us when an advisory names a dependency", "working", {
          holder: "builder",
          latest: { sender: "builder", text: "Wired to on-call.", at: HOURS_AGO },
        }),
        part("work/old-token", "Retire the old publish token", "waiting", { waiting_on: ["work/strcase-advisory"] }),
      ],
    };
    waiting = {
      handle: "julia",
      items: [
        {
          kind: "ask",
          key: "work/pin",
          title: "Pin strcase-utils to 4.1.2",
          episode: ep("pin"),
          epic: "work/strcase-advisory",
          epic_title: "Clean up after SC-2026-0419",
          sender: "builder",
          text: "Take 4.1.5 now, or hold at 4.1.2 for seven days?",
          count: 1,
        },
      ],
    };
    const onOpenThread = vi.fn();
    const { container } = renderWithSWR(<RoomBoard roomName="dependencies" onOpenThread={onOpenThread} />);
    const row = (key: string) => container.querySelector<HTMLElement>(`[data-board-row="${key}"]`)!;

    // The line that says what's going on, before any of the rows.
    expect(
      await screen.findByText("1 thing needs you. 3 tasks are being worked on. 1 is up next."),
    ).toBeInTheDocument();

    const asks = await screen.findByRole("region", { name: "Waiting on you" });
    // The same shape as any row: the task as the title, the words that ask you as the line.
    expect(within(asks).getByText("Pin strcase-utils to 4.1.2")).toBeInTheDocument();
    expect(within(asks).getByText(/Take 4\.1\.5 now/)).toBeInTheDocument();
    expect(within(asks).getByText("Asks you")).toBeInTheDocument();
    // The row is what opens it: there is no button to press on it.
    expect(within(asks).queryByRole("button", { name: "Answer" })).not.toBeInTheDocument();
    await userEvent.click(within(asks).getByText(/Take 4\.1\.5 now/));
    expect(onOpenThread).toHaveBeenCalledWith(ep("pin"));

    const room = screen.getByRole("region", { name: "In this room" });
    // Progress said once, and the epic's line is the newest from its parts.
    expect(within(row("work/strcase-advisory")).getByText("1 of 4 done")).toBeInTheDocument();
    expect(within(row("work/strcase-advisory")).getByText("reviewer: Approved #504.")).toBeInTheDocument();
    expect(row("work/npm-ci").querySelector("[title]")?.getAttribute("title")).toBe(
      "Runs at the same time as Pin strcase-utils to 4.1.2",
    );
    // Parts in path order, numbered by step: two that run side by side share one.
    expect(within(row("work/pin")).getByText("2")).toBeInTheDocument();
    expect(within(row("work/npm-ci")).getByText("2")).toBeInTheDocument();
    expect(within(row("work/cooldown")).getByText("3")).toBeInTheDocument();
    // A running part says its latest line; yours says what it waits on.
    expect(within(row("work/pin")).getByText("reviewer: Approved #504.")).toBeInTheDocument();
    expect(within(row("work/pin")).getByText("Working")).toBeInTheDocument();
    expect(within(row("work/cooldown")).getByText("Starts after Switch the nightly build to npm ci")).toBeInTheDocument();
    expect(within(row("work/cooldown")).getByText("you")).toBeInTheDocument();
    // A lone task someone is on sits with the epics, and says when it went quiet.
    expect(within(room).getByText("Alert us when an advisory names a dependency")).toBeInTheDocument();
    expect(within(row("work/alerts")).getByText("quiet 5h")).toBeInTheDocument();

    const next = screen.getByRole("region", { name: "Up next" });
    expect(within(next).getByText("Retire the old publish token")).toBeInTheDocument();
    expect(within(next).getByText("Starts after Clean up after SC-2026-0419")).toBeInTheDocument();
    expect(within(next).getByText("nobody yet")).toBeInTheDocument();

    // A person's board moves no work: nothing to claim, release or resolve.
    for (const verb of [/claim/i, /release/i, /resolve/i]) {
      expect(screen.queryByRole("button", { name: verb })).not.toBeInTheDocument();
    }
  });

  it("opens a part's thread from its row, and moves between rows with j and k", async () => {
    board = { epics: [ADVISORY], tasks: [] };
    waiting = { handle: "julia", items: [] };
    const onOpenThread = vi.fn();
    const { container } = renderWithSWR(<RoomBoard roomName="dependencies" onOpenThread={onOpenThread} />);
    await userEvent.click(await screen.findByText("Pin strcase-utils to 4.1.2"));
    expect(onOpenThread).toHaveBeenCalledWith(ep("pin"));
    expect(screen.queryByRole("region", { name: "Waiting on you" })).not.toBeInTheDocument();

    await userEvent.keyboard("j");
    expect(document.activeElement).toBe(container.querySelector('[data-board-row="work/npm-ci"]'));
    await userEvent.keyboard("k");
    expect(document.activeElement).toBe(container.querySelector('[data-board-row="work/pin"]'));
  });

  it("skips drawing a row off screen, holding its 26px so the scrollbar stays put", async () => {
    board = { epics: [ADVISORY], tasks: [] };
    waiting = { handle: "julia", items: [] };
    const { container } = renderWithSWR(<RoomBoard roomName="dependencies" />);
    await screen.findByText("Pin strcase-utils to 4.1.2");
    const button = container.querySelector<HTMLElement>('[data-board-row="work/pin"]')!;
    expect(button).toHaveClass("h-[26px]");
    expect(button.closest("li")).toHaveClass("[content-visibility:auto]", "[contain-intrinsic-block-size:auto_26px]");
  });

  it("shows a task that's waiting on you there, and not again below", async () => {
    board = {
      epics: [],
      tasks: [part("work/alerts", "Alert us when an advisory names a dependency", "working", { holder: "julia" })],
    };
    waiting = {
      handle: "julia",
      items: [{ kind: "task", key: "work/alerts", title: "Alert us when an advisory names a dependency", episode: ep("alerts"), count: 1 }],
    };
    renderWithSWR(<RoomBoard roomName="dependencies" />);
    const asks = await screen.findByRole("region", { name: "Waiting on you" });
    expect(within(asks).getByText("Alert us when an advisory names a dependency")).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "In this room" })).not.toBeInTheDocument();
  });

  it("says plainly when nothing is going on", async () => {
    board = { epics: [], tasks: [] };
    waiting = { handle: "julia", items: [] };
    renderWithSWR(<RoomBoard roomName="dependencies" />);
    expect(await screen.findByText("Nothing is going on in this room yet")).toBeInTheDocument();
    expect(screen.getByText("Hand something off above, and an agent will pick it up.")).toBeInTheDocument();
  });
});

describe("the board's closed tasks", () => {
  const DAY = 24 * 60 * 60 * 1000;
  const closedTask = (slug: string, title: string, daysAgo: number, by = "builder"): ClosedTask => ({
    ...part(`work/${slug}`, title, "done", { holder: by }),
    closed_at: new Date(Date.now() - daysAgo * DAY).toISOString(),
    closed_by: by,
  });
  const CI_LOGS = closedTask("ci-logs", "Read the CI logs from Tuesday", 2);
  const HISTORY = closedTask("lockfile-history", "Check the lockfile history", 9, "reviewer");
  const MIRROR = closedTask("mirror", "Pick a package registry mirror", 75, "julia");

  const openClosed = async () => {
    board = { epics: [], tasks: [part("work/alerts", "Alert us when an advisory names a dependency", "working", { holder: "builder" })] };
    waiting = { handle: "julia", items: [] };
    const user = userEvent.setup();
    const onOpenThread = vi.fn();
    renderWithSWR(<RoomBoard roomName="dependencies" onOpenThread={onOpenThread} />);
    const header = await screen.findByRole("button", { name: /^Closed/ });
    expect(header).toHaveAttribute("aria-expanded", "false");
    await user.click(header);
    return { user, onOpenThread };
  };

  it("folds at the end with its count, and opens to them newest first, headed by when they closed", async () => {
    closedPages = { "|": { tasks: [CI_LOGS, HISTORY, MIRROR], more: false, total: 3 } };
    await openClosed();
    const section = screen.getByRole("region", { name: "Closed" });
    expect(within(section).getByRole("button", { name: /^Closed/ })).toHaveTextContent("Closed3");
    const text = section.textContent ?? "";
    const order = ["This week", "Read the CI logs", "Last week", "Check the lockfile history", "Pick a package registry mirror"];
    order.reduce((at, s) => {
      const next = text.indexOf(s);
      expect(next).toBeGreaterThan(at);
      return next;
    }, -1);
    // Who closed it, and when: "you" for your own.
    expect(within(section).getByRole("button", { name: /Pick a package registry mirror/ })).toHaveTextContent("you");
    expect(within(section).getByRole("button", { name: /Pick a package registry mirror/ })).toHaveTextContent("75d");
  });

  it("finds one closed weeks ago by its words, and opens its thread", async () => {
    closedPages = {
      "|": { tasks: [CI_LOGS, HISTORY], more: true, total: 3 },
      "mirror|": { tasks: [MIRROR], more: false, total: 1 },
    };
    const { user, onOpenThread } = await openClosed();
    await user.type(screen.getByRole("textbox", { name: "Find a closed task" }), "mirror");
    const row = await screen.findByRole("button", { name: /Pick a package registry mirror/ });
    expect(screen.queryByText("Read the CI logs from Tuesday")).not.toBeInTheDocument();
    await user.click(row);
    expect(onOpenThread).toHaveBeenCalledWith(ep("mirror"));
  });

  it("reads older ones a page at a time, from where the last page ended", async () => {
    closedPages = {
      "|": { tasks: [CI_LOGS, HISTORY], more: true, total: 3 },
      [`|${HISTORY.closed_at}`]: { tasks: [MIRROR], more: false, total: 3 },
    };
    const { user } = await openClosed();
    await user.click(await screen.findByRole("button", { name: "Show older" }));
    expect(await screen.findByText("Pick a package registry mirror")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Show older" })).not.toBeInTheDocument();
  });

  it("says when nothing matches", async () => {
    closedPages = { "|": { tasks: [CI_LOGS], more: false, total: 1 } };
    const { user } = await openClosed();
    await user.type(screen.getByRole("textbox", { name: "Find a closed task" }), "yarn");
    expect(await screen.findByText("No closed task matches “yarn”.")).toBeInTheDocument();
  });
});
