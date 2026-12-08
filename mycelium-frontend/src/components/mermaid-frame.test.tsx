// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { act, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/view-assets", () => ({ loadViewAsset: () => Promise.resolve("window.mermaid = {};") }));
vi.mock("@/lib/view-theme", () => ({
  useViewTheme: () => THEME,
}));
const THEME = { mode: "dark", colors: { bg: "#000", text: "#fff", accent: "#5cc7d2" }, fonts: { sans: "a", mono: "b" } };

const { MermaidFrame } = await import("@/components/mermaid-frame");
const { MarkdownContent } = await import("@/components/markdown-content");
const { mermaidRendererFrame, resetMermaidRenderer } = await import("@/lib/mermaid-renderer");

const SVG = '<svg viewBox="0 0 300 64"><text>a to b</text></svg>';

afterEach(() => resetMermaidRenderer());

/** Say something as `source` would, to the app's window. */
function say(data: unknown, source: MessageEventSource | null) {
  act(() => {
    window.dispatchEvent(new MessageEvent("message", { data, source }));
  });
}

/** The page's renderer frame, once made, and what the app has asked it. */
async function renderer() {
  const frame = await vi.waitFor(() => {
    const made = mermaidRendererFrame();
    if (!made?.srcdoc) throw new Error("not made yet");
    return made;
  });
  const asked: { id: string; source: string }[] = [];
  vi.spyOn(frame.contentWindow!, "postMessage").mockImplementation((data: unknown) => {
    asked.push(data as { id: string; source: string });
  });
  say({ type: "mycelium:renderer-ready" }, frame.contentWindow);
  await vi.waitFor(() => {
    if (!asked.length) throw new Error("nothing asked yet");
  });
  return { frame, asked };
}

/** Render a diagram and have the page's renderer draw it. */
async function drawn(source = "flowchart LR\n  a --> b") {
  render(<MermaidFrame source={source} />);
  const { frame, asked } = await renderer();
  say({ type: "mycelium:rendered", id: asked[0].id, svg: SVG }, frame.contentWindow);
  return screen.findByTitle("Diagram");
}

/** Say something from inside the diagram's own frame. */
function fromDiagram(data: unknown) {
  say(data, (screen.getByTitle("Diagram") as HTMLIFrameElement).contentWindow);
}

const slot = () => screen.getByTestId("mermaid-frame").firstElementChild as HTMLElement;

describe("<MermaidFrame />", () => {
  it("asks the page's renderer for the diagram and shows only the SVG it drew", async () => {
    render(<MermaidFrame source={"flowchart LR\n  a --> b"} />);
    const { frame, asked } = await renderer();
    // Drawn as wide as the diagram's column (the test page has no layout, so 0).
    expect(asked).toEqual([{ type: "mycelium:render", id: asked[0].id, source: "flowchart LR\n  a --> b", width: 0 }]);
    // The renderer is sandboxed like every diagram, and holds the page's Mermaid.
    expect(frame.getAttribute("sandbox")).toBe("allow-scripts");
    expect(frame.srcdoc).toContain("window.mermaid = {};");

    say({ type: "mycelium:rendered", id: asked[0].id, svg: SVG }, frame.contentWindow);
    const diagram = (await screen.findByTitle("Diagram")) as HTMLIFrameElement;
    expect(diagram.srcdoc).toContain("a to b");
    expect(diagram.srcdoc).not.toContain("window.mermaid");
    expect(diagram.getAttribute("sandbox")).toBe("allow-scripts");
  });

  it("ignores an answer from any frame but the renderer", async () => {
    render(<MermaidFrame source={"flowchart LR\n  a --> b"} />);
    const { asked } = await renderer();
    const other = document.createElement("iframe");
    document.body.appendChild(other);
    say({ type: "mycelium:rendered", id: asked[0].id, svg: SVG }, other.contentWindow);
    say({ type: "mycelium:rendered", id: asked[0].id, svg: SVG }, window);
    await new Promise((r) => setTimeout(r, 20));
    expect(screen.queryByTitle("Diagram")).toBeNull();
    other.remove();
  });

  it("shows its code when the renderer can't draw it", async () => {
    render(<MermaidFrame source={"flowchart LR\n  a -->"} />);
    const { frame, asked } = await renderer();
    say({ type: "mycelium:render-error", id: asked[0].id }, frame.contentWindow);
    expect(await screen.findByText("Couldn't draw this diagram.")).toBeInTheDocument();
    expect(screen.getByText(/a -->/)).toBeInTheDocument();
    expect(screen.queryByTitle("Diagram")).toBeNull();
  });

  it("asks once for two of the same diagram", async () => {
    render(
      <>
        <MermaidFrame source={"flowchart LR\n  a --> b"} />
        <MermaidFrame source={"flowchart LR\n  a --> b"} />
      </>,
    );
    const { frame, asked } = await renderer();
    expect(asked).toHaveLength(1);
    say({ type: "mycelium:rendered", id: asked[0].id, svg: SVG }, frame.contentWindow);
    await vi.waitFor(() => expect(screen.getAllByTitle("Diagram")).toHaveLength(2));
    expect(document.querySelectorAll('iframe[title="Diagram renderer"]')).toHaveLength(1);
  });

  it("is as tall as the diagram says, and fades an edge it cropped", async () => {
    await drawn();
    // A placeholder's height until the diagram has said its size.
    expect(slot().style.height).toBe("180px");

    fromDiagram({ type: "mycelium:diagram-size", width: 300, height: 64, cropX: false, cropY: false });
    expect(slot().style.height).toBe("64px");
    expect(slot().style.maskImage).toBe("");
    // The expand button sits just right of the drawing, not on it.
    expect(screen.getByRole("button", { name: "Expand diagram" }).style.left).toContain("304px");

    fromDiagram({ type: "mycelium:diagram-size", width: 700, height: 480, cropX: true, cropY: true });
    expect(slot().style.height).toBe("480px");
    expect(slot().style.maskImage).toContain("to right");
    expect(slot().style.maskImage).toContain("to bottom");
  });

  it("ignores what other frames say about its size", async () => {
    await drawn();
    say({ type: "mycelium:diagram-size", width: 1, height: 9, cropX: false, cropY: false }, window);
    expect(slot().style.height).toBe("180px");
  });
});

describe("a diagram in a message", () => {
  it("keeps its frame when the message around it re-renders", async () => {
    const md = "Path:\n\n```mermaid\nflowchart LR\n  a --> b\n```";
    const { rerender } = render(<MarkdownContent className="one">{md}</MarkdownContent>);
    const { frame, asked } = await renderer();
    say({ type: "mycelium:rendered", id: asked[0].id, svg: SVG }, frame.contentWindow);
    const diagram = await screen.findByTitle("Diagram");
    // A new component each render would remount the frame and reload the diagram.
    rerender(<MarkdownContent className="two">{md}</MarkdownContent>);
    expect(screen.getByTitle("Diagram")).toBe(diagram);
  });
});
