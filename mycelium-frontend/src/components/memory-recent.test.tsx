// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { fireEvent, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { MemorySummary } from "@/lib/api";

vi.mock("@/lib/room-data", () => ({
  useRoomMemories: () => ({ memories: [], loading: false, refresh: () => {} }),
  useRoomRevalidate: () => () => {},
  useRoomUploads: () => ({ uploads: [], loading: false }),
}));

import { MemoryRecent } from "@/components/memory-recent";

const NOW = new Date(2026, 11, 9, 15, 0);
const at = (y: number, mo: number, d: number, h = 12) => new Date(y, mo, d, h, 0).toISOString();
const memory = (key: string, title: string, updated_at: string, by = "builder"): MemorySummary => ({
  key,
  title,
  version: 3,
  created_by: by,
  updated_by: by,
  updated_at,
});

const MEMORIES = [
  memory("decisions/release-cooldown", "Hold new releases for seven days", at(2026, 11, 9, 14)),
  memory("uploads/ci-log.png", "ci-log.png", at(2026, 11, 9, 13), "greg"),
  memory("uploads/lockfile-diff.png", "lockfile-diff.png", at(2026, 11, 9, 11), "greg"),
  memory("context/glossary", "Words we use", at(2025, 2, 3), "lead"),
];

function recent(onOpen = vi.fn()) {
  render(<MemoryRecent room="dependencies" memories={MEMORIES} onOpen={onOpen} now={NOW} />);
  return onOpen;
}

describe("<MemoryRecent />", () => {
  it("groups by when each last changed, with far-apart dates under one heading each", () => {
    recent();
    expect(screen.getByRole("region", { name: "Today" })).toHaveTextContent("Today3");
    expect(screen.getByRole("region", { name: "2025" })).toHaveTextContent("Words we use");
  });

  it("shows a memory's title, with its key one hover or focus away, on one line", async () => {
    const onOpen = recent();
    const row = screen.getByRole("button", { name: /Hold new releases for seven days/ });
    // The key, which [[ inserts, takes the title's place on hover or focus.
    expect(within(row).getByText("decisions/release-cooldown")).toBeInTheDocument();
    expect(row).toHaveAttribute("title", expect.stringContaining("Version 3"));
    await userEvent.click(row);
    expect(onOpen).toHaveBeenCalledWith("decisions/release-cooldown");
  });

  it("folds a group's uploads into one row that opens in place", async () => {
    recent();
    const today = screen.getByRole("region", { name: "Today" });
    expect(within(today).queryByText("uploads/ci-log.png")).toBeNull();
    await userEvent.click(within(today).getByRole("button", { name: /2 files/ }));
    // An upload's title is only its file name, so it shows its key.
    expect(within(today).getByText("uploads/ci-log.png")).toBeInTheDocument();
    expect(within(today).getByText("uploads/lockfile-diff.png")).toBeInTheDocument();
  });

  it("gives each row, uploads too, the menu a memory has everywhere", async () => {
    recent();
    fireEvent.contextMenu(screen.getByRole("button", { name: /Hold new releases/ }), { clientX: 10, clientY: 10 });
    expect(within(await screen.findByRole("menu")).getByRole("menuitem", { name: "Open" })).toBeInTheDocument();
    await userEvent.keyboard("{Escape}");

    await userEvent.click(screen.getByRole("button", { name: /2 files/ }));
    fireEvent.contextMenu(screen.getByRole("button", { name: /uploads\/lockfile-diff\.png/ }), { clientX: 10, clientY: 10 });
    expect(await screen.findByRole("menu")).toHaveTextContent("Copy link");
  });

  it("says so when the filter leaves nothing", () => {
    render(<MemoryRecent room="dependencies" memories={[]} onOpen={vi.fn()} now={NOW} />);
    expect(screen.getByText("No memories match.")).toBeInTheDocument();
  });
});
