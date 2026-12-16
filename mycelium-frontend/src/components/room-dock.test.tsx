// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { act, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { clippedTabs, UntilShown } from "@/components/room-dock";

/** A panel's api as dockview hands it over: shown or not, and telling when that changes. */
function panelApi(visible: boolean) {
  let listener: ((e: { isVisible: boolean }) => void) | null = null;
  const api = {
    isVisible: visible,
    onDidVisibilityChange: (fn: (e: { isVisible: boolean }) => void) => {
      listener = fn;
      return { dispose: () => (listener = null) };
    },
  };
  const set = (isVisible: boolean) => act(() => listener?.({ isVisible }));
  return { api: api as unknown as Parameters<typeof UntilShown>[0]["api"], set };
}

describe("UntilShown", () => {
  it("builds a hidden tab's content only once the tab is shown, and keeps it", () => {
    const { api, set } = panelApi(false);
    render(<UntilShown api={api}>the memory</UntilShown>);
    expect(screen.queryByText("the memory")).toBeNull();
    set(true);
    expect(screen.getByText("the memory")).toBeInTheDocument();
    set(false);
    expect(screen.getByText("the memory")).toBeInTheDocument();
  });

  it("builds a tab that's shown from the start straight away", () => {
    const { api } = panelApi(true);
    render(<UntilShown api={api}>the thread</UntilShown>);
    expect(screen.getByText("the thread")).toBeInTheDocument();
  });
});

/** A strip from `left` to `right`, with tabs at the given [left, right]s. */
function strip(left: number, right: number, tabs: Record<string, [number, number]>): Element {
  const box = (l: number, r: number) => () => ({ left: l, right: r, width: r - l }) as DOMRect;
  const el = document.createElement("div");
  el.getBoundingClientRect = box(left, right);
  for (const [id, [l, r]] of Object.entries(tabs)) {
    const tab = document.createElement("div");
    tab.dataset.panelId = id;
    tab.getBoundingClientRect = box(l, r);
    el.appendChild(tab);
  }
  return el;
}

describe("clippedTabs", () => {
  it("lists the tabs cut at either edge, in strip order", () => {
    const el = strip(100, 400, {
      before: [-20, 99],
      channel: [99.5, 200],
      stream: [200, 300],
      board: [300, 401],
      files: [401, 500],
    });
    expect(clippedTabs(el)).toEqual(["before", "files"]);
  });

  it("counts a tab wider than the strip as shown when its start is in view", () => {
    expect(clippedTabs(strip(100, 300, { long: [100, 340], next: [340, 420] }))).toEqual(["next"]);
    expect(clippedTabs(strip(100, 300, { long: [60, 300] }))).toEqual(["long"]);
  });

  it("lists nothing when every tab fits", () => {
    expect(clippedTabs(strip(0, 300, { a: [0, 100], b: [100, 200] }))).toEqual([]);
  });
});
