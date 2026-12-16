// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The corpus in contracts/message-links.json, every case exactly, and a
// property test over generated prose: no span starts or ends inside a word,
// spans never overlap, and plain words joined by slashes link nothing.

import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import { codeSpanLink, findLinks, plainLinks, type LinkContext } from "@/lib/message-links";

interface Known {
  memory_keys?: string[];
  threads?: string[];
  links?: Record<string, string>;
}
const contract = JSON.parse(
  readFileSync(resolve(dirname(fileURLToPath(import.meta.url)), "../../../contracts/message-links.json"), "utf8"),
) as {
  cases: (Known & { text: string; spans: [string, string][] })[];
  code_spans: (Known & { text: string; link: [string, string] | null })[];
};

const contextOf = (c: Known): LinkContext => ({
  memoryKeys: new Set(c.memory_keys ?? []),
  hasThread: (id) => (c.threads ?? []).includes(id),
  links: c.links ?? null,
});

describe("contracts/message-links.json", () => {
  for (const c of contract.cases) {
    it(`reads ${JSON.stringify(c.text)}`, () => {
      expect(findLinks(c.text, contextOf(c)).map((s) => [s.kind, s.text])).toEqual(c.spans);
    });
  }

  for (const c of contract.code_spans) {
    it(`reads the code span ${JSON.stringify(c.text)}`, () => {
      const span = codeSpanLink(c.text, contextOf(c));
      expect(span ? [span.kind, span.text] : null).toEqual(c.link);
    });
  }
});

/** A small seeded generator, so a failure names the sentence that made it. */
function random(seed: number) {
  let s = seed >>> 0;
  return () => {
    s = (Math.imul(s, 1664525) + 1013904223) >>> 0;
    return s / 2 ** 32;
  };
}

const WORDS = ["orb", "bead", "and", "or", "read", "write", "i", "o", "sure", "lets", "do", "an", "whatever", "client", "server", "yes", "no", "on", "off"];
const MARKS = ["", "", "", ",", ".", "!", "?", ";", ":"];
const LINKS = ["@builder", "[[decisions/db]]", "https://example.com/a/b", "build/x.html", "~/code/x", "/task", "julia@example.com"];

describe("generated prose", () => {
  const isWord = (ch: string | undefined) => ch !== undefined && /[\p{L}\p{N}_]/u.test(ch);

  it("links nothing in plain words joined by slashes", () => {
    const next = random(1);
    for (let n = 0; n < 500; n++) {
      const words = Array.from({ length: 3 + Math.floor(next() * 8) }, () => {
        const parts = Array.from({ length: 1 + Math.floor(next() * 3) }, () => WORDS[Math.floor(next() * WORDS.length)]);
        return parts.join("/") + MARKS[Math.floor(next() * MARKS.length)];
      });
      const text = words.join(" ");
      expect(findLinks(text), text).toEqual([]);
    }
  });

  it("never starts or ends a span inside a word, and never overlaps two", () => {
    const next = random(2);
    for (let n = 0; n < 500; n++) {
      const pieces = Array.from({ length: 4 + Math.floor(next() * 8) }, () =>
        next() < 0.3 ? LINKS[Math.floor(next() * LINKS.length)] : WORDS[Math.floor(next() * WORDS.length)],
      );
      // Glue some pieces with no space between, so links meet words head on.
      const text = pieces.map((p, i) => (i && next() < 0.2 ? p : ` ${p}`)).join("").trim() + MARKS[Math.floor(next() * MARKS.length)];
      const spans = findLinks(text);
      for (const s of spans) {
        expect(isWord(text[s.start - 1]), `${text} starts ${s.text} mid-word`).toBe(false);
        expect(isWord(text[s.end]), `${text} ends ${s.text} mid-word`).toBe(false);
        expect(text.slice(s.start, s.end)).toBe(s.text);
      }
      for (let i = 1; i < spans.length; i++) expect(spans[i].start, text).toBeGreaterThanOrEqual(spans[i - 1].end);
    }
  });
});

describe("a long unbroken word", () => {
  // A pasted hash or base64 string is read once, not once from every letter:
  // each pattern only starts where a span may.
  it("is read in linear time", () => {
    const ctx: LinkContext = { memoryKeys: new Set(["releases/v3.2.2"]), hasThread: () => true };
    for (const word of ["x".repeat(100_000), "aB3/+".repeat(20_000), "a/".repeat(50_000) + "b"]) {
      const started = performance.now();
      expect(findLinks(`see ${word} here`, ctx)).toEqual([]);
      expect(performance.now() - started, `${word.slice(0, 10)}…`).toBeLessThan(250);
    }
  });
});

describe("plainLinks", () => {
  it("writes each memory link as asked and leaves the rest of the text as it is", () => {
    const say = (key: string, label: string | null) => label ?? key.split("/").pop()!;
    expect(plainLinks("See [[decisions/db]], [[a|the label]] and myc://work/x. Not orb/bead.", say)).toBe(
      "See db, the label and x. Not orb/bead.",
    );
  });
});
