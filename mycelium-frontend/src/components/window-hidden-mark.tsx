// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useEffect } from "react";
import { markWhileHidden } from "@/lib/window-hidden";

/** Marks `<html>` while the window can't be seen, so every animation pauses
 *  (`lib/window-hidden.ts`). Mounted once, at the root; draws nothing. */
export function WindowHiddenMark(): null {
  useEffect(() => markWhileHidden(), []);
  return null;
}
