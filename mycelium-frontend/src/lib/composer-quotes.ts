// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Block quotes in the composer, as plain markdown `> ` lines. Once a line
 * starts with `> `, the box keeps you in the quote until you leave it:
 *
 * - a paste on a quoted line quotes every line it brings, blank ones as a
 *   bare `>`, so its paragraphs stay one quote;
 * - a new line on a quoted line starts with the same marker;
 * - a new line on an empty quoted line, or Backspace right after a bare
 *   marker, takes the marker off and leaves the quote;
 * - ⌘⇧. quotes the selected lines, or unquotes them when they all are.
 *
 * Each function returns the edit to make, a range of the text and what goes
 * there, so the composer can apply it as one undoable insert. Nothing here
 * draws anything: the box stays plain text.
 */

/** Replace `[start, end)` of the text with `text`, then put the selection at `[selStart, selEnd]`. */
export interface QuoteEdit {
  start: number;
  end: number;
  text: string;
  selStart: number;
  selEnd: number;
}

// One or more `>` markers, each with the space after it if there is one.
const MARKER = /^(?:> ?)+/;

function lineStart(value: string, at: number): number {
  return value.lastIndexOf("\n", at - 1) + 1;
}

function lineEnd(value: string, at: number): number {
  const end = value.indexOf("\n", at);
  return end === -1 ? value.length : end;
}

/** The quote marker that starts the line `at` is on (`"> "`, `">> "`), or null. */
export function quoteMarkerAt(value: string, at: number): string | null {
  const line = value.slice(lineStart(value, at), lineEnd(value, at));
  const m = MARKER.exec(line);
  if (!m) return null;
  // A marker always ends in a space, so the lines it adds read `> text`.
  return m[0].endsWith(" ") ? m[0] : `${m[0]} `;
}

/** Leave the quote from the quoted line at `[start, end)`: the line loses its
 *  marker. Under another quoted line it becomes a blank line with the caret on
 *  the next, since markdown reads a line right under a quote as more of it. */
function leaveQuote(value: string, start: number, end: number): QuoteEdit {
  const under = start > 0 && quoteMarkerAt(value, start - 1) !== null;
  const text = under ? "\n" : "";
  return { start, end, text, selStart: start + text.length, selEnd: start + text.length };
}

/** `text` pasted on a quoted line: every line after the first takes the
 *  marker, a blank one as the bare marker so the quote doesn't break. */
export function quotePaste(text: string, marker: string): string {
  const bare = marker.trimEnd();
  return text
    .replace(/\r\n?/g, "\n")
    .split("\n")
    .map((line, i) => (i === 0 ? line : line.trim() ? `${marker}${line}` : bare))
    .join("\n");
}

/** A new line at the caret: on a quoted line with text, the next line starts
 *  with its marker; on an empty quoted line, the marker comes off instead.
 *  Null when the caret's line isn't quoted, so the box does as usual. */
export function newlineInQuote(value: string, selStart: number, selEnd: number): QuoteEdit | null {
  const marker = quoteMarkerAt(value, selStart);
  if (!marker) return null;
  const start = lineStart(value, selStart);
  const line = value.slice(start, lineEnd(value, selStart));
  if (!line.slice(marker.trimEnd().length).trim()) return leaveQuote(value, start, start + line.length);
  const text = `\n${marker}`;
  return { start: selStart, end: selEnd, text, selStart: selStart + text.length, selEnd: selStart + text.length };
}

/** Backspace right after a line's whole marker takes the marker off, rather
 *  than one space of it. Null otherwise, so Backspace does as usual. */
export function backspaceInQuote(value: string, selStart: number, selEnd: number): QuoteEdit | null {
  if (selStart !== selEnd) return null;
  const marker = quoteMarkerAt(value, selStart);
  if (!marker) return null;
  const start = lineStart(value, selStart);
  const written = value.slice(start, selStart);
  if (written !== marker && written !== marker.trimEnd()) return null;
  return leaveQuote(value, start, selStart);
}

/** Make `edit` in the box as typing would, so one ⌘Z takes it back and the
 *  box's own change handler hears it. Where the browser won't insert as typing
 *  (a test's DOM), it sets the text and says it changed. */
export function applyQuoteEdit(box: HTMLTextAreaElement, edit: QuoteEdit): void {
  box.focus();
  box.setSelectionRange(edit.start, edit.end);
  let done = edit.start === edit.end && !edit.text;
  if (!done) {
    try {
      done = edit.text
        ? document.execCommand("insertText", false, edit.text)
        : document.execCommand("delete", false);
    } catch {
      done = false;
    }
  }
  if (!done) {
    box.setRangeText(edit.text, edit.start, edit.end, "end");
    box.dispatchEvent(new Event("input", { bubbles: true }));
  }
  box.setSelectionRange(edit.selStart, edit.selEnd);
}

/** ⌘⇧. (GitHub's key for it) wherever the layout puts the full stop. */
export function isQuoteChord(e: { key: string; code: string; shiftKey: boolean; altKey: boolean; metaKey: boolean; ctrlKey: boolean }, mac: boolean): boolean {
  return e.code === "Period" && e.shiftKey && !e.altKey && (mac ? e.metaKey : e.ctrlKey);
}

/** ⌘⇧. on the selected lines: quote them all, or, when every line with text
 *  is quoted already, take one level of quote off each. The lines stay selected. */
export function toggleQuote(value: string, selStart: number, selEnd: number): QuoteEdit {
  const start = lineStart(value, selStart);
  // A selection that ends at the start of a line doesn't take that line in.
  const lastAt = selEnd > selStart && value[selEnd - 1] === "\n" ? selEnd - 1 : selEnd;
  const end = lineEnd(value, lastAt);
  const lines = value.slice(start, end).split("\n");
  const quoted = lines.filter((l) => l.trim()).every((l) => l.startsWith(">"));
  const text = lines
    .map((l) => (quoted ? l.replace(/^> ?/, "") : l.trim() ? `> ${l}` : ">"))
    .join("\n");
  return { start, end, text, selStart: start, selEnd: start + text.length };
}
