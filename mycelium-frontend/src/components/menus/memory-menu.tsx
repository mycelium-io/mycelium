// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useState, type ReactElement, type ReactNode } from "react";
import Link from "next/link";
import { Copy, FileText, Link2, Loader2, Maximize2, Pencil, SquareTerminal, Trash2 } from "lucide-react";
import { HubFileItems } from "@/components/hub-file-items";
import { Button } from "@/components/ui/button";
import { Tooltip } from "@/components/ui/tooltip";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuGroups,
  ContextMenuItem,
  ContextMenuSeparator,
  ContextMenuTrigger,
} from "@/components/ui/context-menu";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { memoryCommand, taskCommand } from "@/lib/agent-command";
import { deleteMemory, type MemorySummary } from "@/lib/api";
import { absoluteUrl, copyText } from "@/lib/clipboard";
import { requestMemoryEdit } from "@/lib/memory-edit-request";
import { kindOf, notEditable } from "@/lib/memory-kinds";
import { memoryHref } from "@/lib/memory-routes";
import { useRoomMemories, useRoomRevalidate } from "@/lib/room-data";

/**
 * A memory's right-click menu, the same wherever the memory appears: in the
 * Memory rail, as a `[[link]]` in a message, and as a tab in the dock.
 *
 * Open it (and Edit it, where it can be edited here), or open its full page.
 * Copy its key, a `[[link]]` to it, a link to its page, or the command an agent
 * runs to read it. Copy path and Show in Finder reach its file. Delete asks
 * first. `before` is what the place adds above, like a tab's Close.
 */
export function MemoryMenu({
  room,
  memoryKey,
  memory,
  onOpen,
  before,
  hint,
  children,
}: {
  room: string;
  memoryKey: string;
  /** Its summary, when the caller has it; otherwise read from the room's list. */
  memory?: MemorySummary | null;
  /** Opens it where the reader is (the rail, a tab). Without it, no Open or Edit. */
  onOpen?: (key: string) => void;
  /** What the place adds first, in its own group. */
  before?: ReactNode;
  /** A tooltip on the thing right-clicked, like a link's "Open work/x". */
  hint?: string;
  children: ReactElement;
}) {
  const [deleting, setDeleting] = useState(false);
  const { memories } = useRoomMemories(memory ? "" : room);
  const summary = memory ?? memories.find((m) => m.key === memoryKey) ?? null;
  const href = memoryHref(room, memoryKey);
  // A memory with a thread is a task: an agent reads its conversation too.
  const command = summary?.episode ? taskCommand(room, memoryKey) : memoryCommand(room, memoryKey);
  const editable = notEditable(kindOf(memoryKey)) === null;
  return (
    <>
      <ContextMenu>
        {/* The tooltip outside the trigger: a trigger draws its child in place. */}
        {hint ? (
          <Tooltip content={hint}>
            <ContextMenuTrigger>{children}</ContextMenuTrigger>
          </Tooltip>
        ) : (
          <ContextMenuTrigger>{children}</ContextMenuTrigger>
        )}
        <ContextMenuContent>
          {before && (
            <>
              {before}
              <ContextMenuSeparator />
            </>
          )}
          <ContextMenuGroups
            open={
              <>
                {onOpen && (
                  <ContextMenuItem icon={FileText} onClick={() => onOpen(memoryKey)}>
                    Open
                  </ContextMenuItem>
                )}
                {/* A kind nobody edits here gets no Edit; its view says why. */}
                {onOpen && editable && (
                  <ContextMenuItem
                    icon={Pencil}
                    onClick={() => {
                      requestMemoryEdit(memoryKey);
                      onOpen(memoryKey);
                    }}
                  >
                    Edit
                  </ContextMenuItem>
                )}
                {/* A link, so it needs no router where the menu is drawn. */}
                <ContextMenuItem icon={Maximize2} render={<Link href={href} />}>
                  Open full page
                </ContextMenuItem>
              </>
            }
            copy={
              <>
                <ContextMenuItem icon={Copy} onClick={() => void copyText(memoryKey)}>
                  Copy key
                </ContextMenuItem>
                <ContextMenuItem icon={Link2} onClick={() => void copyText(`[[${memoryKey}]]`)}>
                  Copy as [[link]]
                </ContextMenuItem>
                <ContextMenuItem icon={Link2} onClick={() => void copyText(absoluteUrl(href))}>
                  Copy link
                </ContextMenuItem>
                <ContextMenuItem icon={SquareTerminal} onClick={() => void copyText(command)}>
                  Copy command for an agent
                </ContextMenuItem>
              </>
            }
            file={<HubFileItems file={{ kind: "memory", room, key: memoryKey }} />}
            remove={
              <ContextMenuItem icon={Trash2} destructive onClick={() => setDeleting(true)}>
                Delete…
              </ContextMenuItem>
            }
          />
        </ContextMenuContent>
      </ContextMenu>
      <DeleteMemoryDialog roomName={room} memoryKey={deleting ? memoryKey : null} onClose={() => setDeleting(false)} />
    </>
  );
}

/** Asks before a memory is deleted, since a delete can't be undone from here. */
export function DeleteMemoryDialog({
  roomName,
  memoryKey,
  onClose,
}: {
  roomName: string;
  memoryKey: string | null;
  onClose: () => void;
}) {
  const revalidate = useRoomRevalidate(roomName);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const remove = async () => {
    if (!memoryKey) return;
    setBusy(true);
    setError(null);
    try {
      await deleteMemory(roomName, memoryKey);
      revalidate();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't delete it");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={memoryKey !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Delete this memory?</DialogTitle>
          <DialogDescription>
            <span className="font-mono text-text">{memoryKey}</span> is removed for everyone in{" "}
            <span className="font-mono">{roomName}</span>. Links to it stop resolving.
          </DialogDescription>
        </DialogHeader>
        {error && <p role="alert" className="text-label text-red">{error}</p>}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button variant="destructive" onClick={() => void remove()} disabled={busy}>
            {busy && <Loader2 className="size-3 animate-spin" />}
            Delete
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
