// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { DownloadsList, DownloadsTray, overallProgress, rowDetail } from "@/components/downloads/downloads-tray";
import type { DownloadItem } from "@/lib/downloads";

const MB = 1024 * 1024;
const row = (over: Partial<DownloadItem>): DownloadItem => ({
  id: 1,
  kind: "file",
  name: "plan.pdf",
  state: "active",
  received: 0,
  total: null,
  canCancel: false,
  canRetry: false,
  ...over,
});

function actions() {
  return {
    cancel: vi.fn(async () => {}),
    retry: vi.fn(async () => {}),
    reveal: vi.fn(async () => {}),
    clear: vi.fn(async () => {}),
    restart: vi.fn(async () => {}),
  };
}

describe("a downloads row", () => {
  it("says how far along it is, that it's done, or why it failed", () => {
    expect(rowDetail(row({ received: 2 * MB, total: 8 * MB }))).toBe("2.0 MB of 8.0 MB");
    expect(rowDetail(row({ kind: "update", received: 2 * MB, total: 8 * MB }))).toBe("Update · 2.0 MB of 8.0 MB");
    expect(rowDetail(row({ received: 0 }))).toBe("Starting");
    expect(rowDetail(row({ state: "done", total: 1 * MB }))).toBe("1.0 MB");
    expect(rowDetail(row({ state: "failed", error: "the connection dropped" }))).toBe("Failed: the connection dropped");
    expect(rowDetail(row({ kind: "update", state: "ready" }))).toBe("Ready to install");
  });

  it("offers only what can be done: Cancel, Retry, Show in Finder or Restart to update", () => {
    const a = actions();
    render(
      <DownloadsList
        actions={a}
        items={[
          row({ id: 1, name: "a.pdf", canCancel: true }),
          row({ id: 2, name: "b.zip", state: "failed", canRetry: true, error: "the hub didn't answer" }),
          row({ id: 3, name: "c.png", kind: "image", state: "done", total: MB }),
          row({ id: 4, name: "Mycelium 3.2.4", kind: "update", state: "ready" }),
          // The web view's own save: shown, but nothing to cancel.
          row({ id: 5, name: "export.json" }),
        ]}
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(a.cancel).toHaveBeenCalledWith(1);
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(a.retry).toHaveBeenCalledWith(2);
    fireEvent.click(screen.getByRole("button", { name: "Show in Finder" }));
    expect(a.reveal).toHaveBeenCalledWith(3);
    fireEvent.click(screen.getByRole("button", { name: "Restart to update" }));
    expect(a.restart).toHaveBeenCalled();
    expect(screen.getAllByRole("button", { name: "Cancel" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(a.clear).toHaveBeenCalled();
  });

  it("says why when the app refuses", async () => {
    const a = actions();
    a.reveal.mockRejectedValueOnce(new Error("It's no longer in Downloads."));
    render(<DownloadsList actions={a} items={[row({ state: "done", total: MB })]} />);
    fireEvent.click(screen.getByRole("button", { name: "Show in Finder" }));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("It's no longer in Downloads."));
  });
});

describe("the title bar's downloads button", () => {
  it("is there only while the list has something in it", () => {
    const { container } = render(<DownloadsTray items={[]} />);
    expect(container).toBeEmptyDOMElement();
    render(<DownloadsTray items={[row({})]} />);
    expect(screen.getByRole("button", { name: "Downloads" })).toBeInTheDocument();
  });

  it("says when an update is ready to install", () => {
    render(<DownloadsTray items={[row({ kind: "update", state: "ready" })]} />);
    expect(screen.getByRole("button", { name: "Downloads: an update is ready to install" })).toBeInTheDocument();
  });

  it("fills its ring by how much of everything downloading has arrived", () => {
    expect(overallProgress([row({ state: "done" })])).toBeNull();
    expect(overallProgress([row({ received: 0, total: null })])).toBe(0);
    expect(
      overallProgress([row({ received: 1 * MB, total: 4 * MB }), row({ id: 2, received: 3 * MB, total: 4 * MB })]),
    ).toBe(0.5);
  });
});
