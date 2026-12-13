// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// A memory has one right-click menu, the same in the Memory rail, as a
// `[[link]]` in a message, and as a tab.

import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/room-data", () => ({
  useRoomMemories: () => ({ memories: [], loading: false, refresh: () => {} }),
  useRoomRevalidate: () => () => {},
  // One image the room keeps, for an upload's record in the rail.
  useRoomUploads: (room: string) => ({
    uploads: room
      ? [{ key: "uploads/shot.png", kind: "image", url: "/api/rooms/dependencies/uploads/shot.png/raw", sha256: "a" }]
      : [],
    loading: false,
  }),
}));

import { MarkdownContent } from "@/components/markdown-content";
import { MemoryMenu } from "@/components/menus/memory-menu";

async function itemsOn(el: HTMLElement): Promise<string[]> {
  fireEvent.contextMenu(el, { clientX: 10, clientY: 10 });
  const menu = await screen.findByRole("menu");
  return [...menu.querySelectorAll('[role="menuitem"], [role="separator"]')].map((m) =>
    m.getAttribute("role") === "separator" ? "—" : (m.textContent ?? "").trim(),
  );
}

describe("a memory's menu", () => {
  it("is the same in the rail and as a link in a message", async () => {
    const { unmount } = render(
      <MemoryMenu room="dependencies" memoryKey="decisions/launch" onOpen={() => {}}>
        <div>launch row</div>
      </MemoryMenu>,
    );
    const rail = await itemsOn(screen.getByText("launch row"));
    unmount();

    render(
      <MarkdownContent room="dependencies" onLinkClick={() => {}}>
        {"see [[decisions/launch]]"}
      </MarkdownContent>,
    );
    const inMessage = await itemsOn(screen.getByRole("button", { name: /decisions\/launch/ }));

    expect(inMessage).toEqual(rail);
    expect(rail).toEqual([
      "Open",
      "Edit",
      "Open full page",
      "—",
      "Copy link",
      "Copy as",
      "—",
      expect.stringMatching(/^Show in /),
      "—",
      "Delete…",
    ]);
  });

  it("keeps every other copy under Copy as, the path among them", async () => {
    render(
      <MemoryMenu room="dependencies" memoryKey="decisions/launch" onOpen={() => {}}>
        <div>launch row</div>
      </MemoryMenu>,
    );
    await itemsOn(screen.getByText("launch row"));
    fireEvent.click(screen.getByText("Copy as"));
    const sub = (await screen.findAllByRole("menu")).at(-1) as HTMLElement;
    expect(within(sub).getAllByRole("menuitem").map((m) => m.textContent?.trim())).toEqual([
      "Key",
      "[[link]]",
      "Path",
      "Command for an agent",
    ]);
  });

  it("puts what a place adds above it, like a tab's Close", async () => {
    render(
      <MemoryMenu room="dependencies" memoryKey="decisions/launch" before={<button role="menuitem">Close</button>}>
        <div>launch tab</div>
      </MemoryMenu>,
    );
    const items = await itemsOn(screen.getByText("launch tab"));
    expect(items.slice(0, 3)).toEqual(["Close", "—", "Open full page"]);
    expect(within(screen.getByRole("menu")).getByRole("menuitem", { name: "Delete…" })).toBeInTheDocument();
  });

  it("starts with Copy image for an image the room keeps, and only for an image", async () => {
    const { unmount } = render(
      <MemoryMenu room="dependencies" memoryKey="uploads/shot.png" onOpen={() => {}}>
        <div>shot row</div>
      </MemoryMenu>,
    );
    const items = await itemsOn(screen.getByText("shot row"));
    expect(items[0]?.replace(/⌘C|Ctrl\+C/, "")).toBe("Copy image");
    expect(items[1]).toBe("—");
    unmount();

    render(
      <MemoryMenu room="dependencies" memoryKey="decisions/launch" onOpen={() => {}}>
        <div>launch row</div>
      </MemoryMenu>,
    );
    expect((await itemsOn(screen.getByText("launch row")))[0]).toBe("Open");
  });
});
