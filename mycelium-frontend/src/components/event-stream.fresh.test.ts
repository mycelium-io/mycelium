// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import { withFresh } from "@/components/event-stream";
import { parseEvent } from "@/lib/room-events";

const LIVE = "urn:mycelium:episode:sprint:live";

function stored(id: string, text: string, minute: number) {
  return parseEvent({
    id,
    message_type: "broadcast",
    sender_handle: "julia",
    content: text,
    created_at: new Date(Date.UTC(2026, 11, 4, 9, minute)).toISOString(),
    episode: LIVE,
  });
}

describe("withFresh", () => {
  it("keeps the row id of a message already drawn, so its row isn't mounted again", () => {
    const drawn = [stored("m1", "First.", 0), stored("m2", "Second.", 1)];
    // The same page read again parses to new ids.
    const reread = [stored("m1", "First.", 0), stored("m2", "Second, edited.", 1), stored("m3", "Third.", 2)];
    expect(reread[0].id).not.toBe(drawn[0].id);

    const merged = withFresh(drawn, reread);

    expect(merged.map((e) => e.messageId)).toEqual(["m1", "m2", "m3"]);
    expect(merged[0].id).toBe(drawn[0].id);
    expect(merged[1].id).toBe(drawn[1].id);
    // The fresh copy's content still wins.
    expect(merged[1].content).toBe("Second, edited.");
    expect(merged[2].id).toBe(reread[2].id);
  });
});
