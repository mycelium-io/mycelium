// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Nothing moves while the window can't be seen. When the page is hidden (the
 * desktop app's window minimized, hidden to the tray or behind a closed lid;
 * a browser tab in the background), `<html>` is marked `data-window-hidden`,
 * which pauses every CSS animation (`globals.css`), and anything that animates
 * from a timer stops it until the page is seen again. WebKit on Linux keeps
 * drawing a hidden window's animations, which is where an idle app was found
 * spending its CPU.
 */

export const HIDDEN_ATTR = "data-window-hidden";

/** Whether the page can't be seen now. */
export function windowHidden(doc: Document = document): boolean {
  return doc.visibilityState === "hidden";
}

/** Keeps `<html>`'s mark in step with whether the page can be seen. */
export function markWhileHidden(doc: Document = document): () => void {
  const sync = () => doc.documentElement.toggleAttribute(HIDDEN_ATTR, windowHidden(doc));
  sync();
  doc.addEventListener("visibilitychange", sync);
  return () => {
    doc.removeEventListener("visibilitychange", sync);
    doc.documentElement.removeAttribute(HIDDEN_ATTR);
  };
}
