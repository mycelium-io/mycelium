// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A link dragged in from a browser, or from elsewhere on the page. Left to the
 * web view, a dropped link loads that address in place of the app, so the
 * composer takes it as text and every other place ignores it
 * (`StrayDropGuard`).
 */

/** Whether a drag carries a link: an address, not files or plain text. */
export function carriesLink(types: readonly string[]): boolean {
  return types.includes("text/uri-list") && !types.includes("Files");
}

/** The link a drop carries: the first address in its `text/uri-list` (whose `#`
 *  lines are comments), or its plain text when that is a web address. */
export function droppedLink(data: Pick<DataTransfer, "getData">): string | null {
  const listed = data
    .getData("text/uri-list")
    .split(/\r?\n/)
    .map((line) => line.trim())
    .find((line) => line && !line.startsWith("#"));
  if (listed) return listed;
  const text = data.getData("text/plain").trim();
  return /^https?:\/\/\S+$/.test(text) ? text : null;
}

/** `text` with `link` put in place of `start`..`end`, with a space either side
 *  where it would otherwise run into a word, and where the caret goes after it. */
export function insertLink(text: string, start: number, end: number, link: string): { text: string; caret: number } {
  const before = text.slice(0, start);
  const after = text.slice(end);
  const lead = before && !/\s$/.test(before) ? " " : "";
  const trail = after && !/^\s/.test(after) ? " " : "";
  const inserted = `${lead}${link}${trail}`;
  return { text: before + inserted + after, caret: before.length + lead.length + link.length };
}
