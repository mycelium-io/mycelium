// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// What the room's own bookkeeping does to the conversation.
//
// A task being worked writes memory, pings its thread and moves on the board,
// and none of that is something anybody said. These cases verify the split:
// churn goes to the rail, transitions worth narrating stay in the feed, and
// the roster's own writes appear in neither.

import { act } from "react";
import { screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithSWR } from "@/test/swr";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEventSource } from "@/test/fake-event-source";
import { resetStreamHub } from "@/lib/stream-hub";
import {
  fetchWireHistory,
  fetchMessages,
  fetchMemorySummaries,
  fetchRoomMembers,
  fetchRoomSettings,
  type RoomSetting,
} from "@/lib/api";

vi.mock("@/lib/api", () => ({
  fetchRoomMembers: vi.fn().mockResolvedValue({ members: [], floors: [] }),
  fetchMessages: vi.fn().mockResolvedValue({ messages: [] }),
  fetchUsers: vi.fn().mockResolvedValue([]),
  fetchWireHistory: vi.fn().mockResolvedValue([]),
  fetchVerifierFlags: vi.fn().mockResolvedValue([]),
  fetchRoomStatus: vi.fn().mockResolvedValue({ refs: [], rows: {} }),
  fetchMemorySummaries: vi.fn().mockResolvedValue([]),
  fetchRoomAgents: vi.fn().mockResolvedValue([]),
  fetchRoomSettings: vi.fn().mockResolvedValue([]),
  logFetchError: () => () => undefined,
}));

import { EventStream } from "@/components/event-stream";

const ROOM = "atlas";
const LIVE = "urn:mycelium:episode:atlas:live";
const THREAD = "urn:mycelium:episode:atlas:t3aa11bb";
const TASK = "work/flip-reads-behind-a-flag";
const TITLE = "flip reads behind a flag";
const OTHER_TASK = "work/retire-the-legacy-store";
const OTHER_TITLE = "48h soak, then retire the legacy store";
const T0 = Date.parse("2026-08-26T10:00:00.000Z");
const at = (offsetMs = 0) => new Date(T0 + offsetMs).toISOString();

const row = (key: string, title: string, episode: string | null) => ({
  key,
  title,
  version: 3,
  created_by: "conductor",
  updated_at: at(),
  ...(episode ? { episode } : {}),
});

function notice(subkind: string, by: string, offsetMs = 0, key = TASK, title = TITLE) {
  return {
    id: `notice-${subkind}-${key}`,
    message_type: "envelope_exchange",
    sender_handle: "system",
    created_at: at(offsetMs),
    episode: LIVE,
    content: JSON.stringify({
      envelope: {
        payload: {
          type: "notice",
          data: { subkind, key, title, episode: THREAD, by, kind: "action" },
        },
      },
    }),
  };
}

function knowledge(version: number, updatedBy: string, offsetMs = 0, key = TASK) {
  return {
    id: `knowledge-${key}-${version}`,
    message_type: "envelope_knowledge",
    sender_handle: "system",
    created_at: at(offsetMs),
    episode: LIVE,
    content: JSON.stringify({
      content: `memory updated → ${key}`,
      envelope: { payload: { type: "extraction", data: { key, updated_by: updatedBy, version } } },
    }),
  };
}

function ping(sender: string, message: string, offsetMs = 0) {
  return {
    id: `ping-${message}`,
    message_type: "envelope_exchange",
    sender_handle: "system",
    created_at: at(offsetMs),
    episode: LIVE,
    content: JSON.stringify({
      envelope: { payload: { type: "ping", data: { episode: THREAD, sender, message } } },
    }),
  };
}

function said(text: string, sender = "operator", offsetMs = 0) {
  return {
    id: `said-${text.length}`,
    message_type: "envelope_exchange",
    sender_handle: sender,
    created_at: at(offsetMs),
    episode: LIVE,
    content: JSON.stringify({ content: text, envelope: { payload: { type: "message", data: {} } } }),
  };
}

/** The rail, as a scope to query inside. */
const rail = () => screen.getByText("Recently updated").closest("div")!.parentElement!;

describe("<EventStream /> and the room's own bookkeeping", () => {
  beforeEach(() => {
    resetStreamHub();
    FakeEventSource.reset();
    vi.stubGlobal("EventSource", FakeEventSource);
    vi.mocked(fetchMessages).mockResolvedValue({ messages: [] });
    vi.mocked(fetchWireHistory).mockResolvedValue([]);
    vi.mocked(fetchRoomSettings).mockResolvedValue([]);
    vi.mocked(fetchMemorySummaries).mockResolvedValue([
      row(TASK, TITLE, THREAD),
      row(OTHER_TASK, OTHER_TITLE, null),
    ]);
  });

  async function stream(frames: Record<string, unknown>[], activity = true) {
    renderWithSWR(<EventStream roomName={ROOM} onOpenThread={vi.fn()} activity={activity} />);
    await act(async () => {});
    const es = FakeEventSource.latest();
    await act(async () => {
      es.open();
      for (const frame of frames) es.emit(frame);
    });
  }

  it("gathers a task's whole run into one rail entry, not a line each", async () => {
    await stream([
      knowledge(1, "claude-web"),
      ping("growth", "m-1", 500),
      notice("claimed", "growth", 900),
      knowledge(2, "growth", 1400),
      ping("risk", "m-2", 1900),
    ]);

    expect(await screen.findByRole("button", { name: `Show 5 updates to ${TITLE}` })).toBeInTheDocument();
    // The row names who moved it last, the one to ask; everyone is in its history.
    expect(screen.getByText("@risk")).toBeInTheDocument();
  });

  it("leaves the recent work out when asked, as zen mode does", async () => {
    await stream([knowledge(1, "claude-web"), notice("claimed", "growth", 900)], false);
    expect(screen.queryByRole("button", { name: new RegExp(`updates to ${TITLE}`) })).toBeNull();
    expect(screen.queryByText("Recently updated")).toBeNull();
  });

  it("opens a row to the individual updates, each with its own time", async () => {
    // The count is a way in, not a dead end: a row that says "4 updates" and
    // cannot say which four leaves the reader where they started.
    await stream([
      notice("filed", "conductor"),
      knowledge(1, "claude-web", 60_000),
      ping("growth", "m-1", 120_000),
      notice("resolved", "growth", 180_000),
    ]);

    await userEvent.click(
      await screen.findByRole("button", { name: `Show 4 updates to ${TITLE}` }),
    );

    // Created, worked, resolved — in order, on the row the work happened on.
    const rows = within(rail()).getAllByRole("listitem");
    const opened = rows.map(r => r.textContent);
    expect(opened.join("\n")).toMatch(/New task[\s\S]*Knowledge[\s\S]*Activity[\s\S]*Resolved/);
    // Each update carries its own time (its age, with the clock on hover), so
    // "when" is answerable per line rather than only for the run as a whole.
    expect(within(rail()).getAllByTitle("10:00")).not.toHaveLength(0);
    expect(within(rail()).getAllByTitle("10:02")).not.toHaveLength(0);
  });

  it("keeps every one of those out of the conversation", async () => {
    await stream([
      knowledge(1, "claude-web"),
      ping("growth", "m-1", 500),
      notice("claimed", "growth", 900),
      said("so where did we land on the flag?", "operator", 1200),
    ]);

    // The one thing anybody said is the one thing in the feed.
    expect(await screen.findByText("so where did we land on the flag?")).toBeInTheDocument();
    expect(screen.queryByText("Knowledge")).not.toBeInTheDocument();
    expect(screen.queryByText("Activity")).not.toBeInTheDocument();
    // The claim is the state the row stands in, said on the rail and only there.
    expect(screen.getAllByText("Claimed")).toHaveLength(1);
    expect(within(rail()).getByText("Claimed")).toBeInTheDocument();
  });

  it("says a task's arrival and finish in the chat, and leaves who picked it up to its row", async () => {
    // A task filed and a task finished are the room's news, so the chat says
    // them where people are reading. Who claimed it is on its rail row, which
    // still reads created → worked → resolved in one place.
    await stream([
      notice("filed", "conductor"),
      notice("claimed", "growth", 200),
      said("taking this one", "growth", 400),
      notice("resolved", "growth", 800),
    ]);

    expect(await screen.findByText("taking this one")).toBeInTheDocument();
    expect(screen.getByText("New task")).toBeInTheDocument();
    expect(screen.getByText("Resolved")).toBeInTheDocument();
    expect(screen.queryByText("Claimed")).not.toBeInTheDocument();
    expect(
      screen.getByRole("button", { name: `Show 3 updates to ${TITLE}` }),
    ).toBeInTheDocument();
  });

  it("keeps the floor moving and a lease running out on the rail, out of the chat", async () => {
    // A flow moves the floor on every step and a lease drains by the clock;
    // neither is news for the people reading the chat.
    await stream([
      notice("floor", "conductor"),
      notice("expired", "growth", 100),
      said("still on it", "growth", 400),
    ]);

    expect(await screen.findByText("still on it")).toBeInTheDocument();
    const outsideRail = (text: string) => screen.queryAllByText(text).filter((el) => !rail().contains(el));
    expect(outsideRail("Floor")).toHaveLength(0);
    expect(outsideRail("Expired")).toHaveLength(0);
  });

  it("doesn't let a ping it can't quote split one sender's messages", async () => {
    await stream([
      said("first thought", "operator", 0),
      ping("operator", "not-loaded", 100),
      said("and a second one", "operator", 200),
    ]);

    expect(await screen.findByText("and a second one")).toBeInTheDocument();
    expect(screen.getAllByText("operator")).toHaveLength(1);
  });

  // Two messages in a task's thread, both loaded, and a third that isn't.
  const threadSaid = (id: string, offset: number, content: string) => ({
    id,
    message_type: "broadcast",
    sender_handle: "growth",
    created_at: at(offset),
    episode: THREAD,
    content,
  });
  const threadBurst = async (setting: string | null) => {
    vi.mocked(fetchRoomSettings).mockResolvedValue(
      setting ? [{ id: "chat-events", value: { "thread-message": setting } } as RoomSetting] : [],
    );
    vi.mocked(fetchMessages).mockResolvedValue({
      messages: [
        threadSaid("m0", 50, "Flag is behind a config key."),
        threadSaid("m1", 100, "PR #512 is up: flag flipped for 5% of reads.\n\nDetails below."),
      ],
    });
    await stream([ping("growth", "m0", 50), ping("growth", "m1", 100), ping("growth", "unloaded", 900)]);
  };

  it("quotes the first line of each thread message by default", async () => {
    // A thread moving reaches the room as who, where and the first line they
    // wrote, so the headline is visible without opening the task; the rest of
    // the message stays inside. A message not loaded yet draws nothing.
    await threadBurst(null);

    expect(await screen.findByText("PR #512 is up: flag flipped for 5% of reads.")).toBeInTheDocument();
    expect(screen.getByText("Flag is behind a config key.")).toBeInTheDocument();
    expect(screen.queryByText(/· \d+ messages/)).not.toBeInTheDocument();
    expect(screen.queryByText("Details below.")).not.toBeInTheDocument();
  });

  it("folds a burst from one thread into one line when the room picked latest", async () => {
    await threadBurst("latest");

    expect(await screen.findByText("PR #512 is up: flag flipped for 5% of reads.")).toBeInTheDocument();
    expect(screen.getByText("· 3 messages")).toBeInTheDocument();
    expect(screen.queryByText("Flag is behind a config key.")).not.toBeInTheDocument();
  });

  it("leaves a thread's messages to the rail when the room turned them off", async () => {
    await threadBurst("off");
    await screen.findAllByRole("button", { name: /^Open task / });

    expect(screen.queryByText("PR #512 is up: flag flipped for 5% of reads.")).not.toBeInTheDocument();
    expect(screen.queryByText("Flag is behind a config key.")).not.toBeInTheDocument();
  });

  it("puts a stalled task first, where three rows stand open", async () => {
    // The rail shows three at a time, so date order would let the one row that
    // is asking for a human sit behind "N more".
    const keys = ["a", "b", "c", "d"];
    vi.mocked(fetchMemorySummaries).mockResolvedValue([
      ...keys.map(k => row(`work/${k}`, `task ${k}`, null)),
      row(TASK, TITLE, THREAD),
    ]);
    await stream([
      notice("blocked", "growth", 0, TASK, TITLE),
      ...keys.map((k, i) => knowledge(1, "claude-web", (i + 1) * 100, `work/${k}`)),
    ]);

    const rows = within(rail()).getAllByRole("button", { name: /^Open task / });
    expect(rows[0]).toHaveAccessibleName(new RegExp(TITLE));
  });

  it("leaves an agent's own manifest write out of both surfaces", async () => {
    // Seven agents joining is otherwise seven lines saying somebody arrived,
    // and the Members rail already says it.
    await stream([
      knowledge(1, "claude-web", 0, "agents/task-886"),
      said("morning", "operator", 400),
    ]);

    expect(await screen.findByText("morning")).toBeInTheDocument();
    expect(screen.queryByText("Recently updated")).not.toBeInTheDocument();
    expect(screen.queryByText(/agents\/task-886/)).not.toBeInTheDocument();
  });

  // A memory saved for the first time, as the hub records it: no version it
  // was made over.
  const saved = (key: string, body: string, baseVersion: number | null, offsetMs: number) => ({
    id: `saved-${key}-${offsetMs}`,
    message_type: "envelope_knowledge",
    sender_handle: "system",
    created_at: at(offsetMs),
    episode: LIVE,
    content: JSON.stringify({
      content: `memory updated → ${key}`,
      envelope: {
        payload: {
          type: "extraction",
          data: { key, updated_by: "builder", version: baseVersion === null ? 1 : baseVersion + 1, base_version: baseVersion, content: body },
        },
      },
    }),
  });

  it("says a new memory in the chat by its title, and leaves its new versions to the rail", async () => {
    await stream([
      saved("reviews/sunday-trips", "# Sunday trips review\n\nSunday service is back in the feed.", null, 0),
      saved("reviews/sunday-trips", "# Sunday trips review\n\nTypo fixed.", 1, 400),
    ]);

    expect(await screen.findByRole("button", { name: "Sunday trips review" })).toBeInTheDocument();
    expect(screen.getByText(/saved a new memory/)).toBeInTheDocument();
    expect(screen.queryByText(/saved version 2/)).not.toBeInTheDocument();
  });

  it("lets a room turn joins off, which used to always show", async () => {
    const join = {
      id: "join-1",
      message_type: "coordination_join",
      sender_handle: "design",
      created_at: at(0),
      episode: LIVE,
      content: JSON.stringify({ handle: "design" }),
    };
    vi.mocked(fetchRoomSettings).mockResolvedValue([
      { id: "chat-events", value: { "member-joined": "off" } } as RoomSetting,
    ]);
    await stream([join, said("morning", "operator", 400)]);

    expect(await screen.findByText("morning")).toBeInTheDocument();
    expect(screen.queryByText(/joined/)).not.toBeInTheDocument();
  });

  it("holds the rail to a fixed height however many tasks are moving", async () => {
    const keys = ["a", "b", "c", "d", "e", "f"];
    vi.mocked(fetchMemorySummaries).mockResolvedValue(keys.map(k => row(`work/${k}`, `task ${k}`, null)));
    await stream(keys.map((k, i) => knowledge(1, "claude-web", i * 100, `work/${k}`)));

    expect(await screen.findByText("6 tasks")).toBeInTheDocument();
    // Four rows stand open and the rest are behind one line that says how
    // many, so a busy hour costs the same height as a quiet one.
    expect(within(rail()).getAllByRole("button", { name: /^Open task task / })).toHaveLength(4);
    expect(within(rail()).getByText("Show 2 more")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Show all 6" }));
    expect(within(rail()).getAllByRole("button", { name: /^Open task task / })).toHaveLength(6);
  });

  it("says a blocked task's reason and counts what's live in the header", async () => {
    vi.mocked(fetchMemorySummaries).mockResolvedValue([
      { ...row(TASK, TITLE, THREAD), meta: { assignment_note: "waiting on the merchant ID" } },
      row(OTHER_TASK, OTHER_TITLE, null),
    ]);
    await stream([
      notice("claimed", "growth", 0, OTHER_TASK, OTHER_TITLE),
      notice("blocked", "risk", 400, TASK, TITLE),
    ]);

    expect(await within(rail()).findByText("waiting on the merchant ID")).toBeInTheDocument();
    expect(within(rail()).getByText("Blocked")).toBeInTheDocument();
    expect(within(rail()).getByText(/1 blocked/)).toBeInTheDocument();
    expect(within(rail()).getByText(/1 claimed/)).toBeInTheDocument();
  });

  it("opens the task's own details from its name", async () => {
    // The row names a task; clicking it should reach that task, not just the
    // argument about it. A rail whose only target was the thread left the
    // details — body, status, who it is for — with no way in from here.
    const onOpenMemory = vi.fn();
    renderWithSWR(
      <EventStream roomName={ROOM} onOpenThread={vi.fn()} onOpenMemory={onOpenMemory} />,
    );
    await act(async () => {});
    const es = FakeEventSource.latest();
    await act(async () => {
      es.open();
      es.emit(knowledge(1, "claude-web"));
    });

    await userEvent.click(await screen.findByRole("button", { name: `Open task ${TITLE}` }));
    expect(onOpenMemory).toHaveBeenCalledWith(TASK);
  });

  it("keeps the thread its own target beside the task", async () => {
    // The details and the argument about them are two places, so the row should
    // not make a reader guess which one the name goes to.
    const onOpenThread = vi.fn();
    renderWithSWR(
      <EventStream roomName={ROOM} onOpenThread={onOpenThread} onOpenMemory={vi.fn()} />,
    );
    await act(async () => {});
    const es = FakeEventSource.latest();
    await act(async () => {
      es.open();
      es.emit(knowledge(1, "claude-web"));
    });

    await userEvent.click(
      await screen.findByRole("button", { name: `Open thread for ${TITLE}` }),
    );
    expect(onOpenThread).toHaveBeenCalledWith(THREAD);
  });

  it("falls back to the thread when the room knows no row to open", async () => {
    // A coordination phase opens its own episode and records no back-link, so
    // there are no details to reach — the conversation is all there is.
    const onOpenThread = vi.fn();
    vi.mocked(fetchMemorySummaries).mockResolvedValue([]);
    renderWithSWR(
      <EventStream roomName={ROOM} onOpenThread={onOpenThread} onOpenMemory={vi.fn()} />,
    );
    await act(async () => {});
    const es = FakeEventSource.latest();
    await act(async () => {
      es.open();
      es.emit(ping("growth", "m-1"));
    });

    await userEvent.click(await screen.findByRole("button", { name: "Open task t3aa11bb" }));
    expect(onOpenThread).toHaveBeenCalledWith(THREAD);
  });

  it("orders the rail by what moved last", async () => {
    await stream([
      knowledge(1, "claude-web", 0, TASK),
      knowledge(1, "claude-web", 500, OTHER_TASK),
    ]);

    const rows = within(rail()).getAllByRole("button", { name: /^Open task / });
    expect(rows[0]).toHaveAccessibleName(new RegExp(OTHER_TITLE));
  });

  it("pins who is working outside the scrolling messages, by the composer", async () => {
    await stream([
      said("can someone look at the flag rollout?"),
      { type: "agent_activity", handle: "conductor", state: "responding", episode: LIVE },
    ]);

    const line = await screen.findByTestId("responding-line");
    expect(line).toHaveTextContent("conductor is working…");
    // Inside the viewport it would scroll away under whatever is sent next.
    expect(line.closest('[data-slot="scroll-area-viewport"]')).toBeNull();
  });

  it("shows an agent as working while herdr says so, as the agent panel does, with no frame from the hub", async () => {
    vi.mocked(fetchRoomMembers).mockResolvedValueOnce({
      members: [
        { handle: "builder", kind: "herdr", last_seen: null, status: "working" },
        { handle: "reviewer", kind: "herdr", last_seen: null, status: "idle" },
      ],
      floors: [],
    } as never);
    await stream([said("can someone look at the flag rollout?")]);

    const line = await screen.findByTestId("responding-line");
    expect(line).toHaveTextContent("builder is working…");
    expect(line).not.toHaveTextContent("reviewer");
  });
});
