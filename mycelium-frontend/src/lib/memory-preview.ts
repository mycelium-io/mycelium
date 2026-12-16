// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import type { Memory, MemorySummary } from "@/lib/api";
import { plainLinks } from "@/lib/message-links";

/** Plain text for a memory's value: prose as written, anything else as JSON. */
export function memoryValueText(value: unknown): string {
  if (typeof value === "string") return value;
  if (typeof value === "object" && value !== null) {
    const obj = value as Record<string, unknown>;
    if (typeof obj.text === "string") return obj.text;
    return JSON.stringify(value, null, 0);
  }
  return String(value);
}

/** First meaningful line of some text, as a title: skips blanks and `---`,
 *  drops a leading heading marker, capped in length. */
export function firstLine(text: string): string {
  const line = text.split("\n").map(l => l.trim()).find(l => l && !l.startsWith("---"));
  // Cut by character, not UTF-16 unit, as the hub cuts (contracts/memory-title.json).
  return Array.from((line ?? "").replace(/^#+\s*/, "")).slice(0, 120).join("");
}

/** What a memory is called: an explicit `title` in its structured value, else the
 *  first line of its prose, read whichever way the store hands the body over
 *  (`{text:…}`, a bare string, or `content_text`), else its key. One derivation,
 *  so a task named on the board and named in the channel never disagree (#889). */
export function memoryTitle(memory: Memory | MemorySummary): string {
  // A list's entry comes named: the hub works the title out by this same rule.
  if ("title" in memory) return memory.title || memory.key;
  const value = memory.value;
  if (value && typeof value === "object" && !Array.isArray(value)) {
    const title = (value as Record<string, unknown>).title;
    if (typeof title === "string" && title.trim()) return title.trim();
  }
  const body =
    typeof value === "string"
      ? value
      : value && typeof value === "object" && typeof (value as { text?: unknown }).text === "string"
        ? (value as { text: string }).text
        : (memory.content_text ?? memory.key);
  return firstLine(body) || memory.key;
}

/** A memory as the hub's light list gives it, named by {@link memoryTitle}:
 *  what a list reads from a hub that has no light list. */
export function memorySummaryOf(memory: Memory): MemorySummary {
  const value = memory.value;
  return {
    key: memory.key,
    title: memoryTitle(memory),
    structured: !!value && typeof value === "object" && !("text" in (value as object)),
    version: memory.version,
    created_by: memory.created_by,
    updated_by: memory.updated_by ?? null,
    updated_at: memory.updated_at,
    tags: memory.tags ?? null,
    expandable: memory.expandable ?? false,
    meta: memory.meta ?? null,
    episode: memory.episode ?? null,
  };
}

// The hovercard shows an excerpt, not a rendered document: markdown syntax is
// flattened to the text it decorates so a cut-off construct can't leave a
// dangling marker on screen.
function flattenLine(line: string): string {
  // A memory link by its label, else its key, found as the chat finds them.
  return plainLinks(line, (key, label) => label ?? key)
    .replace(/^\s{0,3}#{1,6}\s+/, "")
    .replace(/^\s{0,3}>\s?/, "")
    .replace(/^\s{0,3}([-*+]|\d+\.)\s+/, "• ")
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, (_m, text) => text)
    .replace(/`([^`]*)`/g, "$1")
    .replace(/(\*\*|__)(.+?)\1/g, "$2")
    .replace(/(\*|_)(.+?)\1/g, "$2")
    .trim();
}

/** Markdown flattened to plain lines: fences dropped, blank runs collapsed. */
export function flattenMarkdown(body: string): string[] {
  const lines: string[] = [];
  let inFence = false;
  for (const raw of body.split("\n")) {
    if (/^\s*(```|~~~)/.test(raw)) {
      inFence = !inFence;
      continue;
    }
    if (inFence) {
      lines.push(raw.trim());
      continue;
    }
    // A setext underline or a horizontal rule is decoration with no text.
    if (/^\s*([-*_=])\1{2,}\s*$/.test(raw)) continue;
    const line = flattenLine(raw);
    if (!line && (lines.length === 0 || lines[lines.length - 1] === "")) continue;
    lines.push(line);
  }
  while (lines.length > 0 && lines[lines.length - 1] === "") lines.pop();
  return lines;
}

export interface MemoryPreview {
  /** Excerpt lines, already clipped to the line and character budgets. */
  lines: string[];
  /** True when the body ran past the budget, so the card can say so. */
  truncated: boolean;
  /** True when there is no body at all — the card shows a placeholder. */
  empty: boolean;
}

const MAX_LINES = 12;
const MAX_CHARS = 520;

/** A short excerpt of a memory's body for the rail hovercard. */
export function memoryPreview(
  memory: Pick<Memory, "value" | "content_text">,
  { maxLines = MAX_LINES, maxChars = MAX_CHARS } = {},
): MemoryPreview {
  const body = memoryValueText(memory.value) || memory.content_text || "";
  const all = flattenMarkdown(body);
  if (all.length === 0) return { lines: [], truncated: false, empty: true };

  const lines: string[] = [];
  let used = 0;
  let truncated = false;
  for (const line of all.slice(0, maxLines)) {
    const room = maxChars - used;
    if (room <= 0) {
      truncated = true;
      break;
    }
    if (line.length > room) {
      lines.push(`${clipAtWord(line, room)}…`);
      truncated = true;
      break;
    }
    lines.push(line);
    used += line.length + 1;
  }
  return { lines, truncated: truncated || lines.length < all.length, empty: false };
}

function clipAtWord(line: string, limit: number): string {
  const head = line.slice(0, limit);
  const space = head.lastIndexOf(" ");
  return (space > limit * 0.6 ? head.slice(0, space) : head).trimEnd();
}

/** Vertical placement for a card anchored to a row, clamped to the viewport. */
export function previewCardTop(
  anchorTop: number,
  anchorHeight: number,
  cardHeight: number,
  viewportHeight: number,
  margin = 12,
): number {
  const centered = anchorTop + anchorHeight / 2 - cardHeight / 2;
  const lowest = viewportHeight - cardHeight - margin;
  if (lowest < margin) return margin;
  return Math.min(Math.max(centered, margin), lowest);
}
