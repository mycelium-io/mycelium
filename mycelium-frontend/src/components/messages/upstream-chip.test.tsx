// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// A pull request linked in a message shows where it stands beside the link,
// from the hub's answer for that message.

import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MessageBody } from "@/components/message-body";
import { drawnAs, linkStatusFor, upstreamByMessage } from "@/components/messages/upstream-chip";
import type { RoomStatus, UpstreamRef } from "@/lib/board/upstream";

const PR = "https://github.com/acme/transit/pull/12";

function answer(over: Partial<UpstreamRef> = {}): UpstreamRef {
  return {
    ref: "github:pull_request:acme/transit#12",
    provider: "github",
    kind: "pull_request",
    id: "acme/transit#12",
    url: PR,
    freshness: "fresh",
    state: "failed",
    label: "CI failing",
    age_seconds: 30,
    error: null,
    origins: ["message:m1"],
    ...over,
  };
}

const status: RoomStatus = {
  room: "dependencies",
  field: "upstream",
  providers: ["github"],
  refs: [answer()],
  rows: { "message:m1": [answer().ref], "memory:work/pin-strcase-utils": [answer().ref] },
  refreshing: false,
};

describe("upstreamByMessage", () => {
  it("hands each message the answers for what it links, and leaves rows out", () => {
    const byMessage = upstreamByMessage(status);
    expect([...byMessage.keys()]).toEqual(["m1"]);
    expect(byMessage.get("m1")?.[0].label).toBe("CI failing");
  });
});

describe("a pull request linked in a message", () => {
  it("shows where it stands right after its link", () => {
    render(<MessageBody content={`PR is up: ${PR}`} linkStatus={linkStatusFor([answer()])} />);
    const link = screen.getByRole("link", { name: PR });
    const chip = screen.getByTestId("upstream-chip");
    expect(chip).toHaveTextContent("CI failing");
    expect(link.nextElementSibling).toBe(chip);
  });

  it("shows it for a page under the pull request too", () => {
    render(<MessageBody content={`See ${PR}/files`} linkStatus={linkStatusFor([answer()])} />);
    expect(screen.getByTestId("upstream-chip")).toHaveTextContent("CI failing");
  });

  it("draws nothing beside a link the hub has no answer for", () => {
    const other = "https://github.com/acme/transit/pull/123";
    render(<MessageBody content={`See ${other}`} linkStatus={linkStatusFor([answer()])} />);
    expect(screen.queryByTestId("upstream-chip")).toBeNull();
  });

  it("draws nothing until the hub has a state", () => {
    render(
      <MessageBody content={`PR is up: ${PR}`} linkStatus={linkStatusFor([answer({ state: null, label: null })])} />,
    );
    expect(screen.queryByTestId("upstream-chip")).toBeNull();
  });
});

describe("drawnAs", () => {
  it("is the same for answers that draw the same, so a poll redraws no row", () => {
    expect(drawnAs([answer()])).toBe(drawnAs([answer({ age_seconds: 45 })]));
    expect(drawnAs([answer()])).not.toBe(drawnAs([answer({ label: "approved", state: "ok" })]));
  });
});
