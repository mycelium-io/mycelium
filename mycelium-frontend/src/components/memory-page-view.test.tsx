// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { act, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryDetail, type MemoryLike } from "@/components/memory-detail";
import { READY_WITHIN_MS } from "@/components/memory-page-view";

vi.mock("@/lib/api", () => ({
  fetchMemoryLinks: vi.fn(),
  fetchMemory: vi.fn(),
}));
vi.mock("@/lib/view-assets", () => ({
  loadViewAsset: vi.fn(async (name: string) => `window.${name} = {};`),
}));

import { fetchMemory, fetchMemoryLinks } from "@/lib/api";

const page: MemoryLike = {
  key: "views/open-by-holder",
  value: "",
  content_text: "Open tasks by holder, from [[status/holders]].\n\n```html\n<div id=\"chart\"></div>\n```",
  version: 2,
  created_by: "builder",
  meta: { view: "html", uses: "plot" },
};

function post(frame: HTMLIFrameElement | null, data: unknown, source: unknown = frame?.contentWindow) {
  act(() => {
    window.dispatchEvent(new MessageEvent("message", { data, source: source as Window }));
  });
}

describe("a view: html memory", () => {
  beforeEach(() => {
    vi.mocked(fetchMemoryLinks).mockResolvedValue({
      key: page.key,
      outbound: [{ target: "status/holders", kind: "wikilink", raw: "[[status/holders]]", resolved: true }],
      backlinks: [],
    });
    vi.mocked(fetchMemory).mockResolvedValue({
      key: "status/holders",
      value: "[]",
      content_text: '[{"who":"a","open":3}]',
      version: 1,
      created_by: "builder",
      updated_at: "2026-12-01T00:00:00Z",
    });
  });

  it("renders its page in a frame with scripts and nothing else", async () => {
    render(<MemoryDetail memory={page} roomName="r" />);
    const frame = await waitFor(() => screen.getByTitle("views/open-by-holder, a page") as HTMLIFrameElement);
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
    const doc = frame.getAttribute("srcdoc") ?? "";
    expect(doc).toContain("Content-Security-Policy");
    expect(doc).toContain('<div id="chart"></div>');
    expect(doc).toContain("window.d3 = {};");
    expect(doc).toContain("window.plot = {};");
    // The description stays prose above the page, links and all.
    expect(screen.getByText(/Open tasks by holder/)).toBeInTheDocument();
  });

  it("opens what the page asks for, and only when the page is the one asking", async () => {
    const onNavigate = vi.fn();
    render(<MemoryDetail memory={page} roomName="r" onNavigate={onNavigate} />);
    const frame = await waitFor(() => screen.getByTitle("views/open-by-holder, a page") as HTMLIFrameElement);

    post(frame, { type: "mycelium:open", key: "work/x" }, window);
    expect(onNavigate).not.toHaveBeenCalled();

    post(frame, { type: "mycelium:open", key: "work/x" });
    expect(onNavigate).toHaveBeenCalledWith("work/x");
  });

  it("sends the page its memory and what it links to once it's ready", async () => {
    render(<MemoryDetail memory={page} roomName="r" />);
    const frame = await waitFor(() => screen.getByTitle("views/open-by-holder, a page") as HTMLIFrameElement);
    const sent = vi.spyOn(frame.contentWindow as Window, "postMessage");
    await waitFor(() => expect(fetchMemory).toHaveBeenCalledWith("r", "status/holders"));

    post(frame, { type: "mycelium:ready" });
    await waitFor(() => expect(sent).toHaveBeenCalled());
    const [message, target] = sent.mock.calls[0] as [{ type: string; data: { memory: { key: string }; links: { key: string; text: string }[] } }, string];
    expect(target).toBe("*");
    expect(message.type).toBe("mycelium:data");
    expect(message.data.memory.key).toBe("views/open-by-holder");
    expect(message.data.links).toEqual([expect.objectContaining({ key: "status/holders", text: '[{"who":"a","open":3}]' })]);
  });

  describe("a page that leaves itself", () => {
    const OUTSIDE = /tried to load something outside the app/;
    const frameOf = () => waitFor(() => screen.getByTitle("views/open-by-holder, a page") as HTMLIFrameElement);

    it("stays when its own document loads again, as it does when the frame is moved or remounted", async () => {
      render(<MemoryDetail memory={page} roomName="r" />);
      const frame = await frameOf();
      vi.useFakeTimers();
      try {
        // jsdom loads the frame once by itself, running none of the page's
        // script, so nothing says ready for that load: say it here.
        post(frame, { type: "mycelium:ready" });
        // The page says it's ready as it parses, before or after the load.
        post(frame, { type: "mycelium:ready" });
        act(() => void frame.dispatchEvent(new Event("load")));
        act(() => void frame.dispatchEvent(new Event("load")));
        post(frame, { type: "mycelium:ready" });
        act(() => void vi.advanceTimersByTime(READY_WITHIN_MS + 100));
        expect(screen.queryByText(OUTSIDE)).toBeNull();
        expect(screen.getByTitle("views/open-by-holder, a page")).toBeInTheDocument();
      } finally {
        vi.useRealTimers();
      }
    });

    it("says so when a load brings no ready, the page having navigated away", async () => {
      render(<MemoryDetail memory={page} roomName="r" />);
      const frame = await frameOf();
      vi.useFakeTimers();
      try {
        act(() => void frame.dispatchEvent(new Event("load")));
        post(frame, { type: "mycelium:ready" });
        // The page navigates: the frame loads something that never says ready.
        act(() => void frame.dispatchEvent(new Event("load")));
        act(() => void vi.advanceTimersByTime(READY_WITHIN_MS + 100));
        expect(screen.getByText(OUTSIDE)).toBeInTheDocument();
      } finally {
        vi.useRealTimers();
      }
    });
  });

  it("is ordinary markdown under Raw", async () => {
    render(<MemoryDetail memory={page} roomName="r" />);
    await waitFor(() => screen.getByTitle("views/open-by-holder, a page"));
    act(() => screen.getByRole("button", { name: "Raw" }).click());
    expect(screen.queryByTitle("views/open-by-holder, a page")).toBeNull();
    expect(screen.getByText(/```html/)).toBeInTheDocument();
  });
});
