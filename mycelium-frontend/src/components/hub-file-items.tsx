// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { FolderOpen, FileCode2 } from "lucide-react";
import { ContextMenuItem } from "@/components/ui/context-menu";
import { Tooltip } from "@/components/ui/tooltip";
import { copyText } from "@/lib/clipboard";
import { hubFilePath, revealHubFile, useHubFileActions, type HubFile } from "@/lib/hub-files";

/** What an action said, for a menu that shows a short notice after it. */
export type HubFileNotice = (text: string, failed: boolean) => void;

function failure(e: unknown, fallback: string): string {
  return e instanceof Error && e.message ? e.message : fallback;
}

/**
 * Copy path and Show in Finder (Explorer, the file manager) for a file the
 * hub keeps, as two items in a right-click menu. Both are disabled, saying why
 * on hover, when the hub's files aren't on this computer or the page isn't in
 * the desktop app.
 */
export function HubFileItems({ file, onNotice }: { file: HubFile; onNotice?: HubFileNotice }) {
  const { fileManager, unavailable } = useHubFileActions();
  const items = [
    {
      label: "Copy path",
      icon: FileCode2,
      run: () =>
        hubFilePath(file)
          .then((path) => copyText(path))
          .then(
            () => onNotice?.("Path copied", false),
            (e: unknown) => onNotice?.(failure(e, "Couldn't copy the path."), true),
          ),
    },
    {
      label: `Show in ${fileManager}`,
      icon: FolderOpen,
      run: () => revealHubFile(file).catch((e: unknown) => onNotice?.(failure(e, `Couldn't show it in ${fileManager}.`), true)),
    },
  ];
  return (
    <>
      {items.map((item) =>
        unavailable ? (
          // A disabled item takes no pointer, so the tooltip sits on a wrapper.
          <Tooltip key={item.label} content={unavailable} side="right">
            <span className="block">
              <ContextMenuItem icon={item.icon} disabled>
                {item.label}
              </ContextMenuItem>
            </span>
          </Tooltip>
        ) : (
          <ContextMenuItem key={item.label} icon={item.icon} onClick={() => void item.run()}>
            {item.label}
          </ContextMenuItem>
        ),
      )}
    </>
  );
}
