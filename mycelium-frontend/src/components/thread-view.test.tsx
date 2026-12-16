// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithSWR } from "@/test/swr";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { act } from "react";
import { FakeEventSource } from "@/test/fake-event-source";
import { resetStreamHub } from "@/lib/stream-hub";
import { layOut } from "@/test/scroll";
import { summaryOf } from "@/test/memory-summary";
import type { Memory } from "@/lib/api";

const fetchMessages = vi.fn();
const sendRoomMessage = vi.fn().mockResolvedValue(undefined);
/** What the room holds: the list names each one, and each is read by its key.
 *  Each read answers in one step, as a stubbed fetch does. */
const room: { memories: Memory[] } = { memories: [] };

// The real module underneath, so a read the composer starts making later
// falls through to it rather than failing every test here.
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  logFetchError: () => () => undefined,
  fetchUsers: async () => [],
  fetchMessages: (...args: unknown[]) => fetchMessages(...args),
  sendRoomMessage: (...args: unknown[]) => sendRoomMessage(...args),
  fetchRoomAgents: vi.fn().mockResolvedValue([]),
  fetchRunners: vi.fn().mockResolvedValue([]),
  fetchProtocols: vi.fn().mockResolvedValue([]),
  fetchRoomMembers: vi.fn().mockResolvedValue({ members: [], floors: [] }),
  fetchEpisodes: vi.fn().mockResolvedValue([]),
  fetchMemorySummaries: () => Promise.resolve(room.memories.map(summaryOf)),
  fetchMemory: (_room: string, key: string) =>
    Promise.resolve(room.memories.find((m) => m.key === key) ?? null),
  fetchMemoryLinks: vi.fn().mockResolvedValue({ outbound: [], backlinks: [] }),
  fetchSkills: vi.fn().mockResolvedValue([]),
  createThreadTask: (...args: unknown[]) => createThreadTask(...args),
}));
const createThreadTask = vi.fn().mockResolvedValue({ key: "work/advisory-alert", episode: "urn:e:task" });

vi.mock("@/components/current-user", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/components/current-user")>()),
  useCurrentUser: () => ({ principal: "julia" }),
  usePrincipal: () => "julia",
}));

vi.mock("@/components/keymap-provider", () => ({
  useKeyAction: () => undefined,
}));

import { ThreadView } from "@/components/thread-view";

const THREAD = "urn:mycelium:episode:atlas:t3aa11bb";

/** The backend answers newest-first; a conversation reads the other way. */
const NEWEST_FIRST = {
  messages: [
    { id: "m2", sender_handle: "growth", message_type: "broadcast", content: "agreed, gating on the lag alarm", created_at: "2026-08-04T10:01:00+00:00" },
    { id: "m1", sender_handle: "risk", message_type: "broadcast", content: "hold the flip until lag is under a second", created_at: "2026-08-04T10:00:00+00:00" },
  ],
};

/** The row this thread is of, as the room's memories answer it. */
const TASK = {
  key: "work/flip-reads",
  value: "the reads have to flip behind a flag",
  content_text: "the reads have to flip behind a flag",
  version: 1,
  created_by: "julia",
  updated_at: "2026-08-04T09:00:00+00:00",
  episode: THREAD,
};

describe("<ThreadView />", () => {
  beforeEach(() => {
    fetchMessages.mockReset().mockResolvedValue(NEWEST_FIRST);
    room.memories = [];
    sendRoomMessage.mockClear();
    resetStreamHub();
    FakeEventSource.reset();
    vi.stubGlobal("EventSource", FakeEventSource);
  });

  it("reads only its own episode, and says so on the wire", async () => {
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={vi.fn()} />,
    );
    await screen.findByText(/hold the flip/);
    // The narrowing is the server's, not a filter over the room's feed: a pane
    // that fetched everything and hid most of it would page in the room's noise
    // to show one task's conversation.
    expect(fetchMessages).toHaveBeenCalledWith("atlas", expect.any(Number), { episode: THREAD });
  });

  it("reads the conversation oldest-first", async () => {
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={vi.fn()} />,
    );
    const said = await screen.findAllByText(/lag/);
    expect(said[0]).toHaveTextContent("hold the flip until lag is under a second");
  });

  it("stamps each message with when it was said", async () => {
    const { container } = renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={vi.fn()} />,
    );
    await screen.findByText(/hold the flip/);
    const stamps = [...container.querySelectorAll("[data-testid=thread-conversation] time")];
    expect(stamps.map(t => t.getAttribute("datetime"))).toEqual([
      "2026-08-04T10:00:00.000Z",
      "2026-08-04T10:01:00.000Z",
    ]);
  });

  it("names the task it belongs to, and falls back to the thread when nothing does", async () => {
    const { unmount } = renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD, title: "flip reads behind a flag" }} onClose={vi.fn()} />,
    );
    expect(await screen.findByText("flip reads behind a flag")).toBeInTheDocument();
    unmount();

    renderWithSWR(<ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={vi.fn()} />);
    expect(await screen.findByText("Thread t3aa11bb")).toBeInTheDocument();
  });

  it("posts into its own episode, not into the room", async () => {
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD, title: "flip reads" }} onClose={vi.fn()} />,
    );
    const box = await screen.findByPlaceholderText(/Reply in flip reads/);
    await userEvent.type(box, "flag is wired{Enter}");
    await waitFor(() => expect(sendRoomMessage).toHaveBeenCalled());
    expect(sendRoomMessage.mock.calls[0][1]).toMatchObject({ episode: THREAD });
  });

  it("draws a reply the moment it is sent, and frees the box while the hub answers", async () => {
    let answer: (value: unknown) => void = () => {};
    sendRoomMessage.mockReturnValueOnce(new Promise((resolve) => (answer = resolve)));
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD, title: "flip reads" }} onClose={vi.fn()} />,
    );
    await screen.findByText(/hold the flip/);
    const box = await screen.findByPlaceholderText(/Reply in flip reads/);
    await userEvent.type(box, "flag is wired{Enter}");

    expect(screen.getByText("flag is wired")).toBeInTheDocument();
    expect(screen.getByText("Sending…")).toBeInTheDocument();
    expect(box).toHaveValue("");
    expect(box).toBeEnabled();

    // The hub has it and the thread's next read carries it: one copy, not two.
    fetchMessages.mockResolvedValue({
      messages: [
        { id: "m3", sender_handle: "julia", message_type: "broadcast", content: "flag is wired", created_at: new Date().toISOString() },
        ...NEWEST_FIRST.messages,
      ],
    });
    await act(async () => answer({ id: "m3" }));
    await waitFor(() => expect(screen.queryByTestId("pending-message")).not.toBeInTheDocument());
    expect(screen.getAllByText("flag is wired")).toHaveLength(1);
  });

  it("keeps a reply the hub refused, says why, and sends it again on Retry", async () => {
    sendRoomMessage.mockRejectedValueOnce(new Error("the floor is @risk's"));
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD, title: "flip reads" }} onClose={vi.fn()} />,
    );
    await screen.findByText(/hold the flip/);
    const box = await screen.findByPlaceholderText(/Reply in flip reads/);
    await userEvent.type(box, "flag is wired{Enter}");

    expect(await screen.findByRole("alert")).toHaveTextContent("Couldn't send: the floor is @risk's");
    expect(screen.getByText("flag is wired")).toBeInTheDocument();

    await userEvent.click(screen.getByRole("button", { name: "Retry" }));
    await waitFor(() => expect(sendRoomMessage).toHaveBeenCalledTimes(2));
    expect(sendRoomMessage.mock.calls[1][1]).toMatchObject({ content: "flag is wired", episode: THREAD });
    expect(screen.queryByRole("alert")).not.toBeInTheDocument();
  });

  it("closes on Esc and on the close button, because it is a pane and not a rail", async () => {
    const onClose = vi.fn();
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={onClose} />,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Close thread" }));
    expect(onClose).toHaveBeenCalledTimes(1);

    await userEvent.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(2);
  });

  it("does not close on Esc typed into the composer", async () => {
    // Esc there dismisses the completion popover; stealing it would close the
    // pane out from under someone mid-sentence.
    const onClose = vi.fn();
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={onClose} />,
    );
    const box = await screen.findByPlaceholderText(/Reply in/);
    await userEvent.click(box);
    await userEvent.keyboard("{Escape}");
    expect(onClose).not.toHaveBeenCalled();
  });

  it("shows what was said, not the frames a thread also carries", async () => {
    // A join, a mediator tick and the commit it converged on are the thread's
    // lifecycle, not things anybody said — the row's own state is where that
    // reads, and echoing them here would be a conversation full of blanks.
    fetchMessages.mockResolvedValue({
      messages: [
        { id: "c1", sender_handle: "conductor", message_type: "coordination_consensus", content: JSON.stringify({ assignments: { window: "48h" } }), created_at: "2026-08-04T10:02:00+00:00" },
        { id: "m1", sender_handle: "risk", message_type: "broadcast", content: "hold the flip until lag is under a second", created_at: "2026-08-04T10:00:00+00:00" },
      ],
    });
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={vi.fn()} />,
    );
    expect(await screen.findByText(/hold the flip/)).toBeInTheDocument();
    expect(screen.queryByText("conductor")).not.toBeInTheDocument();
  });

  it("says a quiet thread is quiet rather than looking broken", async () => {
    fetchMessages.mockResolvedValue({ messages: [] });
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={vi.fn()} />,
    );
    expect(await screen.findByText(/^No replies yet/)).toBeInTheDocument();
  });

  it("re-reads when a write lands in its own thread, and not when one lands elsewhere", async () => {
    // The pane is a read of one episode, so a live write is a reason to re-read
    // rather than something to append by hand — and a busy room next door is not
    // a reason at all.
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={vi.fn()} />,
    );
    await screen.findByText(/hold the flip/);
    const reads = fetchMessages.mock.calls.length;
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit({ message_type: "broadcast", sender_handle: "ops", content: "unrelated", episode: "urn:mycelium:episode:atlas:live" });
    });
    expect(fetchMessages.mock.calls.length).toBe(reads);

    await act(async () => {
      es.emit({ message_type: "broadcast", sender_handle: "risk", content: "one more thing", episode: THREAD });
    });
    await waitFor(() => expect(fetchMessages.mock.calls.length).toBe(reads + 1));
  });

  it("opens a message's thread on the message it was started from, and files a task from it", async () => {
    room.memories = [
      {
        key: "threads/when-should-the-advisory-alert-fire",
        value: "When should the advisory alert fire?",
        version: 1,
        created_by: "reviewer",
        updated_at: "2026-08-04T09:00:00+00:00",
        episode: THREAD,
        meta: { from: "h6" },
      },
    ];
    const parent = {
      id: "h6",
      sender_handle: "operator",
      message_type: "broadcast",
      content: "adding an alert for when an advisory names a dependency",
      created_at: "2026-08-04T09:00:00+00:00",
    };
    fetchMessages.mockImplementation(async (_room: string, _limit: number, query?: { id?: string }) =>
      query?.id ? { messages: [parent], total: 1 } : NEWEST_FIRST,
    );
    renderWithSWR(<ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={vi.fn()} />);

    const origin = await screen.findByTestId("thread-origin");
    expect(origin).toHaveTextContent("operator");
    expect(origin).toHaveTextContent("adding an alert for when an advisory names a dependency");
    expect(screen.getByText("When should the advisory alert fire?")).toBeInTheDocument();
    // The thread is about a message, not a memory to edit.
    expect(screen.queryByRole("button", { name: "Edit task" })).toBeNull();

    await userEvent.click(screen.getByRole("button", { name: "Make a task" }));
    await waitFor(() =>
      expect(createThreadTask).toHaveBeenCalledWith("atlas", "threads/when-should-the-advisory-alert-fire", "julia"),
    );
  });

  it("is one scroll region — the task's body and its conversation share it", async () => {
    // Two nested scroll areas cause inconsistent wheel behavior depending on
    // pointer position; the task reads as one column instead, the way an
    // issue body runs into its comments.
    room.memories = [TASK];
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD, title: "flip reads" }} onClose={vi.fn()} />,
    );
    await screen.findByText(/hold the flip/);

    const viewports = document.querySelectorAll('[data-slot="scroll-area-viewport"]');
    expect(viewports).toHaveLength(1);
    expect(viewports[0]).toHaveTextContent("the reads have to flip behind a flag");
    expect(viewports[0]).toHaveTextContent("hold the flip until lag is under a second");
  });

  it("keeps the reader at the bottom when a tall reply lands", async () => {
    renderWithSWR(<ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={vi.fn()} />);
    const viewport = document.querySelector<HTMLElement>('[data-slot="scroll-area-viewport"]')!;
    const box = layOut(viewport, "[data-event-id]");
    await screen.findByText(/hold the flip/);
    // A thread that is no task's is all conversation: it opens on the newest reply.
    expect(box.atBottom()).toBe(true);

    fetchMessages.mockResolvedValue({
      messages: [
        { id: "m3", sender_handle: "risk", message_type: "broadcast", content: "a long reply", created_at: "2026-08-04T10:02:00+00:00" },
        ...NEWEST_FIRST.messages,
      ],
    });
    const es = FakeEventSource.latest();
    await act(async () => {
      es.open();
      es.emit({ message_type: "broadcast", sender_handle: "risk", content: "a long reply", episode: THREAD });
    });
    await screen.findByText("a long reply");
    expect(box.atBottom()).toBe(true);
  });

  it("opens a task's thread on the task, and follows replies once the reader is at the bottom", async () => {
    room.memories = [TASK];
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD, title: "flip reads" }} onClose={vi.fn()} />,
    );
    const viewport = document.querySelector<HTMLElement>('[data-slot="scroll-area-viewport"]')!;
    const box = layOut(viewport, "[data-event-id]");
    await screen.findByText(/hold the flip/);
    await screen.findByText(/the reads have to flip/);
    expect(box.top()).toBe(0);

    box.scrollTo(10_000);
    fetchMessages.mockResolvedValue({
      messages: [
        { id: "m3", sender_handle: "risk", message_type: "broadcast", content: "a long reply", created_at: "2026-08-04T10:02:00+00:00" },
        ...NEWEST_FIRST.messages,
      ],
    });
    const es = FakeEventSource.latest();
    await act(async () => {
      es.open();
      es.emit({ message_type: "broadcast", sender_handle: "risk", content: "a long reply", episode: THREAD });
    });
    await screen.findByText("a long reply");
    expect(box.atBottom()).toBe(true);
  });

  it("re-reads on the ping that announces a write into it", async () => {
    // The ping rides in `live` and names this thread in its payload, so the two
    // ways a write reaches the stream both land the pane on the same re-read.
    renderWithSWR(
      <ThreadView roomName="atlas" target={{ episode: THREAD }} onClose={vi.fn()} />,
    );
    await screen.findByText(/hold the flip/);
    const reads = fetchMessages.mock.calls.length;
    const es = FakeEventSource.latest();

    await act(async () => {
      es.open();
      es.emit({
        message_type: "envelope_exchange",
        sender_handle: "system",
        episode: "urn:mycelium:episode:atlas:live",
        content: JSON.stringify({
          envelope: { payload: { type: "ping", data: { episode: THREAD, sender: "risk", message: "m3" } } },
        }),
      });
    });
    await waitFor(() => expect(fetchMessages.mock.calls.length).toBe(reads + 1));
  });
});
