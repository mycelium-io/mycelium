// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// What the room hears while its threads are busy.
//
// These cases verify that task threads stay out of the channel, so the
// room's prose and the task's argument remain separate.

import { act } from "react";
import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithSWR } from "@/test/swr";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEventSource } from "@/test/fake-event-source";
import { resetStreamHub } from "@/lib/stream-hub";
import { fetchWireHistory, fetchMessages, fetchMemorySummaries } from "@/lib/api";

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
const CREATED = "2026-08-04T10:00:00.000000+00:00";

/** A message as the live stream carries it: prose inside an exchange envelope. */
function said(text: string, episode: string | null, sender = "growth") {
  return {
    id: `m-${text.length}-${sender}`,
    message_type: "envelope_exchange",
    sender_handle: sender,
    created_at: CREATED,
    episode,
    content: JSON.stringify({
      content: text,
      envelope: {
        header: { kind: "exchange", message: { id: "m", parents: [], episode } },
      },
      payload: { type: "message", data: {} },
    }),
  };
}

/** The ping the backend raises into `live` when a thread moves. */
function ping(sender: string, message: string, episode = THREAD) {
  return {
    id: `ping-${message}`,
    message_type: "envelope_exchange",
    sender_handle: "system",
    created_at: CREATED,
    episode: LIVE,
    content: JSON.stringify({
      envelope: {
        header: { kind: "exchange", message: { id: `ping-${message}`, parents: [], episode: LIVE } },
        payload: { type: "ping", data: { episode, sender, message } },
      },
    }),
  };
}

describe("<EventStream /> and the threads inside the room", () => {
  beforeEach(() => {
    resetStreamHub();
    FakeEventSource.reset();
    vi.stubGlobal("EventSource", FakeEventSource);
    vi.mocked(fetchMessages).mockResolvedValue({ messages: [] });
    vi.mocked(fetchWireHistory).mockResolvedValue([]);
    vi.mocked(fetchMemorySummaries).mockResolvedValue([]);
  });

  it("keeps a thread's prose out of the channel and shows the ping instead", async () => {
    renderWithSWR(<EventStream roomName={ROOM} />);
    await act(async () => {});
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit(said("hold the flip until the lag alarm is green", THREAD));
      es.emit(ping("risk", "m-1"));
    });

    // The argument is not lost, it is placed: `board messages` and the thread
    // pane read it. What the room gets is that the task moved.
    expect(screen.queryByText(/hold the flip/)).not.toBeInTheDocument();
    // What the room gets is that the task moved — in the rail, which is where
    // the room's state lives, not woven through what people are saying.
    expect(await screen.findByText("Recently updated")).toBeInTheDocument();
    expect(screen.getByText("@risk")).toBeInTheDocument();
  });

  it("still shows what was said in the room itself", async () => {
    renderWithSWR(<EventStream roomName={ROOM} />);
    await act(async () => {});
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit(said("dual-write is live in staging", LIVE));
      es.emit(said("and the backfill finished", null));
    });

    // The live URN is the room, and so is no episode at all — a message written
    // before threading must not read as a thread nobody can open.
    expect(await screen.findByText("dual-write is live in staging")).toBeInTheDocument();
    expect(screen.getByText("and the backfill finished")).toBeInTheDocument();
  });

  it("marks a message its sender interrupted someone with, from history and live, with no row", async () => {
    const kept = {
      ...said("@builder keep #504 and close #506", LIVE, "operator"),
      id: "m-kept",
      interrupted: [{ by: "operator", handle: "builder", at: CREATED }],
    };
    const later = { ...said("@design review #504 only", LIVE, "operator"), id: "m-later" };
    vi.mocked(fetchMessages).mockResolvedValue({ messages: [later, kept] });
    renderWithSWR(<EventStream roomName={ROOM} />);
    expect(
      await screen.findByRole("img", { name: "Interrupted @builder" }),
    ).toBeInTheDocument();
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit({ type: "message_interrupted", room_name: ROOM, message_id: "m-later", by: "operator", handle: "design", at: CREATED });
    });

    expect(await screen.findByRole("img", { name: "Interrupted @design" })).toBeInTheDocument();
    // Nothing in the room says it but the mark.
    expect(screen.queryByText(/Interrupted/)).toBeNull();
  });

  it("collapses a burst from one thread into a single rail entry with its count", async () => {
    renderWithSWR(<EventStream roomName={ROOM} />);
    await act(async () => {});
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit(ping("risk", "m-1"));
      es.emit(ping("growth", "m-2"));
      es.emit(ping("risk", "m-3"));
    });

    expect(await screen.findByRole("button", { name: /^Show 3 updates to / })).toBeInTheDocument();
    // Who moved it last is who the row names: the one to ask about it.
    expect(screen.getByText("@risk")).toBeInTheDocument();
  });

  it("opens the thread a ping names, by URN and not by short id", async () => {
    const onOpenThread = vi.fn();
    renderWithSWR(<EventStream roomName={ROOM} onOpenThread={onOpenThread} />);
    await act(async () => {});
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit(ping("risk", "m-1"));
    });

    // No row is bound to this episode, so the name has no details to reach and
    // falls back to the conversation, by URN rather than by the short id it shows.
    await userEvent.click(await screen.findByRole("button", { name: "Open task t3aa11bb" }));
    expect(onOpenThread).toHaveBeenCalledWith(THREAD);
  });

  it("moves a message's thread up the rail on a reply, and opens the thread from there", async () => {
    const parent = { ...said("adding an alert for failing payments", LIVE, "operator"), id: "h6" };
    vi.mocked(fetchMessages).mockResolvedValue({ messages: [parent] });
    vi.mocked(fetchMemorySummaries).mockResolvedValue([
      {
        key: "threads/adding-an-alert-for-failing-payments",
        title: "adding an alert for failing payments",
        version: 1,
        created_by: "reviewer",
        updated_at: CREATED,
        episode: THREAD,
        meta: { from: "h6" },
        thread: { replies: 1, repliers: ["risk"], last_reply: "what counts as failing?", last_reply_at: CREATED },
      },
    ]);
    const onOpenThread = vi.fn();
    const { container } = renderWithSWR(<EventStream roomName={ROOM} onOpenThread={onOpenThread} />);
    await screen.findByRole("button", { name: /1 reply/ });
    const rows = container.querySelectorAll("[data-event-id]").length;
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit(ping("risk", "m-2"));
    });

    // On the rail as a thread, under its name, with who replied.
    const open = await screen.findByRole("button", { name: "Open thread adding an alert for failing payments" });
    expect(screen.getByText("Thread")).toBeInTheDocument();
    expect(screen.getByText("@risk replied")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /^Open task/ })).toBeNull();
    // Not a row in the chat.
    expect(container.querySelectorAll("[data-event-id]").length).toBe(rows);
    await userEvent.click(open);
    expect(onOpenThread).toHaveBeenCalledWith(THREAD);
  });

  it("draws a reply in a message's thread on that message's line, never as a row of its own", async () => {
    const parent = { ...said("adding an alert for failing payments", LIVE, "operator"), id: "h6" };
    vi.mocked(fetchMessages).mockResolvedValue({ messages: [parent] });
    vi.mocked(fetchMemorySummaries).mockResolvedValue([
      {
        key: "threads/adding-an-alert-for-failing-payments",
        title: "adding an alert for failing payments",
        version: 1,
        created_by: "reviewer",
        updated_at: CREATED,
        episode: THREAD,
        meta: { from: "h6" },
        thread: { replies: 1, repliers: ["risk"], last_reply: "what counts as failing?", last_reply_at: CREATED },
      },
    ]);
    renderWithSWR(<EventStream roomName={ROOM} onOpenThread={vi.fn()} />);
    expect(await screen.findByRole("button", { name: /1 reply/ })).toHaveTextContent("what counts as failing?");
    const reads = vi.mocked(fetchMemorySummaries).mock.calls.length;
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit(ping("risk", "m-2"));
    });

    // Nothing drawn for it in the channel; the list is read again for the line.
    expect(screen.queryByText("t3aa11bb")).toBeNull();
    await waitFor(() => expect(vi.mocked(fetchMemorySummaries).mock.calls.length).toBeGreaterThan(reads));
  });

  it("names the task a thread belongs to when the room knows of one", async () => {
    vi.mocked(fetchMemorySummaries).mockResolvedValue([
      {
        key: "work/flip-reads-behind-a-flag",
        title: "flip reads behind a flag",
        version: 1,
        created_by: "conductor",
        updated_at: CREATED,
        episode: THREAD,
      },
    ]);
    renderWithSWR(<EventStream roomName={ROOM} onOpenThread={vi.fn()} />);
    await act(async () => {});
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit(ping("risk", "m-1"));
    });

    expect(await screen.findByText("flip reads behind a flag")).toBeInTheDocument();
  });

  it("will not name a thread several rows share", async () => {
    // A converged negotiation binds every task it compiled to the episode it
    // converged in, so there is no one row to name — picking one would be the
    // board asserting something nobody wrote.
    const bound = (key: string, title: string) => ({
      key,
      title,
      version: 1,
      created_by: "conductor",
      updated_at: CREATED,
      episode: THREAD,
    });
    vi.mocked(fetchMemorySummaries).mockResolvedValue([
      bound("work/flip-reads-behind-a-flag", "flip reads behind a flag"),
      bound("work/retire-the-legacy-store", "retire the legacy store"),
    ]);
    renderWithSWR(<EventStream roomName={ROOM} onOpenThread={vi.fn()} />);
    await act(async () => {});
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit(ping("risk", "m-1"));
    });

    expect(await screen.findByText("t3aa11bb")).toBeInTheDocument();
    expect(screen.queryByText("retire the legacy store")).not.toBeInTheDocument();
  });

  it("falls back to the thread's short id when no row is bound to it", async () => {
    // A coordination phase opens its own episode and records no back-link to the
    // task that summoned it, so this is the honest read, not a gap to paper over.
    renderWithSWR(<EventStream roomName={ROOM} onOpenThread={vi.fn()} />);
    await act(async () => {});
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit(ping("conductor", "m-1"));
    });

    expect(await screen.findByText("t3aa11bb")).toBeInTheDocument();
  });

  it("recovers the pings on a cold read, where the message list has none", async () => {
    // A ping is a control frame, so the conversational read drops it; only the
    // transcript's wire replay keeps it. Without merging both, a reload would show
    // a quiet room that had been busy all morning.
    vi.mocked(fetchMessages).mockResolvedValue({ messages: [said("morning", LIVE, "operator")] });
    vi.mocked(fetchWireHistory).mockResolvedValue([ping("risk", "m-1")]);

    renderWithSWR(<EventStream roomName={ROOM} />);
    await act(async () => {});

    expect(await screen.findByText("morning")).toBeInTheDocument();
    expect(screen.getByText("Recently updated")).toBeInTheDocument();
  });

  it("takes only the pings from the wire replay, so nothing lands twice", async () => {
    // Every other frame in that replay already reaches the feed as a message.
    const knowledge = {
      id: "k-1",
      message_type: "envelope_knowledge",
      sender_handle: "system",
      created_at: CREATED,
      episode: LIVE,
      content: JSON.stringify({
        content: "memory updated → work/flip",
        envelope: { payload: { type: "extraction", data: { key: "work/flip" } } },
      }),
    };
    vi.mocked(fetchMessages).mockResolvedValue({ messages: [knowledge] });
    vi.mocked(fetchWireHistory).mockResolvedValue([knowledge]);

    renderWithSWR(<EventStream roomName={ROOM} />);
    await act(async () => {});

    // One update, not two: the wire replay and the message list both carry this
    // frame, and a rail that counted it twice would report a duplicate as work.
    expect(await screen.findByRole("button", { name: /^Show 1 update to / })).toBeInTheDocument();
  });
});
