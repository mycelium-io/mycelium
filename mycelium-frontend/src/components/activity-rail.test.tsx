// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The "Recently updated" rail: live work first, finished work behind one line,
// and each row saying what last happened to it.

import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { ActivityRail, lastChange, type ActivityItem, type ActivityUpdate } from "@/components/activity-rail";

const AT = Date.parse("2026-10-04T18:00:00Z");

function update(label: string, detail: string, subkind: string | null = null): ActivityUpdate {
  return { id: `${label}-${detail}`, time: "18:00:00", at: AT, label, detail, subkind };
}

function item(key: string, standing: string | null, updates: ActivityUpdate[]): ActivityItem {
  return {
    subject: `work/${key}`,
    title: key,
    episode: null,
    memoryKey: `work/${key}`,
    actors: [],
    lastActor: null,
    time: "18:00:00",
    at: AT,
    standing,
    note: null,
    updates,
  };
}

describe("<ActivityRail />", () => {
  it("keeps finished work behind one line, so the rows on show are the live ones", () => {
    const items = [
      item("blocked one", "blocked", [update("Blocked", "@ana", "blocked")]),
      item("done one", "resolved", [update("Resolved", "@sam", "resolved")]),
      item("done two", "resolved", [update("Resolved", "@sam", "resolved")]),
      item("claimed one", "claimed", [update("Claimed", "@ana", "claimed")]),
    ];
    render(<ActivityRail items={items} />);
    expect(screen.getByText("blocked one")).toBeTruthy();
    expect(screen.getByText("claimed one")).toBeTruthy();
    expect(screen.queryByText("done one")).toBeNull();
    expect(screen.getByText("Show 2 more")).toBeTruthy();
    expect(screen.getByText("2 done")).toBeTruthy();
  });

  it("shows a thread beside the tasks, counted apart and with no board state", () => {
    const thread: ActivityItem = {
      ...item("which alert threshold", null, [update("Reply", "@risk")]),
      subject: "threads/which-alert-threshold",
      memoryKey: null,
      episode: "urn:mycelium:episode:atlas:t3aa11bb",
      thread: true,
    };
    render(<ActivityRail items={[item("claimed one", "claimed", [update("Claimed", "@ana", "claimed")]), thread]} />);
    expect(screen.getByText("1 task · 1 thread")).toBeTruthy();
    expect(screen.getByText("Thread")).toBeTruthy();
    expect(screen.getByText("@risk replied")).toBeTruthy();
    // Only the task is counted as claimed; the thread stands in no state.
    expect(screen.getByText(/^1 claimed$/)).toBeTruthy();
  });

  it("folds to its header, keeps the counts and the task that moved last, and remembers", () => {
    localStorage.removeItem("mycelium.activity.folded");
    const items = [
      { ...item("older", "claimed", [update("Claimed", "@ana", "claimed")]), at: AT - 60_000 },
      item("newest", "blocked", [update("Blocked", "@sam", "blocked")]),
    ];
    const { unmount } = render(<ActivityRail items={items} />);
    fireEvent.click(screen.getByRole("button", { name: "Fold recently updated tasks" }));

    expect(screen.queryByRole("list")).toBeNull();
    expect(screen.getByText(/^1 blocked$/)).toBeTruthy();
    expect(screen.getByText("newest")).toBeTruthy();
    expect(screen.queryByText("older")).toBeNull();
    expect(localStorage.getItem("mycelium.activity.folded")).toBe("1");

    unmount();
    render(<ActivityRail items={items} />);
    expect(screen.getByRole("button", { name: "Show recently updated tasks" })).toBeTruthy();
    localStorage.removeItem("mycelium.activity.folded");
  });

  it("doesn't count a lease running out as news in the header", () => {
    const items = [
      item("drained", "expired", [update("Expired", "held by @ana", "expired")]),
      item("held", "claimed", [update("Claimed", "@ana", "claimed")]),
    ];
    render(<ActivityRail items={items} />);
    expect(screen.getByText(/^1 claimed$/)).toBeTruthy();
    expect(screen.queryByText(/^\d+ expired$/)).toBeNull();
  });

  it("says what last happened to a row, not only when", () => {
    expect(lastChange(update("Activity", "@ana"))).toBe("@ana posted in the thread");
    expect(lastChange(update("Knowledge", "v3 · @sam"))).toBe("@sam edited its notes");
    expect(lastChange(update("Claimed", "@ana", "claimed"))).toBe("claimed by @ana");
  });

  it("says what its pull request did, and who a review was asked of", () => {
    expect(lastChange(update("CI went red", "acme/transit#12"))).toBe("CI went red");
    expect(lastChange(update("Merged", "acme/transit#12"))).toBe("merged");
    expect(lastChange(update("Review requested", "acme/transit#12 · @ana"))).toBe("review requested from @ana");
  });

  it("says an expired hold ran out on its holder, rather than that the holder expired it", () => {
    expect(lastChange(update("Expired", "held by @ana", "expired"))).toBe("@ana's hold ran out");
    render(<ActivityRail items={[item("drained", "expired", [update("Expired", "held by @ana", "expired")])]} />);
    expect(screen.getByText("@ana's hold ran out")).toBeTruthy();
  });

  it("says whose turn it is when the floor was the last thing to move", () => {
    expect(lastChange(update("Floor", "Ship it · @api, @sec", "floor"))).toBe("turn for @api, @sec");
    expect(lastChange(update("Floor", "Ship it · held by @conductor", "floor"))).toBe("@conductor's turn");
    expect(lastChange(update("Floor", "Ship it · released", "floor"))).toBe("floor open");
    // A task title that happens to say "released" is not the floor opening.
    expect(lastChange(update("Floor", "Fix released builds · @api", "floor"))).toBe("@api's turn");
  });
});
