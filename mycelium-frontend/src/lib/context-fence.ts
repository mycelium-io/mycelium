// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A `mycelium-context` fence: where a tool's user was when a message was
 * sent, so an agent can reproduce it. One `key: value` per line. `ref` (a
 * `scheme:id`) is required. `agents` is a hint written for agents. Every
 * other line is a field, kept in the order written.
 *
 *     ```mycelium-context
 *     ref: geumul:furniture-studio/scene/kitchen
 *     change: 14
 *     selected: chair
 *     agents: run geumul ref or geumul render on this ref
 *     ```
 */

export const CONTEXT_FENCE = "mycelium-context";

export interface ContextField {
  key: string;
  value: string;
}

export interface MessageContext {
  ref: string;
  scheme: string;
  id: string;
  fields: ContextField[];
  /** What the tool asks agents to do with it, if it says. */
  agents: string | null;
}

const LINE = /^([A-Za-z][\w-]*)\s*:\s*(.*)$/;
const REF = /^([A-Za-z][\w-]*):(\S+)$/;

/** The fence's context, or null when it has no `ref` that's a `scheme:id`. */
export function parseContext(source: string): MessageContext | null {
  let ref: string | null = null;
  let agents: string | null = null;
  const fields: ContextField[] = [];
  for (const raw of source.split("\n")) {
    const m = LINE.exec(raw.trim());
    if (!m) continue;
    const key = m[1].toLowerCase();
    const value = m[2].trim();
    if (!value) continue;
    if (key === "ref") ref = value;
    else if (key === "agents") agents = value;
    else fields.push({ key: m[1], value });
  }
  const r = ref ? REF.exec(ref) : null;
  if (!ref || !r) return null;
  return { ref, scheme: r[1], id: r[2], fields, agents };
}

/** Short enough to sit in a chip; a longer value waits behind More. */
export const CHIP_MAX = 28;
