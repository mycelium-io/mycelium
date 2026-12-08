// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { act } from "react";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { renderWithSWR } from "@/test/swr";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEventSource } from "@/test/fake-event-source";
import { resetStreamHub } from "@/lib/stream-hub";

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

const CREATED = "2026-08-04T10:00:00.000000+00:00";

function chat(text: string, sender = "alice") {
  return {
    message_type: "broadcast",
    sender_handle: sender,
    created_at: CREATED,
    content: text,
  };
}

/** Mount the channel with a room already said, then open find on it. */
async function openFind(lines: [string, string?][]) {
  const view = renderWithSWR(<EventStream roomName="sprint" openFind={0} />);
  await act(async () => {});
  const es = FakeEventSource.latest();
  await act(async () => {
    es.open();
    for (const [text, sender] of lines) es.emit(chat(text, sender));
  });
  // The room page owns ⌘F; what reaches the channel is the bumped counter.
  view.rerender(<EventStream roomName="sprint" openFind={1} />);
  await act(async () => {});
  return view;
}

const findBar = () => screen.getByLabelText("Find in the channel");

/**
 * Wait out the pause after typing that the channel marks and counts on: until
 * the bar says a count or "No matches", which it leaves unsaid until then. Not
 * a fixed sleep: the pause's timer starts in an effect after the last key's
 * render, and on a busy machine that came more than a sleep's margin late.
 */
const settle = () =>
  waitFor(() => expect(within(status() as HTMLElement).getByText(/^(\d+\/\d+|No matches)$/)).toBeInTheDocument(), {
    timeout: 4000,
  });

/** Type a query into the find bar and let the channel catch up with it. */
async function typeQuery(text: string) {
  await userEvent.type(findBar(), text);
  await settle();
}

const status = () => screen.getByRole("button", { name: "Close find" }).closest("[data-slot='find-bar']")!;

describe("<EventStream /> find in the channel", () => {
  beforeEach(() => {
    resetStreamHub();
    FakeEventSource.reset();
    vi.stubGlobal("EventSource", FakeEventSource);
  });

  it("stays out of the way until the room's ⌘F asks for it", async () => {
    renderWithSWR(<EventStream roomName="sprint" />);
    await act(async () => {});

    expect(screen.queryByLabelText("Find in the channel")).not.toBeInTheDocument();
  });

  it("opens on the room's find request and takes focus", async () => {
    await openFind([["the deploy is stuck"]]);

    expect(findBar()).toHaveFocus();
  });

  it("counts the messages a query hits and marks the text in them", async () => {
    await openFind([
      ["the deploy is stuck"],
      ["unrelated chatter"],
      ["deploy again after the fix"],
    ]);

    await typeQuery("deploy");

    // Two messages, and the reader starts on the newest — the end of the feed
    // is where they were standing when they pressed the key.
    expect(within(status() as HTMLElement).getByText("2/2")).toBeInTheDocument();
    expect(screen.getAllByText("deploy", { selector: "mark" })).toHaveLength(2);
  });

  it("marks the message it has stepped to differently from the rest", async () => {
    await openFind([["deploy one"], ["deploy two"]]);
    await typeQuery("deploy");

    const marks = screen.getAllByText("deploy", { selector: "mark" });
    expect(marks.map(m => m.dataset.findMatch)).toEqual(["hit", "active"]);
  });

  it("steps between matches with wrap-around", async () => {
    await openFind([["deploy one"], ["deploy two"]]);
    await typeQuery("deploy");
    const bar = status() as HTMLElement;

    expect(within(bar).getByText("2/2")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Next match"));
    expect(within(bar).getByText("1/2")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Previous match"));
    expect(within(bar).getByText("2/2")).toBeInTheDocument();
  });

  it("finds a sender by name, not only what they said", async () => {
    await openFind([["nothing to see", "alice"], ["also nothing", "bruno"]]);

    await typeQuery("bruno");

    expect(within(status() as HTMLElement).getByText("1/1")).toBeInTheDocument();
  });

  it("says so plainly when a query hits nothing", async () => {
    await openFind([["the deploy is stuck"]]);

    await typeQuery("kubernetes");

    expect(screen.getByText("No matches")).toBeInTheDocument();
    expect(screen.queryByText("kubernetes", { selector: "mark" })).not.toBeInTheDocument();
  });

  it("matches the query literally, so a metacharacter is not a pattern", async () => {
    await openFind([["cost is $5 (net)"]]);

    await typeQuery("(net)");

    expect(within(status() as HTMLElement).getByText("1/1")).toBeInTheDocument();
  });

  it("closes on Escape and takes its marks with it", async () => {
    await openFind([["the deploy is stuck"]]);
    await typeQuery("deploy");
    expect(screen.getAllByText("deploy", { selector: "mark" })).toHaveLength(1);

    await userEvent.keyboard("{Escape}");

    expect(screen.queryByLabelText("Find in the channel")).not.toBeInTheDocument();
    expect(screen.queryByText("deploy", { selector: "mark" })).not.toBeInTheDocument();
    expect(screen.getByText("the deploy is stuck")).toBeInTheDocument();
  });

  it("marks a hit inside an @mention, which is prose too", async () => {
    await openFind([["ping @growth about the soak"]]);

    await typeQuery("growth");

    // The mention renders as its own styled span; a find that skipped it would
    // count a message it could not show the reader anything in.
    expect(screen.getByText("growth", { selector: "mark" })).toBeInTheDocument();
  });

  it("claims no limit it doesn't have once the whole room is loaded", async () => {
    await openFind([["the deploy is stuck"]]);
    await typeQuery("deploy");

    // This channel has walked back to the beginning of the room, so find has
    // genuinely searched all of it. (The reverse — a channel with pages it
    // hasn't read saying so — is the count's tooltip.)
    expect(screen.queryByText("loaded only")).not.toBeInTheDocument();
  });

  it("puts a tick in the scroll gutter for every match", async () => {
    await openFind([["deploy one"], ["quiet"], ["deploy two"]]);
    await typeQuery("deploy");

    expect(screen.getByLabelText("Jump to match 1 of 2")).toBeInTheDocument();
    expect(screen.getByLabelText("Jump to match 2 of 2")).toBeInTheDocument();
  });

  it("marks the channel once typing pauses, not once per letter", async () => {
    // Re-marking every loaded message on each keystroke is what made find
    // slow in a busy room. While the query is still being typed the count is
    // left unsaid rather than flashing "No matches".
    await openFind([["the deploy is stuck"], ["deploy again"]]);

    // Letter by letter, and checked, all in one turn of the event loop: no
    // timer can fire in between, however busy the machine. Typed with
    // userEvent, a slow machine could leave more than the pause between two
    // keys, and the channel marked mid-word.
    for (const end of [1, 2, 3, 4, 5, 6]) {
      fireEvent.change(findBar(), { target: { value: "deploy".slice(0, end) } });
    }

    expect(screen.queryByText("No matches")).not.toBeInTheDocument();
    expect(screen.queryAllByText("deploy", { selector: "mark" })).toHaveLength(0);
    await settle();
    expect(within(status() as HTMLElement).getByText("2/2")).toBeInTheDocument();
    expect(screen.getAllByText("deploy", { selector: "mark" })).toHaveLength(2);
  });

  it("applies what was typed when Enter comes before the pause", async () => {
    // Stepping straight away must walk the query on screen, not the one
    // before it.
    await openFind([["deploy one"], ["quiet"], ["deploy two"]]);
    await typeQuery("quiet");
    await userEvent.clear(findBar());
    await userEvent.type(findBar(), "deploy{Enter}");

    expect(within(status() as HTMLElement).getByText("2/2")).toBeInTheDocument();
  });

  it("jumps to the match whose tick is clicked", async () => {
    await openFind([["deploy one"], ["deploy two"]]);
    await typeQuery("deploy");
    expect(within(status() as HTMLElement).getByText("2/2")).toBeInTheDocument();

    await userEvent.click(screen.getByLabelText("Jump to match 1 of 2"));

    expect(within(status() as HTMLElement).getByText("1/2")).toBeInTheDocument();
  });
});
