// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import {
  backspaceInQuote,
  newlineInQuote,
  quoteMarkerAt,
  quotePaste,
  toggleQuote,
  type QuoteEdit,
} from "@/lib/composer-quotes";

const apply = (value: string, e: QuoteEdit) => value.slice(0, e.start) + e.text + value.slice(e.end);

describe("quoteMarkerAt", () => {
  it("reads the marker that starts the caret's line, nested ones too", () => {
    expect(quoteMarkerAt("hi\n> there", 6)).toBe("> ");
    expect(quoteMarkerAt(">> deep", 3)).toBe(">> ");
    expect(quoteMarkerAt(">tight", 3)).toBe("> ");
    expect(quoteMarkerAt("plain\n> q", 2)).toBeNull();
    expect(quoteMarkerAt("a > b", 4)).toBeNull();
  });
});

describe("quotePaste", () => {
  it("quotes every pasted line after the first, keeping paragraphs in one quote", () => {
    expect(quotePaste("first para\n\nsecond para\r\nthird", "> ")).toBe("first para\n>\n> second para\n> third");
  });

  it("leaves a one-line paste alone", () => {
    expect(quotePaste("just this", "> ")).toBe("just this");
  });
});

describe("newlineInQuote", () => {
  it("continues the quote on the next line", () => {
    const value = "> one";
    const edit = newlineInQuote(value, 5, 5)!;
    expect(apply(value, edit)).toBe("> one\n> ");
    expect(edit.selStart).toBe(8);
  });

  it("leaves the quote from an empty quoted line, a blank line apart so markdown ends the quote", () => {
    const value = "> one\n> ";
    const edit = newlineInQuote(value, 8, 8)!;
    expect(apply(value, edit)).toBe("> one\n\n");
    expect(edit.selStart).toBe(7);
  });

  it("just drops the marker when nothing quoted is above it", () => {
    expect(apply("> ", newlineInQuote("> ", 2, 2)!)).toBe("");
  });

  it("does nothing outside a quote", () => {
    expect(newlineInQuote("plain", 5, 5)).toBeNull();
  });
});

describe("backspaceInQuote", () => {
  it("takes off the whole marker right after it", () => {
    const value = "> one\n> ";
    expect(apply(value, backspaceInQuote(value, 8, 8)!)).toBe("> one\n\n");
  });

  it("does nothing once there's text after the marker, or a selection", () => {
    expect(backspaceInQuote("> one", 5, 5)).toBeNull();
    expect(backspaceInQuote("> one", 0, 5)).toBeNull();
  });
});

describe("toggleQuote", () => {
  it("quotes the selected lines, blank ones as a bare marker, and keeps them selected", () => {
    const value = "intro\nline one\n\nline two\noutro";
    const from = value.indexOf("line one") + 3;
    const to = value.indexOf("line two") + 2;
    const edit = toggleQuote(value, from, to);
    expect(apply(value, edit)).toBe("intro\n> line one\n>\n> line two\noutro");
    expect(apply(value, edit).slice(edit.selStart, edit.selEnd)).toBe("> line one\n>\n> line two");
  });

  it("unquotes when every line with text is quoted", () => {
    const value = "> a\n>\n> b";
    expect(apply(value, toggleQuote(value, 0, value.length))).toBe("a\n\nb");
  });

  it("quotes the caret's line with no selection", () => {
    expect(apply("a\nb", toggleQuote("a\nb", 2, 2))).toBe("a\n> b");
  });
});
