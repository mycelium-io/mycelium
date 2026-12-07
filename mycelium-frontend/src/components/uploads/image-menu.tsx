// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useCallback, useEffect, useState, type ReactElement } from "react";
import { Copy, Download, Eye, Image as ImageIcon, Link2 } from "lucide-react";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuGroups,
  ContextMenuItem,
  ContextMenuSub,
  ContextMenuTrigger,
} from "@/components/ui/context-menu";
import { CopyPathItem, ShowInFileManagerItem } from "@/components/hub-file-items";
import type { Upload } from "@/lib/api";
import { uploadFile } from "@/lib/hub-files";
import { absoluteUrl, copyImage, copyText } from "@/lib/clipboard";
import { isMacPlatform } from "@/lib/keymap";
import { downloadUrl } from "@/lib/uploads";
import { cn } from "@/lib/utils";

/** How long "Copied" stays up. */
const NOTICE_MS = 1800;

export interface CopyNoticeState {
  text: string;
  failed: boolean;
}

/**
 * Copying a file's image or link, and what to say about it afterwards: a short
 * "Copied", or plainly why it didn't.
 */
export function useFileCopy() {
  const [notice, setNotice] = useState<CopyNoticeState | null>(null);
  useEffect(() => {
    if (!notice) return;
    const t = setTimeout(() => setNotice(null), notice.failed ? NOTICE_MS * 2 : NOTICE_MS);
    return () => clearTimeout(t);
  }, [notice]);

  const image = useCallback((upload: Upload) => {
    copyImage(upload.url).then(
      () => setNotice({ text: "Image copied", failed: false }),
      (err: unknown) =>
        setNotice({ text: err instanceof Error && err.message ? err.message : "Couldn't copy the image.", failed: true }),
    );
  }, []);
  const link = useCallback((upload: Upload) => {
    void copyText(absoluteUrl(upload.url)).then(() => setNotice({ text: "Link copied", failed: false }));
  }, []);
  const say = useCallback((text: string, failed: boolean) => setNotice({ text, failed }), []);
  return { notice, image, link, say };
}

/** Save a file the way its Download button does. */
export function downloadFile(upload: Upload): void {
  const a = document.createElement("a");
  a.href = downloadUrl(upload);
  a.download = upload.filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
}

/**
 * A file's right-click menu, the same wherever the file appears: in the Files
 * pane, the preview, and under a message. Open it (where it isn't already
 * open), Copy link, Copy as (the image itself, for an image, and its path),
 * then Show in Finder and Download. It's the app's own menu, so it looks the same
 * everywhere and is there in the desktop app, whose webview has no browser
 * menu of its own. The child is rendered in place.
 */
export function FileMenu({
  upload,
  copy,
  onOpen,
  children,
}: {
  upload: Upload;
  copy: ReturnType<typeof useFileCopy>;
  /** Opens its preview; left out where it's the preview. */
  onOpen?: (upload: Upload) => void;
  children: ReactElement;
}) {
  const file = uploadFile(upload);
  return (
    <ContextMenu>
      <ContextMenuTrigger>{children}</ContextMenuTrigger>
      <ContextMenuContent>
        <ContextMenuGroups
          open={
            onOpen && (
              <ContextMenuItem icon={Eye} onClick={() => onOpen(upload)}>
                Open
              </ContextMenuItem>
            )
          }
          copy={
            <>
              <ContextMenuItem icon={Link2} onClick={() => copy.link(upload)}>
                Copy link
              </ContextMenuItem>
              {(upload.kind === "image" || file) && (
                <ContextMenuSub label="Copy as" icon={Copy}>
                  {upload.kind === "image" && (
                    <ContextMenuItem
                      icon={ImageIcon}
                      keys={isMacPlatform() ? "⌘C" : "Ctrl+C"}
                      onClick={() => copy.image(upload)}
                    >
                      Image
                    </ContextMenuItem>
                  )}
                  {file && <CopyPathItem file={file} onNotice={copy.say} />}
                </ContextMenuSub>
              )}
            </>
          }
          file={
            <>
              {file && <ShowInFileManagerItem file={file} onNotice={copy.say} />}
              <ContextMenuItem icon={Download} onClick={() => downloadFile(upload)}>
                Download
              </ContextMenuItem>
            </>
          }
        />
      </ContextMenuContent>
    </ContextMenu>
  );
}

/** What a copy said, as a small pill; place it where the file is. */
export function CopyNotice({ notice, className }: { notice: CopyNoticeState | null; className?: string }) {
  return (
    <span role="status" aria-live="polite" className={cn("pointer-events-none", className)}>
      {notice && (
        <span
          className={cn(
            "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-micro shadow-md",
            notice.failed ? "border-red/40 bg-popover text-red" : "border-border bg-popover text-text",
          )}
        >
          {!notice.failed && <Copy className="size-3" />}
          {notice.text}
        </span>
      )}
    </span>
  );
}
