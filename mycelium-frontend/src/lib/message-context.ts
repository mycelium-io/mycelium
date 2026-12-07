// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Message context: where a message was sent from. A tool posting as its
 * person attaches it as a `mycelium-context` block, one `key: value` per line,
 * so an agent can go where the person was:
 *
 *     ```mycelium-context
 *     ref: geumul:furniture-studio/scene/kitchen
 *     label: Kitchen scene
 *     change: 14
 *     ```
 *
 * The block is for agents, so the app takes it out of the drawn text and
 * shows it as a chip under the message (`MessageContextChip`). The fence name,
 * the reserved keys and how a message splits are frozen in
 * `contracts/message-context.json` (message-context.contract.test.ts), which
 * the hub reads the same way (`app/services/message_context.py`).
 */

export const CONTEXT_FENCE = "mycelium-context";

/** The keys Mycelium reads. Every other key is the tool's own. */
export const RESERVED = ["ref", "label", "url", "agents"] as const;

export interface MessageContext {
  ref: string;
  scheme: string;
  id: string;
  /** The place's name: the tool's `label`, or the last part of the id. */
  label: string;
  /** The place's address, http or https only. */
  url: string | null;
  /** A hint for agents, shown to people only in the raw block. */
  agents: string | null;
  /** The tool's own keys, in the order written. */
  fields: { key: string; value: string }[];
}

export interface SplitMessage {
  /** The text people read, the block taken out. */
  prose: string;
  /** The block as it was written, fences included. */
  block: string | null;
  context: MessageContext | null;
}

const OPEN = /^(`{3,}|~{3,})(.*)$/;
const LINE = /^([A-Za-z][\w-]*)\s*:\s*(.*)$/;
const REF = /^([A-Za-z][\w-]*):(\S+)$/;
const WEB = /^https?:\/\/\S+$/i;

/** The block's context, or null when it has no `ref` that's a `scheme:id`. */
export function parseContext(body: string): MessageContext | null {
  const values: Record<string, string> = {};
  const fields: { key: string; value: string }[] = [];
  for (const raw of body.split("\n")) {
    const m = LINE.exec(raw.trim());
    if (!m || !m[2].trim()) continue;
    const key = m[1];
    const value = m[2].trim();
    const lower = key.toLowerCase();
    if ((RESERVED as readonly string[]).includes(lower)) values[lower] ??= value;
    else fields.push({ key, value });
  }
  const ref = values.ref;
  const r = ref ? REF.exec(ref) : null;
  if (!ref || !r) return null;
  const id = r[2];
  const last = id.split("/").filter(Boolean);
  return {
    ref,
    scheme: r[1],
    id,
    label: values.label ?? last.at(-1) ?? id,
    url: values.url && WEB.test(values.url) ? values.url : null,
    agents: values.agents ?? null,
    fields,
  };
}

/** `text` with its first top-level context block taken out. A block quoted
 *  inside another fence is code, and one without a valid `ref` isn't context:
 *  either way the text comes back as it was. */
export function splitContext(text: string): SplitMessage {
  const lines = text.split("\n");
  let outer: { tick: string; len: number } | null = null;
  for (let i = 0; i < lines.length; i++) {
    const m = OPEN.exec(lines[i]);
    if (!m) continue;
    const mark = m[1];
    const info = m[2].trim();
    if (outer) {
      if (mark[0] === outer.tick && mark.length >= outer.len && !info) outer = null;
      continue;
    }
    if (info !== CONTEXT_FENCE) {
      outer = { tick: mark[0], len: mark.length };
      continue;
    }
    // A context fence at the top level: read to its close.
    let end = -1;
    for (let j = i + 1; j < lines.length; j++) {
      const c = OPEN.exec(lines[j]);
      if (c && c[1][0] === mark[0] && c[1].length >= mark.length && !c[2].trim()) {
        end = j;
        break;
      }
    }
    if (end < 0) break;
    const context = parseContext(lines.slice(i + 1, end).join("\n"));
    if (!context) break;
    const prose = [...lines.slice(0, i), ...lines.slice(end + 1)]
      .join("\n")
      .replace(/\n{3,}/g, "\n\n")
      .trim();
    return { prose, block: lines.slice(i, end + 1).join("\n"), context };
  }
  return { prose: text, block: null, context: null };
}

/** The address a context's url gives as a `[links]` entry: `{id}` where the
 *  ref's id sits in it. Null when the id isn't in the address. */
export function linkTemplate(context: MessageContext): string | null {
  if (!context.url) return null;
  for (const form of [context.id, encodeURIComponent(context.id)]) {
    const at = context.url.indexOf(form);
    if (at >= 0) return context.url.slice(0, at) + "{id}" + context.url.slice(at + form.length);
  }
  return null;
}
