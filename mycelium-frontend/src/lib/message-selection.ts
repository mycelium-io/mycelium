// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

// The text selected inside one message, for that message's selection bar
// (`components/message-actions.tsx`). One listener on the document serves
// every row: a row reads only whether the selection is in it, so selecting in
// one message re-renders that message alone.

import { useSyncExternalStore } from "react";

/** Marks the element holding a message's text: a selection counts only when
 *  it starts and ends inside one of these, in the same message. */
export const MESSAGE_TEXT_ATTR = "data-message-text";

export interface MessageSelection {
  /** The message's text element the selection lies in. */
  body: Element;
  /** What's selected, as plain text. */
  text: string;
  /** Where the selection is drawn, in the viewport. */
  rect: DOMRect;
}

let current: MessageSelection | null = null;
const listeners = new Set<() => void>();
let pointerDown = false;
let attached = false;

const elementOf = (node: Node | null): Element | null =>
  node instanceof Element ? node : (node?.parentElement ?? null);

function read(): MessageSelection | null {
  const s = document.getSelection();
  if (!s || s.isCollapsed || s.rangeCount === 0) return null;
  const text = s.toString().trim();
  if (!text) return null;
  const from = elementOf(s.anchorNode)?.closest(`[${MESSAGE_TEXT_ATTR}]`);
  const to = elementOf(s.focusNode)?.closest(`[${MESSAGE_TEXT_ATTR}]`);
  // Across two messages, or out of one, there's no one message to act on.
  if (!from || from !== to) return null;
  const range = s.getRangeAt(0);
  // A page with no layout (a test's) has no box for the range; the bar then sits at the row's top.
  const rect = typeof range.getBoundingClientRect === "function" ? range.getBoundingClientRect() : new DOMRect();
  return { body: from, text, rect };
}

function publish() {
  const next = read();
  if (next?.body === current?.body && next?.text === current?.text) return;
  current = next;
  for (const l of listeners) l();
}

function attach() {
  if (attached || typeof document === "undefined") return;
  attached = true;
  // While the pointer is dragging out a selection, the bar waits for it to
  // settle; a selection made from the keyboard shows it as it goes.
  document.addEventListener("pointerdown", () => {
    pointerDown = true;
  });
  document.addEventListener("pointerup", () => {
    pointerDown = false;
    // The browser settles a double-click's word after the event.
    requestAnimationFrame(publish);
  });
  document.addEventListener("selectionchange", () => {
    if (!pointerDown || !current) publish();
    // A selection cleared mid-drag (a click elsewhere) takes the bar away at once.
    else if (document.getSelection()?.isCollapsed) publish();
  });
}

function subscribe(listener: () => void) {
  attach();
  listeners.add(listener);
  return () => listeners.delete(listener);
}

/** The selection, when it lies inside `row`'s message text; null otherwise. */
export function useSelectionIn(row: Element | null): MessageSelection | null {
  return useSyncExternalStore(
    subscribe,
    () => (row && current && row.contains(current.body) ? current : null),
    () => null,
  );
}

/** Clears the page's selection, once an action has taken it. */
export function clearSelection() {
  document.getSelection()?.removeAllRanges();
}
