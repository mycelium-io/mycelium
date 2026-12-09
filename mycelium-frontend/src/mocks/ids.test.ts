// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Every message the mock serves has an id the hub could have given it: a UUID,
 * unique in its room. `openapi-contract.test.ts` checks the routes it calls
 * for one room; this checks every room's fixtures and every scripted stream,
 * so a readable id written without `mockId` can't come back.
 */

import { describe, expect, it } from "vitest";
import { ROOM_FIXTURES } from "./fixtures";
import { isUuid, mockId } from "./ids";
import { PATTERN_ROOMS } from "./patterns";
import { TIMELINES } from "./stream";

const ROOMS = { ...ROOM_FIXTURES, ...PATTERN_ROOMS };

describe("mockId", () => {
  it("is a version 5 UUID, the same for the same name", () => {
    expect(mockId("long2")).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-5[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    expect(mockId("long2")).toBe(mockId("long2"));
    expect(mockId("long2")).not.toBe(mockId("long1"));
  });

  it("leaves a UUID as it is", () => {
    const id = mockId("h6");
    expect(mockId(id)).toBe(id);
  });
});

describe.each(Object.entries(ROOMS))("room %s", (_name, fixture) => {
  it("gives every message a UUID", () => {
    const bad = fixture.messages.filter((m) => !isUuid(m.id)).map((m) => m.id);
    expect(bad).toEqual([]);
  });

  it("gives no two messages the same id", () => {
    const seen = new Set<string>();
    const twice = fixture.messages.filter((m) => seen.size === seen.add(m.id).size).map((m) => m.id);
    expect(twice).toEqual([]);
  });
});

describe.each(Object.entries(ROOMS))("room %s's wire", (_name, fixture) => {
  it("names messages by UUID: its frames and the messages its pings point at", () => {
    const bad: string[] = [];
    for (const frame of fixture.wire ?? []) {
      if (typeof frame.id === "string" && !isUuid(frame.id)) bad.push(frame.id);
      const content = frame.content as { envelope?: { payload?: { type?: string; data?: { message?: string } } } };
      const payload = content?.envelope?.payload;
      if (payload?.type === "ping" && payload.data?.message && !isUuid(payload.data.message)) {
        bad.push(`ping → ${payload.data.message}`);
      }
    }
    expect(bad).toEqual([]);
  });
});

describe.each(Object.entries(TIMELINES))("the %s stream", (_name, timeline) => {
  it("sends only UUIDs", () => {
    const ids = timeline.map((step) => step.message).filter((m) => "id" in m).map((m) => String(m.id));
    expect(ids.filter((id) => !isUuid(id))).toEqual([]);
  });
});
