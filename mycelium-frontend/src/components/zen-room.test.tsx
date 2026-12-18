// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

const push = vi.fn();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

// The room's views are drawn as they are elsewhere; here each is a stand-in
// that says what it was given, and opens what zen asks it to.
const seen = vi.hoisted(() => ({ stream: {} as Record<string, unknown>, rooms: {} as Record<string, unknown> }));
vi.mock("@/components/event-stream", () => ({
  EventStream: (props: { onOpenMemory: (k: string) => void; onOpenThread: (e: string) => void }) => {
    seen.stream = props;
    return (
      <div data-testid="chat">
        <button onClick={() => props.onOpenMemory("work/npm-ci-nightly")}>open a memory</button>
        <button onClick={() => props.onOpenThread("urn:e:t1")}>open a thread</button>
      </div>
    );
  },
}));
vi.mock("@/components/room-chat-box", () => ({ RoomChatBox: () => <textarea aria-label="composer" /> }));
vi.mock("@/components/rooms-sidebar", () => ({
  RoomsSidebar: (props: Record<string, unknown>) => {
    seen.rooms = props;
    return <div>rooms list</div>;
  },
}));
vi.mock("@/components/room-inspector", () => ({
  RoomInspector: ({ tab }: { tab: string }) => <div>room panel on {tab}</div>,
}));
vi.mock("@/components/memory-view", () => ({ MemoryView: ({ memoryKey }: { memoryKey: string }) => <div>memory {memoryKey}</div> }));
vi.mock("@/components/thread-view", () => ({ ThreadView: () => <div>a thread</div> }));
vi.mock("@/lib/room-data", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/room-data")>()),
  useRoomThreads: () => new Map([["urn:e:t1", { title: "Rotate the CI tokens" }]]),
}));

import { KeymapProvider } from "@/components/keymap-provider";
import { TooltipProvider } from "@/components/ui/tooltip";
import { ZEN_TITLE_MS, ZenRoom } from "@/components/zen-room";
import { ZEN_EVENT, ZEN_LEAVE_MS } from "@/lib/zen";

function zen() {
  return render(
    <KeymapProvider>
      <TooltipProvider>
        <ZenRoom roomName="dependencies" />
      </TooltipProvider>
    </KeymapProvider>,
  );
}

const card = (side: "left" | "right") => document.querySelector(`[data-edge="${side}"]`) as HTMLElement;
const isOpen = (side: "left" | "right") => card(side).hasAttribute("data-open");
const press = (key: string, init: KeyboardEventInit = {}) => fireEvent.keyDown(document.body, { key, ...init });

beforeEach(() => push.mockClear());
afterEach(() => vi.useRealTimers());

describe("<ZenRoom />", () => {
  it("is just the chat and composer, without the board's recent work", () => {
    zen();
    expect(screen.getByTestId("chat")).toBeInTheDocument();
    expect(screen.getByLabelText("composer")).toBeInTheDocument();
    expect(seen.stream.activity).toBe(false);
    expect(isOpen("left")).toBe(false);
    expect(isOpen("right")).toBe(false);
  });

  it("shows the room's name and the way out as it opens, then lets them fade", () => {
    vi.useFakeTimers();
    zen();
    const title = screen.getByRole("button", { name: "dependencies" });
    expect(title).toHaveAttribute("data-arrived");
    act(() => vi.advanceTimersByTime(ZEN_TITLE_MS));
    expect(title).not.toHaveAttribute("data-arrived");
    expect(screen.getByRole("link", { name: /Leave zen/ })).toHaveAttribute("href", "/room/dependencies");
  });

  it("brings a card in from the edge the pointer goes to, and takes it away when the pointer leaves", () => {
    zen();
    fireEvent.mouseEnter(document.querySelector('[data-edge-zone="rooms"]')!);
    expect(isOpen("left")).toBe(true);
    fireEvent.mouseLeave(card("left"));
    expect(isOpen("left")).toBe(false);
    fireEvent.mouseEnter(document.querySelector('[data-edge-zone="room"]')!);
    expect(isOpen("right")).toBe(true);
  });

  it("pins each card with the rails' own keys, and opens the room's at Memory", () => {
    zen();
    press("b", { code: "KeyB", altKey: true });
    expect(isOpen("left")).toBe(true);
    press("b", { code: "KeyB", altKey: true });
    expect(isOpen("left")).toBe(false);
    press("\\", { code: "Backslash" });
    expect(isOpen("right")).toBe(true);
    press("Escape");
    expect(isOpen("right")).toBe(false);
    press("m", { code: "KeyM", altKey: true });
    expect(isOpen("right")).toBe(true);
    expect(screen.getByText("room panel on memory")).toBeInTheDocument();
  });

  it("opens rooms in zen from its rooms list", () => {
    zen();
    const href = seen.rooms.roomHref as (room: string) => string;
    expect(href("timetable")).toBe("/room/timetable/zen");
  });

  it("peeks a memory or thread in beside the chat, full screen on ask, and steps back out on Esc", () => {
    zen();
    fireEvent.click(screen.getByRole("button", { name: "open a memory" }));
    const peek = screen.getByRole("complementary", { name: "work/npm-ci-nightly" });
    expect(screen.getByText("memory work/npm-ci-nightly")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Full screen" }));
    expect(peek).toHaveAttribute("data-wide");
    press("Escape");
    expect(peek).not.toHaveAttribute("data-wide");
    press("Escape");
    expect(screen.queryByRole("complementary")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "open a thread" }));
    expect(screen.getByRole("complementary", { name: "Rotate the CI tokens" })).toBeInTheDocument();
  });

  it("goes back to the room on its key, the View menu or Leave zen, once the chat has eased out", () => {
    vi.useFakeTimers();
    zen();
    press("z", { code: "KeyZ", altKey: true });
    expect(push).not.toHaveBeenCalled();
    act(() => vi.advanceTimersByTime(ZEN_LEAVE_MS));
    expect(push).toHaveBeenCalledWith("/room/dependencies");
    push.mockClear();
    act(() => void window.dispatchEvent(new Event(ZEN_EVENT)));
    act(() => vi.advanceTimersByTime(ZEN_LEAVE_MS));
    expect(push).toHaveBeenCalledWith("/room/dependencies");
    push.mockClear();
    fireEvent.click(screen.getByRole("link", { name: /Leave zen/ }));
    act(() => vi.advanceTimersByTime(ZEN_LEAVE_MS));
    expect(push).toHaveBeenCalledWith("/room/dependencies");
  });
});
