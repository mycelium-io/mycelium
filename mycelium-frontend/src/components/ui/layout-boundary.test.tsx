// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { render } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { LayoutBoundary } from "@/components/ui/layout-boundary";

type Callback = (entries: { contentRect: { width: number; height: number } }[]) => void;

function fakeObserver() {
  const made: { callback: Callback; target: Element | null; disconnected: boolean }[] = [];
  vi.stubGlobal(
    "ResizeObserver",
    class {
      entry: (typeof made)[number];
      constructor(callback: Callback) {
        this.entry = { callback, target: null, disconnected: false };
        made.push(this.entry);
      }
      observe(target: Element) {
        this.entry.target = target;
      }
      disconnect() {
        this.entry.disconnected = true;
      }
    },
  );
  return made;
}

describe("LayoutBoundary", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("fills its parent until it has been measured", () => {
    fakeObserver();
    const { getByTestId } = render(
      <div>
        <LayoutBoundary>
          <span data-testid="inside" />
        </LayoutBoundary>
      </div>,
    );
    const box = getByTestId("inside").parentElement!;
    expect(box.style.flex).toBe("1 1 0%");
    expect(box.style.width).toBe("");
  });

  it("takes its parent's size in pixels, and follows it", () => {
    const made = fakeObserver();
    const { getByTestId, container } = render(
      <div data-testid="parent">
        <LayoutBoundary>
          <span data-testid="inside" />
        </LayoutBoundary>
      </div>,
    );
    const box = getByTestId("inside").parentElement!;
    expect(made[0].target).toBe(container.firstChild);

    made[0].callback([{ contentRect: { width: 340, height: 708 } }]);
    expect(box.style.width).toBe("340px");
    expect(box.style.height).toBe("708px");
    expect(box.style.flex).toBe("0 0 auto");

    made[0].callback([{ contentRect: { width: 426.5, height: 708 } }]);
    expect(box.style.width).toBe("426.5px");
  });

  it("stops watching when it goes", () => {
    const made = fakeObserver();
    const { unmount } = render(
      <div>
        <LayoutBoundary>x</LayoutBoundary>
      </div>,
    );
    unmount();
    expect(made[0].disconnected).toBe(true);
  });
});
