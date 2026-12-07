// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { FolderOpen, FileCode2 } from "lucide-react";
import { ContextMenuItem } from "@/components/ui/context-menu";
import { copyText } from "@/lib/clipboard";
import { hubFilePath, revealHubFile, useHubFileActions, type HubFile } from "@/lib/hub-files";

/** What an action said, for a menu that shows a short notice after it. */
export type HubFileNotice = (text: string, failed: boolean) => void;

function failure(e: unknown, fallback: string): string {
  return e instanceof Error && e.message ? e.message : fallback;
}

/**
 * Copies the path of a file the hub keeps: "Path", under a menu's Copy as.
 * Disabled, saying why on hover, when the hub's files aren't on this computer
 * or the page isn't in the desktop app.
 */
export function CopyPathItem({ file, onNotice }: { file: HubFile; onNotice?: HubFileNotice }) {
  const { ready, unavailable } = useHubFileActions();
  const copy = () =>
    hubFilePath(file)
      .then((path) => copyText(path))
      .then(
        () => onNotice?.("Path copied", false),
        (e: unknown) => onNotice?.(failure(e, "Couldn't copy the path."), true),
      );
  return (
    <ContextMenuItem icon={FileCode2} disabled={!ready} hint={unavailable} onClick={() => void copy()}>
      Path
    </ContextMenuItem>
  );
}

/** Show in Finder (Explorer, the file manager) for a file the hub keeps, disabled the same way. */
export function ShowInFileManagerItem({ file, onNotice }: { file: HubFile; onNotice?: HubFileNotice }) {
  const { fileManager, ready, unavailable } = useHubFileActions();
  const reveal = () =>
    revealHubFile(file).catch((e: unknown) => onNotice?.(failure(e, `Couldn't show it in ${fileManager}.`), true));
  return (
    <ContextMenuItem icon={FolderOpen} disabled={!ready} hint={unavailable} onClick={() => void reveal()}>
      Show in {fileManager}
    </ContextMenuItem>
  );
}
