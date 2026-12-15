// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A room's Links view: what its messages pointed at outside Mycelium, read
 * from message search (`has:link` and `has:ref`). Nothing is stored for it.
 *
 * Two lists. Web links are each http(s) address a message posted, one row per
 * message and address, newest first. References are each `scheme:id` the room
 * named, one row per reference (any `@version` folded in), shown as the room
 * last wrote it, with how many messages named it.
 */

import type { MessageSearchHit } from "@/lib/message-search";

/** Where a message was said: the channel (null) or a task's thread. */
export interface LinkOrigin {
  messageId: string;
  by: string;
  at: string;
  /** The thread's episode URN, or null for the channel. */
  thread: string | null;
  taskKey: string | null;
  taskTitle: string | null;
}

export interface WebLink extends LinkOrigin {
  url: string;
  host: string;
  /** The text the message gave it, as `[title](url)`; null for a bare address. */
  title: string | null;
}

export interface Reference extends LinkOrigin {
  scheme: string;
  /** `scheme:id`, without any version: what the row stands for. */
  base: string;
  /** As the room last wrote it, `@version` included. */
  latest: string;
  /** How many messages named it, any version. */
  messages: number;
}

// The hub's `message_search._REF`, so a reference here is one search answers
// `ref:` for. Nothing that would make it part of a longer word, path or
// address may come right before or after it.
export const REF = /(?<![\w:/.@-])([A-Za-z][\w-]*:[A-Za-z0-9](?:[\w./-]*[A-Za-z0-9])?(?:@[\w.-]*[A-Za-z0-9])?)(?![\w:/@-])/g;

/** The `scheme:id[@version]` references `text` names, first-seen, as the hub reads them. */
export function referencesIn(text: string): string[] {
  return [...new Set([...(text ?? "").matchAll(REF)].map((m) => m[1]))];
}

// A markdown link's text and address, or a bare address. A bare one stops
// before trailing punctuation that ends the sentence it's in.
const MD_LINK = /\[([^\]\n]+)\]\((https?:\/\/[^\s)]+)\)/g;
const BARE = /https?:\/\/[^\s<>()[\]`"']+[^\s<>()[\]`"'.,;:!?]/g;

/** Each http(s) address in `text`, once, with the text a markdown link gave it. */
export function addressesIn(text: string): { url: string; title: string | null }[] {
  const out = new Map<string, string | null>();
  for (const m of (text ?? "").matchAll(MD_LINK)) {
    const title = m[1].trim();
    out.set(m[2], title && title !== m[2] ? title : null);
  }
  for (const m of (text ?? "").replace(MD_LINK, " ").matchAll(BARE)) {
    if (!out.has(m[0])) out.set(m[0], null);
  }
  return [...out.entries()].map(([url, title]) => ({ url, title }));
}

function hostOf(url: string): string | null {
  try {
    return new URL(url).hostname.replace(/^www\./, "");
  } catch {
    return null;
  }
}

function originOf(hit: MessageSearchHit): LinkOrigin {
  return {
    messageId: hit.message.id,
    by: hit.message.sender_handle,
    at: hit.message.created_at,
    thread: hit.thread,
    taskKey: hit.task_key,
    taskTitle: hit.task_title,
  };
}

const newestFirst = (a: { at: string }, b: { at: string }) => b.at.localeCompare(a.at);

/** One row per message and address, newest first. */
export function webLinksOf(hits: MessageSearchHit[]): WebLink[] {
  const out: WebLink[] = [];
  for (const hit of hits) {
    for (const { url, title } of addressesIn(hit.message.content)) {
      const host = hostOf(url);
      if (host) out.push({ ...originOf(hit), url, host, title });
    }
  }
  return out.sort(newestFirst);
}

/** One row per reference, newest first: who named it last, where, and how often. */
export function referencesOf(hits: MessageSearchHit[]): Reference[] {
  const rows = new Map<string, Reference>();
  for (const hit of [...hits].sort((a, b) => b.message.created_at.localeCompare(a.message.created_at))) {
    const seen = new Set<string>();
    for (const ref of referencesIn(hit.message.content)) {
      const base = ref.split("@")[0];
      const key = base.toLowerCase();
      if (seen.has(key)) continue;
      seen.add(key);
      const row = rows.get(key);
      if (row) row.messages += 1;
      else rows.set(key, { ...originOf(hit), scheme: base.slice(0, base.indexOf(":")), base, latest: ref, messages: 1 });
    }
  }
  return [...rows.values()].sort(newestFirst);
}

/** References grouped by scheme, the scheme named most recently first. */
export function bySchemes(refs: Reference[]): [string, Reference[]][] {
  const out = new Map<string, Reference[]>();
  for (const r of refs) out.set(r.scheme, [...(out.get(r.scheme) ?? []), r]);
  return [...out.entries()];
}

export type Where = "any" | "channel" | { task: string };

export interface LinkFilter {
  query: string;
  by: string | null;
  where: Where;
}

export const NO_LINK_FILTER: LinkFilter = { query: "", by: null, where: "any" };

/** The rows `f` leaves: by who posted, where, and words in the row's text. */
export function filterLinks<T extends LinkOrigin>(rows: T[], f: LinkFilter, text: (row: T) => string): T[] {
  const q = f.query.trim().toLowerCase();
  return rows.filter(
    (r) =>
      (!f.by || r.by === f.by) &&
      (f.where === "any" || (f.where === "channel" ? !r.thread : r.taskKey === f.where.task)) &&
      (!q || text(r).toLowerCase().includes(q)),
  );
}

/** Everyone who posted one of `rows`, by name. */
export function postersOf(rows: LinkOrigin[]): string[] {
  return [...new Set(rows.map((r) => r.by))].sort((a, b) => a.localeCompare(b));
}

/** The tasks `rows` were posted in, by title. */
export function tasksOf(rows: LinkOrigin[]): { key: string; title: string }[] {
  const out = new Map<string, string>();
  for (const r of rows) if (r.taskKey) out.set(r.taskKey, r.taskTitle || r.taskKey);
  return [...out.entries()].map(([key, title]) => ({ key, title })).sort((a, b) => a.title.localeCompare(b.title));
}
