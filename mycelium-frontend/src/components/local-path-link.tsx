// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useState, type ReactNode } from "react";
import { Copy, FolderOpen } from "lucide-react";
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu";
import { copyText } from "@/lib/clipboard";
import { useHubFileActions } from "@/lib/hub-files";
import { revealPath } from "@/lib/local-paths";

/**
 * A file path in a message, as written, marked with a dotted underline that a
 * click opens into a menu: the path, then Show in Finder (the file manager,
 * `lib/local-paths.ts`) and Copy path. The words stay the sender's; the mark
 * under them is the app's. It's never a link that opens anything, since
 * anyone in the room can write a path.
 *
 * The trigger is an inline span, not a button, so a long path wraps with the
 * text around it.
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
  const { fileManager } = useHubFileActions();
  const [failed, setFailed] = useState<string | null>(null);
  const show = () => {
    setFailed(null);
    revealPath(path).catch((e: unknown) => setFailed(e instanceof Error ? e.message : String(e)));
  };
  return (
    <>
      <DropdownMenu onOpenChange={(open) => open && setFailed(null)}>
        <DropdownMenuTrigger
          nativeButton={false}
          render={<span />}
          aria-label={path}
          className="cursor-pointer rounded-sm underline decoration-accent/50 decoration-dotted decoration-[1.5px] underline-offset-[3px] hover:decoration-solid focus-visible:outline-2 focus-visible:outline-accent/40 data-[popup-open]:decoration-solid"
        >
          {code ? <code>{children}</code> : children}
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-64">
          <div className="break-all px-2 pt-1 pb-1.5 font-mono text-micro text-faint">{path}</div>
          <DropdownMenuItem onClick={show}>
            <FolderOpen className="size-3.5" /> Show in {fileManager}
          </DropdownMenuItem>
          <DropdownMenuItem onClick={() => void copyText(path)}>
            <Copy className="size-3.5" /> Copy path
          </DropdownMenuItem>
        </DropdownMenuContent>
      </DropdownMenu>
      {failed && (
        <span role="status" className="ml-1 text-micro text-red">
          {failed}
        </span>
      )}
    </>
  );
}
