// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import { AgentRow } from "@/components/agents-panel";
import type { AgentSummary, RoomSubscription } from "@/lib/api";

const builder = { handle: "builder", adapter: "claude" } as unknown as AgentSummary;

function row(onOpen = vi.fn()) {
  render(<AgentRow agent={builder} groupOwner={null} marked={false} onOpen={onOpen} />);
  return { onOpen, el: screen.getByRole("button", { name: "Watch @builder's terminal" }) };
}

describe("an agent's row in Members", () => {
  it("opens its terminal on a click", () => {
    const { onOpen, el } = row();
    fireEvent.click(el);
    expect(onOpen).toHaveBeenCalledOnce();
  });

  it("leaves a right-click to the row's menu, however the browser sends it", () => {
    const { onOpen, el } = row();
    // A secondary button, a Mac's Ctrl-click, and a click that comes with the
    // menu opening.
    fireEvent.click(el, { button: 2 });
    fireEvent.click(el, { button: 0, ctrlKey: true });
    fireEvent.contextMenu(el);
    fireEvent.click(el, { button: 0 });
    expect(onOpen).not.toHaveBeenCalled();
  });

  it("says what its eye means and what it subscribed to when the eye is hovered", async () => {
    const subscriptions: RoomSubscription[] = [
      { id: "s1", handle: "builder", kind: "task", target: "work/add-search", describe: "work/add-search and its parts", until: null },
      {
        id: "s2",
        handle: "builder",
        kind: "notice",
        target: "resolved",
        describe: "resolved notices",
        until: "2026-12-09T12:00:00Z",
      },
    ];
    render(<AgentRow agent={builder} groupOwner={null} marked={false} subscriptions={subscriptions} />);
    await userEvent.hover(screen.getByLabelText("subscribed to 2 things"));
    const tip = await screen.findByRole("tooltip");
    expect(tip).toHaveTextContent("@builder is woken when any of these happen:");
    expect(tip).toHaveTextContent("work/add-search and its parts");
    expect(tip).toHaveTextContent(/resolved notices until Dec 9/);
  });
});
