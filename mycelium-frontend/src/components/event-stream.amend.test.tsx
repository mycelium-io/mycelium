// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/** An amendment folds into its original however the open tab came to hold
 *  it: live, or read from history (a reload, a catch-up). History knows a
 *  message only by its read id; the amendment's envelope names the wire id,
 *  so its frame names the read id too (`amends_read_id`). Without that, a
 *  message read from history and then amended showed twice. */

import { act } from "react";
import { screen } from "@testing-library/react";
import { renderWithSWR } from "@/test/swr";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { FakeEventSource } from "@/test/fake-event-source";
import { resetStreamHub } from "@/lib/stream-hub";

const history = vi.fn();

vi.mock("@/lib/api", () => ({
  fetchRoomMembers: vi.fn().mockResolvedValue({ members: [], floors: [] }),
  fetchMessages: (...args: unknown[]) => history(...args),
  fetchUsers: vi.fn().mockResolvedValue([]),
  fetchWireHistory: vi.fn().mockResolvedValue([]),
  fetchVerifierFlags: vi.fn().mockResolvedValue([]),
  fetchRoomStatus: vi.fn().mockResolvedValue({ refs: [], rows: {} }),
  fetchMemorySummaries: vi.fn().mockResolvedValue([]),
  fetchRoomAgents: vi.fn().mockResolvedValue([]),
  fetchRoomSettings: vi.fn().mockResolvedValue([]),
  searchMessages: vi.fn(),
  logFetchError: () => () => undefined,
}));

import { EventStream } from "@/components/event-stream";

const CREATED = "2026-08-04T10:00:00.000000+00:00";
// The ids the hub gives one message: its wire id, and the id its history read gives it.
const WIRE = "3a3f07c3-a815-464f-a486-e63b0198ae7b";
const READ = "034a2366-921e-57de-b4f6-2dec57df473d";

/** A message as the hub's live stream sends it (`persister.bus_frame`). */
function frame(text: string, opts: { id: string; readId: string; amends?: { wire: string; read: string } }) {
  return {
    id: opts.id,
    read_id: opts.readId,
    ...(opts.amends ? { amends_read_id: opts.amends.read } : {}),
    message_type: "envelope_exchange",
    sender_handle: "avery",
    created_at: CREATED,
    content: JSON.stringify({
      content: text,
      envelope: {
        header: {
          kind: "exchange",
          ...(opts.amends ? { subkind: "amend" } : {}),
          message: { id: opts.id, parents: opts.amends ? [opts.amends.wire] : [] },
          participants: { actors: [{ id: "avery", role: "human" }] },
        },
        payload: { type: "message", data: {} },
      },
    }),
  };
}

const ORIGINAL = frame("the cache TTL is 30s", { id: WIRE, readId: READ });
const REVISION = frame("the cache TTL is 300s", {
  id: "98ae1f09-2b1b-4816-be62-b17839b036ab",
  readId: "42fffead-9f17-5803-ae62-b1deec72e56f",
  amends: { wire: WIRE, read: READ },
});

async function open() {
  renderWithSWR(<EventStream roomName="sprint" />);
  await act(async () => {});
  const es = FakeEventSource.latest();
  await act(async () => es.open());
  return es;
}

const rowsSaying = (text: RegExp) => screen.queryAllByText(text);

describe("<EventStream /> amendments", () => {
  beforeEach(() => {
    resetStreamHub();
    FakeEventSource.reset();
    vi.stubGlobal("EventSource", FakeEventSource);
    history.mockResolvedValue({ messages: [] });
  });

  it("folds a revision into an original that arrived live", async () => {
    const es = await open();
    await act(async () => {
      es.emit(ORIGINAL);
      es.emit(REVISION);
    });
    expect(await screen.findByText("the cache TTL is 300s")).toBeInTheDocument();
    expect(rowsSaying(/the cache TTL is/)).toHaveLength(1);
    expect(screen.getByText("(edited)")).toBeInTheDocument();
  });

  it("folds a revision into an original read from history", async () => {
    // As the history read gives it: its read id, and nothing of its wire id.
    history.mockResolvedValue({
      messages: [
        { id: READ, message_type: "broadcast", sender_handle: "avery", created_at: CREATED, content: "the cache TTL is 30s" },
      ],
    });
    const es = await open();
    expect(await screen.findByText("the cache TTL is 30s")).toBeInTheDocument();
    await act(async () => es.emit(REVISION));

    expect(await screen.findByText("the cache TTL is 300s")).toBeInTheDocument();
    expect(rowsSaying(/the cache TTL is/)).toHaveLength(1);
    expect(screen.getByText("(edited)")).toBeInTheDocument();
  });
});
