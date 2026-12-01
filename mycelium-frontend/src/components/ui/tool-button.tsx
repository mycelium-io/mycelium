// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * A toolbar's icon button: the icon alone, its name in the tooltip and as its
 * accessible name, and a soft fill while it's pressed. Every control in one
 * toolbar uses it, so they read as one set.
 */

import type { ReactNode } from "react";
import { Tooltip } from "@/components/ui/tooltip";

/** Its look, for a link or other element that should match. */
export const TOOL_BUTTON =
  "grid size-6 place-items-center rounded text-muted-foreground transition-colors hover:bg-hairline hover:text-text focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-accent aria-pressed:bg-hairline aria-pressed:text-text";

export function ToolButton({
  label,
  pressed,
  onClick,
  children,
}: {
  label: string;
  /** Set for a toggle; leave unset for a plain button. */
  pressed?: boolean;
  onClick: () => void;
  children: ReactNode;
}) {
  return (
    <Tooltip content={label}>
      <button type="button" aria-label={label} aria-pressed={pressed} onClick={onClick} className={TOOL_BUTTON}>
        {children}
      </button>
    </Tooltip>
  );
}
