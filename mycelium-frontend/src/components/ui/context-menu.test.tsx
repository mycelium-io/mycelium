// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { ContextMenu, ContextMenuContent, ContextMenuGroups, ContextMenuItem, ContextMenuTrigger } from "./context-menu";

function Row({ onRename = () => {} }: { onRename?: () => void }) {
  return (
    <ContextMenu>
      <ContextMenuTrigger>
        <div data-testid="row">dependencies</div>
      </ContextMenuTrigger>
      <ContextMenuContent>
        <ContextMenuItem onClick={onRename}>Rename</ContextMenuItem>
      </ContextMenuContent>
    </ContextMenu>
  );
}

describe("<ContextMenu />", () => {
  afterEach(() => window.getSelection()?.removeAllRanges());

  it("opens on right-click and runs the item picked", async () => {
    const onRename = vi.fn();
    render(<Row onRename={onRename} />);
    expect(screen.queryByText("Rename")).not.toBeInTheDocument();

    fireEvent.contextMenu(screen.getByTestId("row"), { clientX: 10, clientY: 10 });
    fireEvent.click(await screen.findByText("Rename"));
    expect(onRename).toHaveBeenCalledOnce();
  });

  it("renders its row in place, adding no element around it", () => {
    const { container } = render(<Row />);
    expect(container.firstElementChild).toBe(screen.getByTestId("row"));
  });

  function select(el: HTMLElement) {
    const range = document.createRange();
    range.selectNodeContents(el);
    window.getSelection()?.addRange(range);
  }

  it("leaves the browser's own menu to text selected inside the row", async () => {
    render(<Row />);
    const row = screen.getByTestId("row");
    select(row);

    fireEvent.mouseDown(row, { button: 2 });
    fireEvent.contextMenu(row, { clientX: 10, clientY: 10 });
    await waitFor(() => expect(screen.queryByText("Rename")).not.toBeInTheDocument());
  });

  it("opens on a right-click on a word, which a Mac selects as the click lands", async () => {
    render(<Row />);
    const row = screen.getByTestId("row");
    // Nothing selected when the button goes down; the press selects the word.
    fireEvent.mouseDown(row, { button: 2 });
    select(row);
    fireEvent.contextMenu(row, { clientX: 10, clientY: 10 });

    expect(await screen.findByText("Rename")).toBeInTheDocument();
    expect(window.getSelection()?.isCollapsed ?? true).toBe(true);
  });

  it("leaves a selection to the browser's menu when the menu is opened from the keyboard", async () => {
    render(<Row />);
    const row = screen.getByTestId("row");
    // A right-click on a word earlier, then the Menu key over a selection:
    // the earlier press says nothing about this one.
    fireEvent.mouseDown(row, { button: 2 });
    fireEvent.contextMenu(row, { clientX: 10, clientY: 10 });
    fireEvent.keyDown(document.activeElement ?? row, { key: "Escape" });
    await waitFor(() => expect(screen.queryByText("Rename")).not.toBeInTheDocument());
    select(row);
    fireEvent.contextMenu(row, { clientX: 10, clientY: 10 });
    await waitFor(() => expect(screen.queryByText("Rename")).not.toBeInTheDocument());
    expect(window.getSelection()?.isCollapsed).toBe(false);
  });

  it("opens on a Ctrl-click on a word the same way", async () => {
    render(<Row />);
    const row = screen.getByTestId("row");
    fireEvent.mouseDown(row, { button: 0, ctrlKey: true });
    select(row);
    fireEvent.contextMenu(row, { clientX: 10, clientY: 10 });
    expect(await screen.findByText("Rename")).toBeInTheDocument();
  });
});

describe("<ContextMenuGroups />", () => {
  it("keeps one order, open to delete, with a line only between groups that have items", async () => {
    render(
      <ContextMenu>
        <ContextMenuTrigger>
          <div data-testid="row">dependencies</div>
        </ContextMenuTrigger>
        <ContextMenuContent>
          {/* Given out of order, and with an empty group. */}
          <ContextMenuGroups
            remove={<ContextMenuItem>Delete…</ContextMenuItem>}
            change={<>{false}</>}
            copy={<ContextMenuItem>Copy link</ContextMenuItem>}
            open={<ContextMenuItem>Open</ContextMenuItem>}
          />
        </ContextMenuContent>
      </ContextMenu>,
    );
    fireEvent.contextMenu(screen.getByTestId("row"), { clientX: 10, clientY: 10 });
    const menu = await screen.findByRole("menu");
    const drawn = [...menu.querySelectorAll('[role="menuitem"], [role="separator"]')].map((el) =>
      el.getAttribute("role") === "separator" ? "—" : el.textContent,
    );
    expect(drawn).toEqual(["Open", "—", "Copy link", "—", "Delete…"]);
  });

  it("says an item's hint on hover, even when the item is disabled", async () => {
    render(
      <ContextMenu>
        <ContextMenuTrigger>
          <div data-testid="row">dependencies</div>
        </ContextMenuTrigger>
        <ContextMenuContent>
          <ContextMenuItem disabled hint="Not here.">
            Copy path
          </ContextMenuItem>
        </ContextMenuContent>
      </ContextMenu>,
    );
    fireEvent.contextMenu(screen.getByTestId("row"), { clientX: 10, clientY: 10 });
    const item = await screen.findByRole("menuitem", { name: "Copy path" });
    await userEvent.hover(item.parentElement as HTMLElement);
    expect(await screen.findByRole("tooltip")).toHaveTextContent("Not here.");
  });
});
