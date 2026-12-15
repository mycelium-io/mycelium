// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The ghost text after the cursor while a completion list is open: the rest of
 * the highlighted candidate, faint, so `@` shows `lead` beside it when `@lead`
 * is first, and `[[dec` shows `isions/db]]`. It's drawn, never typed: the
 * composer's text, what's sent and what's copied never hold it.
 *
 * It shows only when the candidate really starts with what's typed (a fuzzy
 * match has nothing to add after it), and only at the end of the message, so
 * no text after the cursor has to move to make room for it.
 */
export function ghostOf(
  text: string,
  cursor: number,
  trigger: { start: number; end: number } | null,
  candidate: { insert: string } | undefined,
): string {
  if (!trigger || !candidate) return "";
  if (trigger.end !== cursor || cursor !== text.length) return "";
  const typed = text.slice(trigger.start, cursor);
  if (!candidate.insert.toLowerCase().startsWith(typed.toLowerCase())) return "";
  return candidate.insert.slice(typed.length);
}
