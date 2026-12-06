// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { act, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

vi.mock("@/lib/view-assets", () => ({ loadViewAsset: () => Promise.resolve("window.mermaid = {};") }));
vi.mock("@/lib/view-theme", () => ({
  useViewTheme: () => ({ mode: "dark", colors: { bg: "#000", text: "#fff", accent: "#5cc7d2" }, fonts: { sans: "a", mono: "b" } }),
}));

const { MermaidFrame } = await import("@/components/mermaid-frame");
const { MarkdownContent } = await import("@/components/markdown-content");

/** Say something from inside the frame, as the diagram's own document would. */
function fromFrame(data: unknown) {
  const frame = document.querySelector("iframe")!;
  act(() => {
    window.dispatchEvent(new MessageEvent("message", { data, source: frame.contentWindow }));
  });
}

const slot = () => screen.getByTestId("mermaid-frame").firstElementChild as HTMLElement;

describe("<MermaidFrame />", () => {
  it("is as tall as the diagram says, and fades an edge it cropped", async () => {
    render(<MermaidFrame source={"flowchart LR\n  a --> b"} />);
    await screen.findByTitle("Diagram");
    // A placeholder's height until the diagram has said its size.
    expect(slot().style.height).toBe("180px");

    fromFrame({ type: "mycelium:diagram-size", width: 300, height: 64, cropX: false, cropY: false });
    expect(slot().style.height).toBe("64px");
    expect(slot().style.maskImage).toBe("");
    // The expand button sits just right of the drawing, not on it.
    expect(screen.getByRole("button", { name: "Expand diagram" }).style.left).toContain("304px");

    fromFrame({ type: "mycelium:diagram-size", width: 700, height: 480, cropX: true, cropY: true });
    expect(slot().style.height).toBe("480px");
    expect(slot().style.maskImage).toContain("to right");
    expect(slot().style.maskImage).toContain("to bottom");
  });

  it("ignores what other frames say", async () => {
    render(<MermaidFrame source={"flowchart LR\n  a --> b"} />);
    await screen.findByTitle("Diagram");
    act(() => {
      window.dispatchEvent(
        new MessageEvent("message", { data: { type: "mycelium:diagram-size", width: 1, height: 9, cropX: false, cropY: false }, source: window }),
      );
    });
    expect(slot().style.height).toBe("180px");
  });
});

describe("a diagram in a message", () => {
  it("keeps its frame when the message around it re-renders", async () => {
    const md = "Path:\n\n```mermaid\nflowchart LR\n  a --> b\n```";
    const { rerender } = render(<MarkdownContent className="one">{md}</MarkdownContent>);
    const frame = await screen.findByTitle("Diagram");
    // A new component each render would remount the frame and reload the diagram.
    rerender(<MarkdownContent className="two">{md}</MarkdownContent>);
    expect(screen.getByTitle("Diagram")).toBe(frame);
  });
});
