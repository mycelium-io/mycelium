// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import type { Reference, WebLink } from "@/lib/room-links";

const THREAD = "urn:mycelium:episode:dependencies:t1";
const origin = (messageId: string, by: string, at: string, thread: string | null = null) => ({
  messageId,
  by,
  at,
  thread,
  taskKey: thread ? "work/fix-retries" : null,
  taskTitle: thread ? "Fix retries" : null,
});

let WEB: WebLink[] = [];
let REFS: Reference[] = [];

vi.mock("@/lib/room-data", () => ({
  useRoomLinks: () => ({ web: WEB, refs: REFS, loading: false, error: undefined, refresh: vi.fn() }),
  useRoomAgents: () => ({ agents: [{ handle: "builder" }], loading: false, refresh: vi.fn() }),
}));
vi.mock("@/lib/autolinks", async (importActual) => ({
  ...(await importActual<typeof import("@/lib/autolinks")>()),
  useLinks: () => ({ tracker: "https://tracker.example/{id}" }),
}));

const { RoomLinks } = await import("@/components/links/room-links");

function renderLinks() {
  const handlers = { onOpenThread: vi.fn(), onOpenMessage: vi.fn() };
  render(<RoomLinks roomName="dependencies" {...handlers} />);
  return handlers;
}

describe("<RoomLinks />", () => {
  it("lists web links with their titles, and opens where each was posted", async () => {
    WEB = [
      { ...origin("m2", "builder", "2026-12-02T10:00:00Z", THREAD), url: "https://a.example/r", host: "a.example", title: "Retries" },
      { ...origin("m1", "carol", "2026-12-01T10:00:00Z"), url: "https://b.example/x", host: "b.example", title: null },
    ];
    REFS = [];
    const handlers = renderLinks();
    expect(screen.getByRole("link", { name: /Retries/ })).toHaveAttribute("href", "https://a.example/r");
    // A link with no title shows its address, once.
    expect(screen.getAllByText("b.example/x")).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: "Fix retries" }));
    expect(handlers.onOpenThread).toHaveBeenCalledWith(THREAD);
    await userEvent.click(screen.getByRole("button", { name: "Channel" }));
    expect(handlers.onOpenMessage).toHaveBeenCalledWith("m1");
  });

  it("lists references by scheme as the room last wrote them, opening those with an address", async () => {
    WEB = [];
    REFS = [
      { ...origin("m3", "carol", "2026-12-02T10:00:00Z"), scheme: "tracker", base: "tracker:1229", latest: "tracker:1229", messages: 2 },
      { ...origin("m4", "carol", "2026-12-01T10:00:00Z"), scheme: "figma", base: "figma:k2Lx", latest: "figma:k2Lx@v4", messages: 1 },
    ];
    renderLinks();
    await userEvent.click(screen.getByRole("tab", { name: /References/ }));
    const tracker = screen.getByRole("region", { name: "tracker" });
    expect(within(tracker).getByText("Opens in tracker.example")).toBeInTheDocument();
    expect(within(tracker).getByRole("link", { name: /1229/ })).toHaveAttribute("href", "https://tracker.example/1229");
    expect(within(tracker).getByText("2 messages")).toBeInTheDocument();
    const figma = screen.getByRole("region", { name: "figma" });
    expect(within(figma).getByText("No address set")).toBeInTheDocument();
    expect(within(figma).getByText("@v4")).toBeInTheDocument();
    expect(within(figma).queryByRole("link")).toBeNull();
  });

  it("says how links get here when the room has none", () => {
    WEB = [];
    REFS = [];
    renderLinks();
    expect(screen.getByText("No links in this room yet")).toBeInTheDocument();
  });
});
