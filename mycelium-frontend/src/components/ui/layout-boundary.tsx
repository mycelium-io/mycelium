// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useLayoutEffect, useRef, type ReactNode } from "react";
import { cn } from "@/lib/utils";

/**
 * Holds its children at the pixel size of the box it fills, with its overflow
 * hidden, so WebKit can lay them out on their own. A box sized by flex or by a
 * percentage is laid out again whenever anything around it is, and WebKit (the
 * desktop app) lays the room's side column out again for every character typed
 * in the composer, though nothing in it changed. A box with a fixed width and
 * height and hidden overflow is where WebKit stops.
 *
 * The size follows the parent through a ResizeObserver and is written straight
 * to the element, not through React: the observer runs before the frame is
 * drawn and the browser lays out again then, so a dragged panel's contents
 * never trail the divider by a frame.
 */
export function LayoutBoundary({ children, className }: { children: ReactNode; className?: string }) {
  const ref = useRef<HTMLDivElement>(null);

  useLayoutEffect(() => {
    const el = ref.current;
    const parent = el?.parentElement;
    if (!el || !parent || typeof ResizeObserver === "undefined") return;
    const observer = new ResizeObserver(([entry]) => {
      const { width, height } = entry.contentRect;
      el.style.flex = "none";
      el.style.width = `${width}px`;
      el.style.height = `${height}px`;
    });
    observer.observe(parent);
    return () => observer.disconnect();
  }, []);

  return (
    <div
      ref={ref}
      data-slot="layout-boundary"
      className={cn("overflow-hidden", className)}
      // Until the first measure it fills the parent as a flex child would.
      style={{ flex: "1 1 0%", minWidth: 0, minHeight: 0 }}
    >
      {children}
    </div>
  );
}
