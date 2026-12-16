// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Everything a message's text can link to, found in one pass.
 *
 * `findLinks` reads a run of prose once and returns the spans in it that link
 * somewhere, each with its kind, never overlapping. Every place that draws or
 * reads message text takes its links from here: the chat, threads, the stream
 * and memory bodies (`components/markdown-content.tsx`), and the text that's
 * read aloud or previewed (`plainLinks`). The TUI reads the same cases from
 * `contracts/message-links.json`.
 *
 * One rule holds for every kind: a span never starts or ends inside a word.
 * It starts at the text's start, or after whitespace, an opening bracket or a
 * quote; a mention only after whitespace, `(` or `<`, as the hub reads one.
 * It can't end right before a letter, digit or underscore, or before a mark
 * that joins words into one (`./:@#~-` or a backslash), unless that mark ends
 * the text or is followed by something that isn't a word (a full stop, then a
 * space).
 *
 * When two kinds could claim the same text, the first tier wins:
 *   1. explicit syntax: `[[key]]`, `![[key]]`, `myc://`, URLs, emails,
 *      `file://`, and the person's own `scheme:id` references;
 *   2. a mention, `@name`, `@~name` or `@!name`;
 *   3. a `/skill`, and a thread id the room has;
 *   4. inferred with evidence: a memory key the room has, then a path that's
 *      rooted or ends in a file's extension.
 * Anything else is prose: `orb/bead`, `and/or`, `1/2`, `v3.2.2`.
 *
 * Code is left alone, with one exception (`codeSpanLink`): a code span that is
 * exactly one memory key, path or thread id links whole, the way agents quote
 * a key.
 */

// Only modules with no app in them, so anything can read links (uploads, the
// preview, read-aloud) without pulling in the app's data layer.
import { HANDLE_PATTERN } from "@/lib/mentions";
import { PATH_SOURCE, isPath } from "@/lib/path-shape";
import { linkTokenSource, type Links } from "@/lib/ref-shape";

export type LinkKind =
  | "wikilink"
  | "myc"
  | "url"
  | "email"
  | "file-url"
  | "ref"
  | "mention"
  | "skill"
  | "thread"
  | "memory-key"
  | "path";

export interface LinkSpan {
  kind: LinkKind;
  start: number;
  end: number;
  /** The span's text, as written. */
  text: string;
}

/** What the room knows, for the kinds that need evidence. */
export interface LinkContext {
  /** The person's own `scheme:id` link addresses (`lib/autolinks.ts`). */
  links?: Links | null;
  /** Whether a thread id names one of the room's threads. */
  hasThread?: (id: string) => boolean;
  /** The room's memory keys. */
  memoryKeys?: ReadonlySet<string>;
}

const WORD = /[\p{L}\p{N}_]/u;
/** Marks that join words into one token: a span never ends against one. */
const JOIN = /[./:@#~\\-]/;
/** What may come just before a span: whitespace, an opening bracket or a quote. */
const OPENS = /[\s([{<"'“‘]/;
/** Before a mention, only what the hub takes (`contracts/mentions.json`):
 *  whitespace, `(` or `<`, so the chat draws exactly the mentions that ask. */
const OPENS_MENTION = /[\s(<]/;

/** The same, as a lookbehind each pattern starts with: the engine then tries a
 *  match only where a span may start, so a long unbroken word (a pasted hash)
 *  is read once, not once from every letter. */
const STARTS = String.raw`(?<=^|[\s([{<"'“‘])`;
const STARTS_MENTION = String.raw`(?<=^|[\s(<])`;

function startsClean(text: string, i: number, opens: RegExp): boolean {
  return i === 0 || opens.test(text[i - 1]);
}

function endsClean(text: string, j: number): boolean {
  if (j >= text.length) return true;
  const after = text[j];
  if (WORD.test(after)) return false;
  // A joining mark ends a span only when no word follows it: `x.html.` ends a
  // sentence, `x.html.bak` is a longer name.
  if (JOIN.test(after)) return j + 1 >= text.length || !WORD.test(text[j + 1]);
  return true;
}

/** A URL's end, as GFM reads one: trailing punctuation off, and a closing
 *  bracket only when the URL opened one. */
function trimUrl(url: string): string {
  let out = url.replace(/[.,;:!?'"*_~]+$/, "");
  while (out.endsWith(")") && (out.match(/\(/g)?.length ?? 0) < (out.match(/\)/g)?.length ?? 0)) {
    out = out.slice(0, -1).replace(/[.,;:!?'"*_~]+$/, "");
  }
  return out;
}

interface Kind {
  kind: LinkKind;
  tier: number;
  source: string;
  /** Trims a match to its real end. */
  trim?: (match: string) => string;
  /** Whether the room's evidence lets this match link. */
  valid?: (text: string, ctx: LinkContext) => boolean;
}

const KINDS: Kind[] = [
  { kind: "wikilink", tier: 0, source: String.raw`!?\[\[[^\]\n]+\]\]` },
  { kind: "myc", tier: 0, source: String.raw`myc:\/\/[^\s)\]>"'\`]*[^\s)\]>"'\`.,;:!?]` },
  { kind: "file-url", tier: 0, source: String.raw`file:\/\/[^\s)\]>"'\`]*[^\s)\]>"'\`.,;:!?]` },
  { kind: "url", tier: 0, source: String.raw`(?:https?:\/\/|www\.)[^\s<>"'\`]+`, trim: trimUrl },
  { kind: "email", tier: 0, source: String.raw`[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}` },
  // A person signed in by email has their address as their handle: `@june@example.com`.
  { kind: "mention", tier: 1, source: String.raw`@[~!]?${HANDLE_PATTERN}(?:@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)+)?` },
  { kind: "skill", tier: 2, source: String.raw`\/[a-z0-9](?:[a-z0-9._-]*[a-z0-9])?` },
  { kind: "thread", tier: 2, source: String.raw`[0-9a-f]{8}`, valid: (t, ctx) => ctx.hasThread?.(t) ?? false },
  {
    kind: "memory-key",
    tier: 3,
    source: String.raw`\w[\w.+-]*(?:\/[\w.+-]*\w)+`,
    valid: (t, ctx) => ctx.memoryKeys?.has(t) ?? false,
  },
  { kind: "path", tier: 4, source: PATH_SOURCE, valid: (t) => isPath(t) },
];

/** The kinds this context can find, with the person's references among the explicit ones. */
function kindsFor(ctx: LinkContext): Kind[] {
  const own = linkTokenSource(ctx.links ?? null);
  return own ? [{ kind: "ref", tier: 0, source: own }, ...KINDS] : KINDS;
}

/** Every candidate of one kind: clean at both ends and with its evidence. */
function candidates(text: string, k: Kind, ctx: LinkContext): LinkSpan[] {
  const out: LinkSpan[] = [];
  const re = new RegExp((k.kind === "mention" ? STARTS_MENTION : STARTS) + k.source, "g");
  for (let m = re.exec(text); m; m = re.exec(text)) {
    const found = k.trim ? k.trim(m[0]) : m[0];
    const start = m.index;
    const end = start + found.length;
    const opens = k.kind === "mention" ? OPENS_MENTION : OPENS;
    if (found && startsClean(text, start, opens) && endsClean(text, end) && (k.valid?.(found, ctx) ?? true)) {
      out.push({ kind: k.kind, start, end, text: found });
      re.lastIndex = end;
    } else {
      // A match that can't link may hide one that starts inside it.
      re.lastIndex = start + 1;
    }
  }
  return out;
}

/** The spans in `text` that link somewhere, in order, never overlapping. */
export function findLinks(text: string, ctx: LinkContext = {}): LinkSpan[] {
  const kinds = kindsFor(ctx);
  const taken: LinkSpan[] = [];
  for (const tier of [0, 1, 2, 3, 4]) {
    for (const k of kinds.filter((x) => x.tier === tier)) {
      for (const span of candidates(text, k, ctx)) {
        if (!taken.some((t) => span.start < t.end && t.start < span.end)) taken.push(span);
      }
    }
  }
  return taken.sort((a, b) => a.start - b.start);
}

/** The one link a code span is, when the whole span is exactly a memory key,
 *  a path or a thread id; null for any other code. */
export function codeSpanLink(text: string, ctx: LinkContext = {}): LinkSpan | null {
  const spans = findLinks(text, ctx);
  const [only] = spans;
  if (spans.length !== 1 || only.start !== 0 || only.end !== text.length) return null;
  return only.kind === "memory-key" || only.kind === "path" || only.kind === "thread" ? only : null;
}

/** What a `[[key]]`, `![[key]]` or `[[key|label]]` names: its key and label. */
export function wikilinkParts(text: string): { key: string; label: string | null; embed: boolean } {
  const embed = text.startsWith("!");
  const inner = text.slice(embed ? 3 : 2, -2);
  const pipe = inner.indexOf("|");
  const key = (pipe === -1 ? inner : inner.slice(0, pipe)).split("#")[0].trim();
  const label = pipe === -1 ? null : inner.slice(pipe + 1).trim() || null;
  return { key, label, embed };
}

/**
 * `text` with each memory link (`[[key]]`, `![[key]]`, `myc://key`) written
 * as `say` gives it, and nothing else changed: the text a preview shows or
 * read-aloud says, from the same spans the chat draws.
 */
export function plainLinks(text: string, say: (key: string, label: string | null) => string): string {
  let out = "";
  let at = 0;
  for (const span of findLinks(text)) {
    if (span.kind !== "wikilink" && span.kind !== "myc") continue;
    const { key, label } =
      span.kind === "wikilink" ? wikilinkParts(span.text) : { key: span.text.slice("myc://".length), label: null };
    out += text.slice(at, span.start) + say(key, label);
    at = span.end;
  }
  return out + text.slice(at);
}
