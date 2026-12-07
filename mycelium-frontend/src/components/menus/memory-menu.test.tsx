// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// A memory has one right-click menu, the same in the Memory rail, as a
// `[[link]]` in a message, and as a tab.

import { fireEvent, render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/room-data", () => ({
  useRoomMemories: () => ({ memories: [], loading: false, refresh: () => {} }),
  useRoomRevalidate: () => () => {},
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
      <MemoryMenu room="checkout" memoryKey="decisions/launch" onOpen={() => {}}>
        <div>launch row</div>
      </MemoryMenu>,
    );
    const rail = await itemsOn(screen.getByText("launch row"));
    unmount();

    render(
      <MarkdownContent room="checkout" onLinkClick={() => {}}>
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
      "Copy key",
      "Copy as [[link]]",
      "Copy link",
      "Copy command for an agent",
      "—",
      "Copy path",
      expect.stringMatching(/^Show in /),
      "—",
      "Delete…",
    ]);
  });

  it("puts what a place adds above it, like a tab's Close", async () => {
    render(
      <MemoryMenu room="checkout" memoryKey="decisions/launch" before={<button role="menuitem">Close</button>}>
        <div>launch tab</div>
      </MemoryMenu>,
    );
    const items = await itemsOn(screen.getByText("launch tab"));
    expect(items.slice(0, 3)).toEqual(["Close", "—", "Open full page"]);
    expect(within(screen.getByRole("menu")).getByRole("menuitem", { name: "Delete…" })).toBeInTheDocument();
  });
});
