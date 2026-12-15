// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A page drawn inside a message: a `mycelium-html` block written in the
 * message, or a `view: html` memory embedded with `![[key]]`. Both draw in the
 * page frame (`components/page-frame.tsx`), capped to `PAGE_CAP` in a message.
 *
 * The block's leading `key: value` lines say what it needs, then the html:
 *
 *   ```mycelium-html
 *   uses: plot
 *   alt: Open tasks by holder, as a bar chart.
 *   <div id="chart"></div>
 *   ```
 *
 * `alt` is the line shown wherever a page can't draw (a notification, search,
 * the TUI). The keys, the cap and worked cases are frozen in
 * contracts/page-blocks.json, which the TUI reads too.
 */

import { usesOf, type ViewSpec } from "@/lib/view-page";

/** The fence a page in a message is written in. */
export const PAGE_LANG = "mycelium-html";

/** The tallest a page draws in a message before Show all, in px. */
export const PAGE_CAP = 480;

/** The keys a block's leading lines may set. */
export const PAGE_KEYS = ["uses", "alt"] as const;

export interface PageBlock extends Pick<ViewSpec, "html" | "uses" | "unknown"> {
  /** One line for places that can't draw the page; null when none was given. */
  alt: string | null;
}

/** A `mycelium-html` block's source read: its leading key lines, then the
 *  html. A line that isn't one of `PAGE_KEYS` starts the html. */
export function pageBlockOf(source: string): PageBlock {
  const lines = source.split("\n");
  const keys: Record<string, string> = {};
  let i = 0;
  for (; i < lines.length; i++) {
    const m = /^([a-z]+):\s?(.*)$/.exec(lines[i]);
    if (!m || !(PAGE_KEYS as readonly string[]).includes(m[1])) break;
    keys[m[1]] = m[2].trim();
  }
  return {
    html: lines.slice(i).join("\n"),
    alt: keys.alt || null,
    ...usesOf(keys.uses ?? ""),
  };
}

/** What a page in a message reads as where it can't draw: its alt line, or a
 *  plain "A page" when it has none. */
export function pageAlt(block: Pick<PageBlock, "alt">): string {
  return block.alt ?? "A page";
}

/** A closed `mycelium-html` fence, as a line of text holds it. */
const PAGE_FENCE = new RegExp(String.raw`^(\x60{3,}|~{3,})${PAGE_LANG}[^\n]*\n([\s\S]*?)^\1[ \t]*$`, "gm");

/** A message's text with each page in it swapped for its alt line, for the
 *  places that show a message as text: a notification, the room list's last
 *  line, read aloud. */
export function withPageAlts(markdown: string): string {
  return markdown.replace(PAGE_FENCE, (_whole, _fence: string, body: string) => pageAlt(pageBlockOf(body.replace(/\n$/, ""))));
}
