// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { renderWithSWR } from "@/test/swr";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryPanel } from "@/components/memory-panel";

const push = vi.fn();

vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

vi.mock("next/link", () => ({
  default: ({
    children,
    href,
    ...props
  }: {
    children: React.ReactNode;
    href: string;
  }) => (
    <a href={href} {...props}>
      {children}
    </a>
  ),
}));

const limits = vi.hoisted(() => ({ max: 5000 }));
vi.mock("@/lib/api", () => ({
  get MEMORIES_MAX() {
    return limits.max;
  },
  fetchMemorySummaries: vi.fn(),
  fetchMemory: vi.fn(),
  searchMemories: vi.fn(),
  deleteMemory: vi.fn(),
}));

vi.mock("@/lib/clipboard", () => ({
  copyText: vi.fn(async () => undefined),
  absoluteUrl: (path: string) => `http://app${path}`,
}));

import { deleteMemory, fetchMemory, fetchMemorySummaries, type Memory } from "@/lib/api";
import { copyText } from "@/lib/clipboard";
import { memoryEditPending } from "@/lib/memory-edit-request";
import { summaryOf } from "@/test/memory-summary";

/** The room holds `memories`: the list names them, and each is read by its key. */
const listed = (memories: Omit<Memory, "file_path">[]) => {
  vi.mocked(fetchMemorySummaries).mockResolvedValue(memories.map(summaryOf));
  vi.mocked(fetchMemory).mockImplementation(
    async (_room, key) => (memories.find((m) => m.key === key) as Memory | undefined) ?? null,
  );
};

const treeMemory = {
  key: "decisions/ship-it",
  value: { text: "## Ship it\n\nWe agreed to **ship** on Friday." },
  content_text: "Ship it",
  version: 3,
  created_by: "alice",
  updated_by: "bob",
  updated_at: "2026-01-01T00:00:00Z",
  tags: ["consensus"],
};

// The tree opens folded to its namespaces, so reveal the folder before the leaf.
const expandDecisions = async () => {
  fireEvent.click(await screen.findByText("decisions"));
};

describe("<MemoryPanel /> count", () => {
  afterEach(() => {
    limits.max = 5000;
  });

  it("counts every memory it holds", async () => {
    listed([treeMemory, { ...treeMemory, key: "agents/scout" }]);
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={vi.fn()} />);
    expect(await screen.findByText(/^2 memories/)).toBeInTheDocument();
  });

  it("says it holds only the newest when the room reaches the cap", async () => {
    limits.max = 2;
    listed([treeMemory, { ...treeMemory, key: "agents/scout" }]);
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={vi.fn()} />);
    expect(await screen.findByText(/^Newest 2 memories \(↵ searches them all\)/)).toBeInTheDocument();
  });
});

describe("<MemoryPanel /> opening a memory", () => {
  beforeEach(() => {
    listed([treeMemory]);
  });

  it("opens a picked memory in the room's tabs; the panel only lists", async () => {
    const onOpenMemory = vi.fn();
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={onOpenMemory} />);
    await expandDecisions();

    fireEvent.click(await screen.findByText("Ship it"));

    expect(onOpenMemory).toHaveBeenCalledWith("decisions/ship-it");
  });

  it("names a memory by its title, with its key in the same row for hover and focus", async () => {
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={vi.fn()} />);
    await expandDecisions();
    const title = await screen.findByText("Ship it");
    const row = title.closest<HTMLElement>("[style]")!;
    // The key is what [[ inserts; it takes the title's place on hover or focus.
    expect(row).toHaveTextContent("decisions/ship-it");
    expect(row.style.height).toBe("22px");
  });

  it("keeps the view switch above the list, so scrolling the list never hides it", async () => {
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={vi.fn()} />);
    await expandDecisions();
    const recent = screen.getByRole("button", { name: "Recent" });
    // The list is the box that scrolls (FadeScroll's `overflow-y-auto`).
    const list = (await screen.findByText("Ship it")).closest(".overflow-y-auto");
    expect(list).not.toBeNull();
    expect(list!.contains(recent)).toBe(false);
  });

  it("skips drawing a row off screen, holding its 22px so the scrollbar stays put", async () => {
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={vi.fn()} />);
    await expandDecisions();
    const row = (await screen.findByText("Ship it")).closest<HTMLElement>("[style]")!;
    expect(row.style.height).toBe("22px");
    expect(row).toHaveClass("[content-visibility:auto]", "[contain-intrinsic-block-size:auto_22px]");
  });

  it("opens a memory arrived at from search, and says it's done", async () => {
    const onOpenMemory = vi.fn();
    const onFocusConsumed = vi.fn();
    renderWithSWR(
      <MemoryPanel
        roomName="demo"
        onOpenMemory={onOpenMemory}
        focusKey="context/off-tree"
        onFocusConsumed={onFocusConsumed}
      />,
    );

    await waitFor(() => expect(onOpenMemory).toHaveBeenCalledWith("context/off-tree"));
    expect(onFocusConsumed).toHaveBeenCalled();
  });

  it("only reveals a memory the room already opened from a link", async () => {
    // A `[[link]]` in chat opens the memory in the room's tabs itself; the
    // tree's part is to unfold its folder and mark it.
    const onOpenMemory = vi.fn();
    const { rerender } = renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={onOpenMemory} />);
    // The tree opens folded to its namespaces.
    await screen.findByText("decisions");
    expect(screen.queryByText("Ship it")).not.toBeInTheDocument();

    rerender(
      <MemoryPanel
        roomName="demo"
        onOpenMemory={onOpenMemory}
        focusMemory={{ key: "decisions/ship-it", nonce: 1 }}
        activeKey="decisions/ship-it"
      />,
    );

    expect(await screen.findByText("Ship it")).toBeInTheDocument();
    expect(onOpenMemory).not.toHaveBeenCalled();
  });
});

describe("<MemoryPanel /> preview hovercard", () => {
  beforeEach(() => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    listed([treeMemory]);
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  const hoverRow = async () => {
    await expandDecisions();
    const row = (await screen.findByText("Ship it")).closest("div")!;
    fireEvent.mouseEnter(row);
    return row;
  };

  it("opens a preview of the memory body after the hover delay", async () => {
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={vi.fn()} />);
    const row = await hoverRow();

    expect(screen.queryByTestId("memory-preview-card")).toBeNull();
    await act(async () => { vi.advanceTimersByTime(400); });

    const card = screen.getByTestId("memory-preview-card");
    expect(card).toHaveTextContent("Ship it");
    expect(card).toHaveTextContent("We agreed to ship on Friday.");
    expect(card).toHaveTextContent("v3");
    expect(card).toHaveTextContent("bob");
    expect(row).toBeInTheDocument();
  });

  it("does not open when the pointer leaves before the delay elapses", async () => {
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={vi.fn()} />);
    const row = await hoverRow();

    await act(async () => { vi.advanceTimersByTime(200); });
    fireEvent.mouseLeave(row);
    await act(async () => { vi.advanceTimersByTime(400); });

    expect(screen.queryByTestId("memory-preview-card")).toBeNull();
  });

  it("closes the preview once the pointer leaves the row", async () => {
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={vi.fn()} />);
    const row = await hoverRow();
    await act(async () => { vi.advanceTimersByTime(400); });
    expect(screen.getByTestId("memory-preview-card")).toBeInTheDocument();

    fireEvent.mouseLeave(row);
    expect(screen.queryByTestId("memory-preview-card")).toBeNull();
  });

  it("closes the preview when the row is clicked open", async () => {
    const onOpenMemory = vi.fn();
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={onOpenMemory} />);
    await hoverRow();
    await act(async () => { vi.advanceTimersByTime(400); });

    // The card shows the title too; click the row's.
    const inRow = screen.getAllByText("Ship it").find((el) => !el.closest('[data-testid="memory-preview-card"]'))!;
    fireEvent.click(inRow);
    expect(onOpenMemory).toHaveBeenCalledWith("decisions/ship-it");
    expect(screen.queryByTestId("memory-preview-card")).toBeNull();
  });
});

describe("<MemoryPanel /> right-click", () => {
  beforeEach(() => {
    listed([treeMemory]);
    vi.mocked(copyText).mockClear();
    vi.mocked(deleteMemory).mockReset().mockResolvedValue(undefined);
  });

  const openMenu = async () => {
    await expandDecisions();
    fireEvent.contextMenu(await screen.findByText("Ship it"));
  };

  it("copies the command an agent runs to read the memory", async () => {
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={vi.fn()} />);
    await openMenu();
    fireEvent.click(await screen.findByText("Copy as"));
    fireEvent.click(await screen.findByText("Command for an agent"));
    expect(copyText).toHaveBeenCalledWith("mycelium memory get decisions/ship-it --room demo");
  });

  it("opens the memory to edit it", async () => {
    const onOpenMemory = vi.fn();
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={onOpenMemory} />);
    await openMenu();
    fireEvent.click(await screen.findByText("Edit"));
    expect(onOpenMemory).toHaveBeenCalledWith("decisions/ship-it");
    expect(memoryEditPending("decisions/ship-it")).toBe(true);
  });

  it("asks before deleting, and deletes only on the yes", async () => {
    renderWithSWR(<MemoryPanel roomName="demo" onOpenMemory={vi.fn()} />);
    await openMenu();
    fireEvent.click(await screen.findByText("Delete…"));
    expect(await screen.findByText("Delete this memory?")).toBeInTheDocument();
    expect(deleteMemory).not.toHaveBeenCalled();

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    await waitFor(() => expect(deleteMemory).toHaveBeenCalledWith("demo", "decisions/ship-it"));
  });
});
