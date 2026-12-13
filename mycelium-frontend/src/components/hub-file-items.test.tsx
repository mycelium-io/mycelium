// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Copy path and Show in Finder, on a hub on this computer, on one elsewhere,
// and outside the desktop app.

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { SWRConfig } from "swr";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { CopyPathItem, ShowInFileManagerItem } from "@/components/hub-file-items";
import { ContextMenu, ContextMenuContent, ContextMenuTrigger } from "@/components/ui/context-menu";
import { NO_ANSWER_HINT, NOT_HERE_HINT, OUTSIDE_APP_HINT, uploadFile, type HubFile } from "@/lib/hub-files";

const memory: HubFile = { kind: "memory", room: "dependencies", key: "work/add-search" };
const writeText = vi.fn<(text: string) => Promise<void>>(async () => {});

function app(local: boolean) {
  const invoke = vi.fn(async (cmd: string, args?: { file: HubFile }) => {
    if (cmd === "hub_files") return { local, file_manager: "Finder" };
    if (cmd === "hub_file_path") return `/Users/me/.mycelium/rooms/${args?.file.room}/work/add-search.md`;
    if (cmd === "reveal_hub_file") return null;
    throw new Error(`unexpected ${cmd}`);
  });
  vi.stubGlobal("__TAURI_INTERNALS__", { invoke });
  return invoke;
}

async function openMenu() {
  render(
    <SWRConfig value={{ provider: () => new Map() }}>
      <ContextMenu>
        <ContextMenuTrigger>
          <div>work/add-search</div>
        </ContextMenuTrigger>
        <ContextMenuContent>
          <CopyPathItem file={memory} />
          <ShowInFileManagerItem file={memory} />
        </ContextMenuContent>
      </ContextMenu>
    </SWRConfig>,
  );
  fireEvent.contextMenu(screen.getByText("work/add-search"));
  return screen.findByRole("menu");
}

beforeEach(() => {
  writeText.mockClear();
  Object.defineProperty(navigator, "clipboard", { configurable: true, value: { writeText } });
});
afterEach(() => vi.unstubAllGlobals());

describe("Copy path and Show in Finder", () => {
  it("copies the file's path and shows it in Finder on a hub on this computer", async () => {
    const invoke = app(true);
    await openMenu();
    await waitFor(() => expect(screen.getByRole("menuitem", { name: "Show in Finder" })).not.toHaveAttribute("data-disabled"));
    fireEvent.click(screen.getByRole("menuitem", { name: "Path" }));
    await waitFor(() => expect(writeText).toHaveBeenCalledWith("/Users/me/.mycelium/rooms/dependencies/work/add-search.md"));
    expect(invoke).toHaveBeenCalledWith("hub_file_path", { file: memory });

    fireEvent.contextMenu(screen.getByText("work/add-search"));
    fireEvent.click(await screen.findByRole("menuitem", { name: "Show in Finder" }));
    await waitFor(() => expect(invoke).toHaveBeenCalledWith("reveal_hub_file", { file: memory }));
  });

  it("disables both when the hub's files aren't on this computer, and says why on hover", async () => {
    const invoke = app(false);
    await openMenu();
    const copy = () => screen.getByRole("menuitem", { name: "Path" });
    // Once the app has answered, the item sits in the hint's wrapper.
    await waitFor(() => expect(copy().parentElement?.tagName).toBe("SPAN"));
    expect(copy()).toHaveAttribute("data-disabled");
    expect(screen.getByRole("menuitem", { name: "Show in Finder" })).toHaveAttribute("data-disabled");
    await userEvent.hover(copy().parentElement as HTMLElement);
    expect(await screen.findByRole("tooltip")).toHaveTextContent(NOT_HERE_HINT);
    expect(invoke).not.toHaveBeenCalledWith("hub_file_path", expect.anything());
  });

  it("disables both and says nothing while the app hasn't answered", async () => {
    vi.stubGlobal("__TAURI_INTERNALS__", { invoke: () => new Promise(() => {}) });
    await openMenu();
    const copy = screen.getByRole("menuitem", { name: "Path" });
    expect(copy).toHaveAttribute("data-disabled");
    expect(copy.parentElement?.tagName).not.toBe("SPAN");
  });

  it("says the app didn't answer when asking it failed", async () => {
    vi.stubGlobal("__TAURI_INTERNALS__", { invoke: async () => Promise.reject(new Error("refused")) });
    await openMenu();
    const copy = () => screen.getByRole("menuitem", { name: "Path" });
    await waitFor(() => expect(copy().parentElement?.tagName).toBe("SPAN"));
    await userEvent.hover(copy().parentElement as HTMLElement);
    expect(await screen.findByRole("tooltip")).toHaveTextContent(NO_ANSWER_HINT);
  });

  it("disables both outside the desktop app", async () => {
    await openMenu();
    const copy = screen.getByRole("menuitem", { name: "Path" });
    expect(copy).toHaveAttribute("data-disabled");
    await userEvent.hover(copy.parentElement as HTMLElement);
    expect(await screen.findByRole("tooltip")).toHaveTextContent(OUTSIDE_APP_HINT);
  });
});

describe("an upload's file", () => {
  it("is named by the room in its address and its hash", () => {
    expect(uploadFile({ url: "/api/rooms/check%20out/uploads/a.png/raw", sha256: "ab" })).toEqual({
      kind: "upload",
      room: "check out",
      sha256: "ab",
    });
    expect(uploadFile({ url: "/somewhere/else", sha256: "ab" })).toBeNull();
  });
});
