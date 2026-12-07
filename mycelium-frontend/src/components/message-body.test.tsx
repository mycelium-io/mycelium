// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("@/lib/room-data", () => ({
  useRoomUploads: () => ({
    uploads: [
      {
        key: "uploads/shot.png",
        filename: "shot.png",
        kind: "image",
        size: 2048,
        url: "/api/rooms/demo/uploads/shot.png/raw",
        created_by: "operator",
        created_at: "2026-10-09T10:00:00Z",
      },
    ],
    loading: false,
  }),
  // A memory link's menu reads the room's memories and refreshes them after a delete.
  useRoomMemories: () => ({ memories: [], loading: false, refresh: () => {} }),
  useRoomRevalidate: () => () => {},
}));

// The frame loads mermaid in a sandbox; here it's a box the test places.
vi.mock("@/components/mermaid-frame", () => ({
  MermaidFrame: () => <div data-testid="mermaid-frame" />,
}));

import { MessageBody } from "@/components/message-body";

describe("<MessageBody />", () => {
  const scrollHeight = Object.getOwnPropertyDescriptor(HTMLElement.prototype, "scrollHeight");

  beforeEach(() => {
    // Every element measures tall, so the prose clamps.
    Object.defineProperty(HTMLElement.prototype, "scrollHeight", { configurable: true, get: () => 1000 });
  });
  afterEach(() => {
    if (scrollHeight) Object.defineProperty(HTMLElement.prototype, "scrollHeight", scrollHeight);
  });

  it("puts Show more with the prose it opens, above the message's files", () => {
    render(<MessageBody roomName="demo" content={"A long note.\n\n[[uploads/shot.png]]"} />);

    const toggle = screen.getByRole("button", { name: /show more/i });
    const file = screen.getByRole("button", { name: "Preview shot.png" });
    expect(toggle.compareDocumentPosition(file) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
  });

  it("unfolds from a click on the faded lines, not the link half under them", () => {
    const onOpenMemory = vi.fn();
    render(<MessageBody content="A long note that ends on [[decisions/db]]." onOpenMemory={onOpenMemory} />);
    fireEvent.click(screen.getByTestId("fold-cover"));
    expect(screen.getByRole("button", { name: /show less/i })).toBeInTheDocument();
    expect(screen.queryByTestId("fold-cover")).toBeNull();
    expect(onOpenMemory).not.toHaveBeenCalled();
  });

  it("folds to the height asked, for prose that repeats what's drawn above it", () => {
    Object.defineProperty(HTMLElement.prototype, "scrollHeight", { configurable: true, get: () => 60 });
    const { container, rerender } = render(<MessageBody content="A: 75 - correct math\nB: 55 - no total line" />);
    // Short of the usual clamp: left whole.
    expect(screen.queryByRole("button", { name: /show more/i })).toBeNull();
    rerender(<MessageBody content="A: 75 - correct math\nB: 55 - no total line" foldTo={44} />);
    expect(screen.getByRole("button", { name: /show more/i })).toBeInTheDocument();
    expect((container.firstChild as HTMLElement).style.maxHeight).toBe("44px");
  });

  // The case that failed: an agent wrote its picture as an embed, `![[…]]`,
  // which drew no thumbnail, and its chip opened the upload's memory tab
  // instead of the preview.
  it("opens the preview for a picture written as an embed", async () => {
    render(<MessageBody roomName="demo" content={"Before (main):\n![[uploads/shot.png]]\n\nSay yes."} />);

    fireEvent.click(screen.getByRole("button", { name: "Preview shot.png" }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
  });

  describe("with a diagram", () => {
    // jsdom lays nothing out, so the diagram says where it sits.
    const place = (top: number, height: number) => {
      Object.defineProperty(HTMLElement.prototype, "offsetTop", {
        configurable: true,
        get(this: HTMLElement) {
          return this.dataset.testid === "mermaid-frame" ? top : 0;
        },
      });
      Object.defineProperty(HTMLElement.prototype, "offsetHeight", {
        configurable: true,
        get(this: HTMLElement) {
          return this.dataset.testid === "mermaid-frame" ? height : 0;
        },
      });
    };
    afterEach(() => {
      delete (HTMLElement.prototype as unknown as Record<string, unknown>).offsetTop;
      delete (HTMLElement.prototype as unknown as Record<string, unknown>).offsetHeight;
    });
    const clampOf = () => screen.getByTestId("mermaid-frame").closest<HTMLElement>(".overflow-hidden")!;

    it("folds under a diagram that starts above the clamp, never through it", () => {
      place(40, 480);
      render(<MessageBody content={"Ship path:\n\n```mermaid\nflowchart LR\n  a --> b\n```\n\nMore after."} />);
      expect(clampOf().style.maxHeight).toBe(`${40 + 480 + 24}px`);
      expect(screen.getByRole("button", { name: /show more/i })).toBeInTheDocument();
    });

    it("folds at the usual clamp when the diagram starts below it", () => {
      place(400, 300);
      render(<MessageBody content={"Ship path:\n\n```mermaid\nflowchart LR\n  a --> b\n```"} />);
      expect(clampOf().style.maxHeight).toBe("168px");
    });
  });

  it("still clamps a message that only quotes a mermaid fence", () => {
    render(<MessageBody content={"````md\n```mermaid\nflowchart LR\n  a --> b\n```\n````"} />);
    expect(screen.getByRole("button", { name: /show more/i })).toBeInTheDocument();
  });

  it("opens the preview, not the memory, from an embed's chip in the prose", async () => {
    const onOpenMemory = vi.fn();
    render(
      <MessageBody roomName="demo" onOpenMemory={onOpenMemory} content={"Before:\n![[uploads/shot.png]]\nAfter: soon."} />,
    );

    fireEvent.click(screen.getByRole("button", { name: /uploads\/shot\.png/ }));
    expect(await screen.findByRole("dialog")).toBeInTheDocument();
    expect(onOpenMemory).not.toHaveBeenCalled();
  });
});
