// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Whether the page should hold its endless animations still: the person asked
 * for reduced motion, or the desktop app marked `<html>` because WebKit draws
 * its window on the CPU (Linux; `mycelium-desktop/src-tauri/src/motion.rs`),
 * where such an animation repaints the page on every frame. The CSS side of
 * the mark is in `globals.css`.
 */

export const REDUCE_MOTION_ATTR = "data-reduce-motion";

export function reduceMotion(doc: Document | undefined = typeof document === "undefined" ? undefined : document): boolean {
  if (!doc) return false;
  if (doc.documentElement.hasAttribute(REDUCE_MOTION_ATTR)) return true;
  return doc.defaultView?.matchMedia?.("(prefers-reduced-motion: reduce)").matches === true;
}
