// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import type { MessageSearchHit } from "@/lib/message-search";
import {
  NO_LINK_FILTER,
  REF,
  addressesIn,
  bySchemes,
  filterLinks,
  referencesIn,
  referencesOf,
  tasksOf,
  webLinksOf,
} from "@/lib/room-links";

const THREAD = "urn:mycelium:episode:dependencies:t1";

const HERE = dirname(fileURLToPath(import.meta.url));
const CONTRACT = JSON.parse(
  readFileSync(resolve(HERE, "..", "..", "..", "contracts", "message-search.json"), "utf8"),
);

describe("a reference", () => {
  it("is matched as the contract freezes it, the hub's own pattern", () => {
    expect(REF.source).toBe(new RegExp(CONTRACT.reference).source);
  });
});

function hit(id: string, content: string, at: string, opts: { by?: string; thread?: boolean } = {}): MessageSearchHit {
  return {
    message: { id, sender_handle: opts.by ?? "carol", created_at: at, content },
    snippet: "",
    score: 0,
    task_key: opts.thread ? "work/fix-retries" : null,
    task_title: opts.thread ? "Fix retries" : null,
    thread: opts.thread ? THREAD : null,
    recipients: [],
    mentions: [],
    stance: null,
    context_before: [],
    context_after: [],
  };
}

describe("referencesIn", () => {
  it("reads scheme:id references as the hub does, versions included", () => {
    expect(referencesIn("see geumul:chair@v3, and tracker:1234.")).toEqual(["geumul:chair@v3", "tracker:1234"]);
  });

  // The cases of the hub's `test_references_are_scheme_id_words_and_nothing_else_with_a_colon`.
  it.each([
    ["New take: `geumul:chair@v3`, and shotkit:take-12.", ["geumul:chair@v3", "shotkit:take-12"]],
    ["(see geumul:lamp/base)", ["geumul:lamp/base"]],
    ["meet at 10:30 or 9:15", []],
    ["read https://example.com/a:b and myc://context/stack", []],
    ["the thread is urn:ioc:episode:1234", []],
    ["great work :tada: everyone", []],
    ["Note: nothing here", []],
  ])("reads %j as the hub does", (text, refs) => {
    expect(referencesIn(text)).toEqual(refs);
  });
});

describe("addressesIn", () => {
  it("keeps a markdown link's text as its title, and a bare address without one", () => {
    expect(addressesIn("read [Retries](https://docs.example.com/retries) and https://example.com/a.")).toEqual([
      { url: "https://docs.example.com/retries", title: "Retries" },
      { url: "https://example.com/a", title: null },
    ]);
  });
});

describe("webLinksOf", () => {
  it("lists each address a message posted, newest first, with where it was posted", () => {
    const links = webLinksOf([
      hit("m1", "https://a.example/one", "2026-12-01T10:00:00Z"),
      hit("m2", "https://www.b.example/two", "2026-12-02T10:00:00Z", { by: "builder", thread: true }),
    ]);
    expect(links.map((l) => [l.messageId, l.host, l.by, l.taskTitle])).toEqual([
      ["m2", "b.example", "builder", "Fix retries"],
      ["m1", "a.example", "carol", null],
    ]);
  });
});

describe("referencesOf", () => {
  const refs = referencesOf([
    hit("m1", "screens are figma:k2Lx@v3 and bug tracker:1187", "2026-12-01T10:00:00Z"),
    hit("m2", "now figma:k2Lx@v4, figma:k2Lx@v4 again", "2026-12-02T10:00:00Z", { by: "beth" }),
  ]);

  it("gives one row per reference, as the room last wrote it, counting each message once", () => {
    const k2 = refs.find((r) => r.base === "figma:k2Lx")!;
    expect(k2).toMatchObject({ latest: "figma:k2Lx@v4", messages: 2, by: "beth" });
    expect(refs.find((r) => r.base === "tracker:1187")).toMatchObject({ latest: "tracker:1187", messages: 1 });
  });

  it("groups the rows by scheme, the newest scheme first", () => {
    expect(bySchemes(refs).map(([s, rows]) => [s, rows.length])).toEqual([
      ["figma", 1],
      ["tracker", 1],
    ]);
  });
});

describe("filterLinks", () => {
  const links = webLinksOf([
    hit("m1", "[Retries](https://a.example/r)", "2026-12-01T10:00:00Z"),
    hit("m2", "https://b.example/x", "2026-12-02T10:00:00Z", { by: "builder", thread: true }),
  ]);
  const text = (l: (typeof links)[number]) => `${l.title ?? ""} ${l.url}`;

  it("narrows by who posted, where and words", () => {
    expect(filterLinks(links, { ...NO_LINK_FILTER, by: "builder" }, text).map((l) => l.messageId)).toEqual(["m2"]);
    expect(filterLinks(links, { ...NO_LINK_FILTER, where: "channel" }, text).map((l) => l.messageId)).toEqual(["m1"]);
    expect(filterLinks(links, { ...NO_LINK_FILTER, where: { task: "work/fix-retries" } }, text)).toHaveLength(1);
    expect(filterLinks(links, { ...NO_LINK_FILTER, query: "retries" }, text).map((l) => l.messageId)).toEqual(["m1"]);
    expect(tasksOf(links)).toEqual([{ key: "work/fix-retries", title: "Fix retries" }]);
  });
});
