// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi, beforeEach } from "vitest";
import { MemoryDetail, type MemoryLike } from "@/components/memory-detail";

vi.mock("@/lib/api", () => ({
  fetchMemoryLinks: vi.fn(),
}));

import { fetchMemoryLinks } from "@/lib/api";

const memory: MemoryLike = {
  key: "context/overview",
  value: { text: "See [[decisions/db]]" },
  content_text: "See [[decisions/db]]",
  version: 1,
  created_by: "alice",
};

describe("MemoryDetail", () => {
  beforeEach(() => {
    vi.mocked(fetchMemoryLinks).mockResolvedValue({
      key: memory.key,
      outbound: [
        {
          target: "decisions/db",
          kind: "wikilink",
          raw: "[[decisions/db]]",
          resolved: true,
        },
      ],
      backlinks: [
        {
          target: memory.key,
          source: "plan/title",
          kind: "wikilink",
          raw: "[[context/overview]]",
          resolved: true,
        },
      ],
    });
  });

  it("reads in the prose layout only when the memory asks for it with view: prose", async () => {
    const { container, rerender } = render(<MemoryDetail memory={memory} roomName="demo" variant="page" />);
    await screen.findByText(/See/);
    expect(container.querySelector(".prose-reading")).toBeNull();
    rerender(<MemoryDetail memory={{ ...memory, meta: { view: "prose" } }} roomName="demo" variant="page" />);
    expect(container.querySelector(".markdown-body.prose-reading")).not.toBeNull();
  });

  it.each([
    ["its own page", { showKey: true }],
    ["a tab, which names it already", { showKey: true, named: true }],
    ["a task's thread", {}],
  ])("shows its whole key, folder and all, to copy, on %s", async (_where, props) => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    render(<MemoryDetail memory={memory} roomName="demo" variant="page" {...props} />);
    const key = screen.getByRole("button", { name: "Copy context/overview" });
    expect(key).toHaveTextContent("context/overview");
    await userEvent.click(key);
    expect(writeText).toHaveBeenCalledWith("context/overview");
  });

  it("copies the whole body as stored, even in Rendered mode, and says it copied", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.assign(navigator, { clipboard: { writeText } });
    const doc = { ...memory, content_text: "# Plan\n\nShip **behind** a switch.\n" };
    render(<MemoryDetail memory={doc} roomName="demo" variant="page" showKey renderedBody="Shipped." />);
    await userEvent.click(screen.getByRole("button", { name: "Copy memory" }));
    expect(writeText).toHaveBeenCalledWith("# Plan\n\nShip **behind** a switch.\n");
    expect(await screen.findByRole("button", { name: "Copied" })).toBeInTheDocument();
  });

  it("drops a body's first line under a lead that already shows it as the title", () => {
    const task = { ...memory, key: "work/ship-it", value: "# Ship it\n\nBehind a switch first.", content_text: undefined };
    render(<MemoryDetail memory={task} roomName="demo" variant="page" lead={<h1>Ship it</h1>} title="Ship it" />);
    expect(screen.getAllByText("Ship it")).toHaveLength(1);
    expect(screen.getByText("Behind a switch first.")).toBeInTheDocument();
  });

  it("lists each linked memory once, under the way it links", async () => {
    const onNavigate = vi.fn();
    render(<MemoryDetail memory={memory} roomName="demo" variant="page" onNavigate={onNavigate} />);
    await screen.findByText("Referenced by");
    // Once in the Links list; the body's own [[decisions/db]] is the other.
    expect(screen.getAllByRole("button", { name: /decisions\/db/ })).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: /plan\/title/ })).toHaveLength(1);
    expect(screen.queryByText("Related")).not.toBeInTheDocument();
  });

  it("draws no warning banner over a memory nothing links to", async () => {
    // An unlinked memory is the normal state of a note somebody just wrote, and
    // a broken link is already marked on the link itself — in the body and in
    // the Links list. Neither earns a warning banner over the body.
    vi.mocked(fetchMemoryLinks).mockResolvedValue({
      key: memory.key,
      outbound: [],
      backlinks: [],
    });
    render(<MemoryDetail memory={memory} roomName="demo" variant="page" />);
    expect(await screen.findByRole("button", { name: "Raw" })).toBeInTheDocument();
    expect(screen.queryByRole("status")).not.toBeInTheDocument();
  });

  it("uses renderedBody in Rendered mode", async () => {
    render(
      <MemoryDetail
        memory={{ ...memory, content_text: "Original body" }}
        variant="page"
        renderedBody="Expanded body with inlined glossary."
      />,
    );
    expect(await screen.findByText(/Expanded body with inlined glossary/)).toBeInTheDocument();
    expect(screen.queryByText("Original body")).not.toBeInTheDocument();
  });

  it("does not show Format JSON for markdown raw body", async () => {
    const user = userEvent.setup();
    render(<MemoryDetail memory={memory} roomName="demo" />);
    await user.click(screen.getByRole("button", { name: "Raw" }));
    expect(screen.queryByRole("button", { name: /format json/i })).not.toBeInTheDocument();
  });

  it("pretty-prints JSON already in the raw body", async () => {
    const user = userEvent.setup();
    const jsonMemory: MemoryLike = {
      key: "data/config",
      value: { text: '{"enabled":true,"ports":[8080]}' },
      content_text: '{"enabled":true,"ports":[8080]}',
      version: 1,
      created_by: "alice",
    };
    render(<MemoryDetail memory={jsonMemory} roomName="demo" />);
    await user.click(screen.getByRole("button", { name: "Raw" }));
    await user.click(screen.getByRole("button", { name: /pretty-print json/i }));
    const pre = document.querySelector("pre");
    expect(pre?.textContent).toContain('"enabled": true');
    expect(pre?.textContent).toContain('"ports"');
    expect(pre?.textContent).not.toContain('"key":');
    expect(pre?.textContent).not.toContain('"version":');
  });
});
