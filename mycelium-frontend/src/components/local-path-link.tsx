// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useState, type ReactNode } from "react";
import { FolderOpen } from "lucide-react";
import { Tooltip } from "@/components/ui/tooltip";
import { revealPath } from "@/lib/local-paths";

const SHOW = "Show in folder";

/**
 * A file path in a message, as written, then a small folder button that shows
 * it in the file manager (`lib/local-paths.ts`). Like a thread id's link, the
 * mark is the app's, after the words, and the words stay the sender's.
 */
export function LocalPathLink({
  path,
  code = false,
  children,
}: {
  /** The path to show: absolute, or under `~/`. */
  path: string;
  /** It was written as a code span, and stays one. */
  code?: boolean;
  children: ReactNode;
}) {
  const [failed, setFailed] = useState<string | null>(null);
  const show = () => {
    setFailed(null);
    revealPath(path).catch((e: unknown) => setFailed(e instanceof Error ? e.message : String(e)));
  };
  return (
    <>
      {code ? <code>{children}</code> : children}
      <Tooltip content={failed ?? `${SHOW}: ${path}`}>
        <button
          type="button"
          onClick={show}
          aria-label={`${SHOW}: ${path}`}
          // Centered on the line's lowercase letters, like a thread id's link.
          className="ml-0.5 inline-flex size-[1.15em] items-center justify-center rounded align-[-0.075em] text-accent/80 transition-colors hover:bg-accent-soft hover:text-accent"
        >
          <FolderOpen aria-hidden className="size-[0.8em]" />
        </button>
      </Tooltip>
    </>
  );
}
