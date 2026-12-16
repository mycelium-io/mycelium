// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";

const interruptMention = vi.fn();
vi.mock("@/lib/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/lib/api")>()),
  interruptMention: (...args: unknown[]) => interruptMention(...args),
}));

import type { ReactNode } from "react";
import { KeymapProvider, useKeyScope } from "@/components/keymap-provider";
import { InterruptMark, SentToWorking } from "@/components/messages/mention-wakes";

beforeEach(() => {
  interruptMention.mockReset().mockResolvedValue({ by: "operator", handle: "builder", at: "" });
});

/** A room's keys are live inside a room's page. */
function InRoom({ children }: { children: ReactNode }) {
  useKeyScope("room");
  return children;
}

const line = (keyLive = false) =>
  render(
    <KeymapProvider>
      <InRoom>
        <SentToWorking roomName="dependencies" messageId="m-1" handles={["builder"]} me="operator" onDone={vi.fn()} keyLive={keyLive} />
      </InRoom>
    </KeymapProvider>,
  );

describe("<SentToWorking />", () => {
  it("says the member is working and interrupts it with the message just sent", async () => {
    line();
    expect(screen.getByText(/is working/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Interrupt/ }));
    expect(interruptMention).toHaveBeenCalledWith("dependencies", "m-1", "builder", "operator");
    expect(await screen.findByText(/Interrupted @builder/)).toBeInTheDocument();
  });

  it("interrupts on ⌘+Enter only while its key is live", async () => {
    vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7)");
    const { unmount } = line(false);
    await userEvent.keyboard("{Meta>}{Enter}{/Meta}");
    expect(interruptMention).not.toHaveBeenCalled();
    unmount();

    line(true);
    await userEvent.keyboard("{Meta>}{Enter}{/Meta}");
    expect(interruptMention).toHaveBeenCalledWith("dependencies", "m-1", "builder", "operator");
    vi.restoreAllMocks();
  });

  it("says why when the hub refuses", async () => {
    interruptMention.mockRejectedValueOnce(new Error("@builder has m-1 already"));
    line();
    await userEvent.click(screen.getByRole("button", { name: /Interrupt/ }));
    expect(await screen.findByText("@builder has m-1 already")).toBeInTheDocument();
  });
});

describe("<InterruptMark />", () => {
  it("marks a message with who its sender interrupted, and nothing when nobody", () => {
    const { rerender } = render(
      <InterruptMark marks={[{ by: "operator", handle: "builder", at: "2026-11-06T10:00:00Z" }]} />,
    );
    expect(screen.getByRole("img", { name: "Interrupted @builder" })).toBeInTheDocument();
    rerender(<InterruptMark marks={[]} />);
    expect(screen.queryByRole("img")).toBeNull();
  });
});
