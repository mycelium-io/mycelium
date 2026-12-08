// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useEffect } from "react";
import { carriesLink } from "@/lib/dropped-link";

/** Whether a drag carries what the web view would open in place of the app:
 *  files, or a link. Not a card, and not plain text. */
function opensByDefault(e: DragEvent): boolean {
  const types = Array.from(e.dataTransfer?.types ?? []);
  return types.includes("Files") || carriesLink(types);
}

/**
 * A file or a link dropped anywhere but a drop target does nothing.
 *
 * Without this, a file or link let go of outside the composer is what the web
 * view opens by default: the browser, and the desktop app with it, replaced
 * the whole app with the dropped file or page. A drop target (the composer, a
 * room folder, a board column) takes the drag first and cancels it itself, so
 * this only acts on the drags nobody took: it says no drop is allowed there,
 * and cancels the drop if one comes. Plain text is left alone, so text can
 * still be dragged within a text box. Mounted once, at the root.
 */
export function StrayDropGuard(): null {
  useEffect(() => {
    const over = (e: DragEvent) => {
      if (e.defaultPrevented || !opensByDefault(e)) return;
      e.preventDefault();
      if (e.dataTransfer) e.dataTransfer.dropEffect = "none";
    };
    const drop = (e: DragEvent) => {
      if (e.defaultPrevented || !opensByDefault(e)) return;
      e.preventDefault();
    };
    window.addEventListener("dragover", over);
    window.addEventListener("drop", drop);
    return () => {
      window.removeEventListener("dragover", over);
      window.removeEventListener("drop", drop);
    };
  }, []);
  return null;
}
