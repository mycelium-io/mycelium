// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useEffect, useState, type RefObject } from "react";

/** How far outside the view a thing counts as near: about a screen each way. */
const NEAR = "1200px 0px";

/** The nearest ancestor that scrolls, or null for the page itself. */
export function scrollParent(el: HTMLElement): HTMLElement | null {
  for (let p = el.parentElement; p; p = p.parentElement) {
    const { overflowY } = getComputedStyle(p);
    if (overflowY === "auto" || overflowY === "scroll") return p;
  }
  return null;
}

/**
 * Whether `el` is near the part of its list that's in view; always true while
 * `watch` is false. Measured against the list that scrolls it (a channel's own
 * scroller), not the window, since the window's margin can't reach past a
 * scroller's edge. With `once`, it stays true after the first time, for work
 * that's worth keeping once done (a code block's colors).
 */
export function useNear(el: RefObject<HTMLElement | null>, watch: boolean, { once = false } = {}): boolean {
  // With nothing to watch with, everything is near.
  const [near, setNear] = useState(() => !watch || typeof IntersectionObserver === "undefined");
  useEffect(() => {
    if (!watch || !el.current || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver(
      (entries) => {
        const now = entries.some((e) => e.isIntersecting);
        setNear(now);
        if (now && once) observer.disconnect();
      },
      { root: scrollParent(el.current), rootMargin: NEAR },
    );
    observer.observe(el.current);
    return () => observer.disconnect();
  }, [el, watch, once]);
  return near;
}
