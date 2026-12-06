// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";

import { linkHref, linkTokenSource } from "@/lib/autolinks";

const links = { geumul: "http://127.0.0.1:5180/a/{id}", geu: "https://example.com/{id}" };

function tokens(text: string): string[] {
  const source = linkTokenSource(links);
  return source ? [...text.matchAll(new RegExp(source, "g"))].map((m) => m[0]) : [];
}

describe("scheme:id tokens", () => {
  it("matches a configured scheme with an id and an optional version", () => {
    expect(tokens("geumul:chair geumul:chair@v3 (geumul:a.b-c) geu:x.")).toEqual([
      "geumul:chair",
      "geumul:chair@v3",
      "geumul:a.b-c",
      "geu:x",
    ]);
  });

  it("matches nothing for another scheme, a time, a label, an address or a longer word", () => {
    expect(tokens("other:chair 10:30 note: geumul: x https://h/geumul:chair mygeumul:chair geumul:chair/x")).toEqual([]);
  });

  it("has no pattern without links", () => {
    expect(linkTokenSource(null)).toBeNull();
    expect(linkTokenSource({})).toBeNull();
  });

  it("URL-encodes the whole id, version included, into the address", () => {
    expect(linkHref(links, "geumul:chair@v3")).toBe("http://127.0.0.1:5180/a/chair%40v3");
    expect(linkHref(links, "other:chair")).toBeNull();
    expect(linkHref(links, "toString:x")).toBeNull();
  });

  it("opens only an http or https address", () => {
    expect(linkHref({ bad: "javascript:alert({id})" }, "bad:x")).toBeNull();
    expect(linkHref({ bad: "file:///etc/{id}" }, "bad:x")).toBeNull();
  });
});
