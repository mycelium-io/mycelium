// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useEffect, useState } from "react";
import { FileX, ImageOff, Maximize2 } from "lucide-react";
import { IconButton } from "@/components/ui/icon-button";
import { Skeleton } from "@/components/ui/skeleton";
import type { Upload } from "@/lib/api";
import { modelViewFor } from "@/lib/model-file";
import { useRoomUploads } from "@/lib/room-data";
import { formatBytes, kindLabel, mediaUrl } from "@/lib/uploads";
import { ModelPreview } from "@/components/uploads/model-preview";
import { KindIcon } from "@/components/uploads/upload-preview";
import { CopyNotice, FileMenu, useFileCopy } from "@/components/uploads/image-menu";

/**
 * The files a message links, drawn under it: images as thumbnails, everything
 * else as a card with its name and size. Clicking one opens the preview.
 *
 * The message's own `[[uploads/…]]` chips stay in its prose; this is the same
 * files at a size that shows what they are. A link to an upload that has since
 * been removed reads as removed rather than vanishing.
 */
export function AttachmentStrip({
  roomName,
  keys,
  onOpen,
}: {
  roomName: string;
  keys: string[];
  onOpen: (upload: Upload) => void;
}) {
  const { uploads, loading, recheck } = useRoomUploads(roomName);
  const byKey = new Map(uploads.map((u) => [u.key, u]));
  const gone = useConfirmedGone(keys, byKey, loading, recheck);
  const copy = useFileCopy();
  if (!keys.length) return null;

  return (
    <div className="mt-1.5 flex flex-wrap gap-2">
      {keys.map((key) => {
        const upload = byKey.get(key);
        if (!upload) {
          // The room's file list hasn't arrived yet, or was read before this
          // file was added: hold the space the file will take, guessed from
          // its name, so the message doesn't jump.
          if (!gone.has(key)) {
            return LIKELY_IMAGE.test(key) ? (
              <Skeleton key={key} className="h-32 w-48 rounded-lg" />
            ) : LIKELY_MODEL.test(key) ? (
              <Skeleton key={key} className="h-48 w-64 rounded-lg" />
            ) : (
              <Skeleton key={key} className="h-12 w-56 rounded-lg" />
            );
          }
          return (
            <span
              key={key}
              className="inline-flex h-12 items-center gap-2 rounded-lg border border-dashed border-border px-3 text-micro text-faint"
            >
              <FileX className="size-4" /> {key.slice("uploads/".length)} was removed
            </span>
          );
        }
        const tile =
          upload.kind === "image" ? (
            <ImageThumb upload={upload} onOpen={onOpen} />
          ) : upload.kind === "model" && modelViewFor(upload.filename) === "viewer" ? (
            <ModelThumb upload={upload} onOpen={onOpen} />
          ) : (
            <FileCard upload={upload} onOpen={onOpen} />
          );
        // The same right-click menu as the file has in the Files pane.
        return (
          <FileMenu key={key} upload={upload} copy={copy} onOpen={onOpen}>
            <div className="flex">{tile}</div>
          </FileMenu>
        );
      })}
      <CopyNotice notice={copy.notice} className="self-center" />
    </div>
  );
}

/** A file shown by its kind's icon, name and size. */
function FileCard({ upload, onOpen }: { upload: Upload; onOpen: (upload: Upload) => void }) {
  return (
    <button
      type="button"
      onClick={() => onOpen(upload)}
      aria-label={`Preview ${upload.filename}`}
      className="inline-flex h-12 max-w-72 items-center gap-2.5 rounded-lg border border-border bg-surface px-3 text-left transition-colors hover:border-border2 hover:bg-elevated focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
    >
      <KindIcon kind={upload.kind} className="size-5 shrink-0 text-muted-foreground" />
      <span className="min-w-0">
        <span className="block truncate text-label text-text">{upload.filename}</span>
        <span className="block text-micro text-faint">
          {kindLabel(upload.kind)} · {formatBytes(upload.size)}
        </span>
      </span>
    </button>
  );
}

/**
 * A 3D model, drawn in the message to turn with the pointer. Dragging turns
 * it, so opening the larger view is its own button. One the viewer can't
 * draw is a file card instead.
 */
function ModelThumb({ upload, onOpen }: { upload: Upload; onOpen: (upload: Upload) => void }) {
  return (
    <ModelPreview
      upload={upload}
      inline
      className="h-48 w-64 overflow-hidden rounded-lg border border-border bg-surface"
      fallback={() => <FileCard upload={upload} onOpen={onOpen} />}
      overlay={
        <>
          <span className="pointer-events-none absolute bottom-1.5 left-2 max-w-[75%] truncate text-micro text-faint">
            {upload.filename}
          </span>
          <IconButton
            label={`Open ${upload.filename}`}
            side="top"
            onClick={() => onOpen(upload)}
            className="absolute top-1 right-1"
          >
            <Maximize2 />
          </IconButton>
        </>
      }
    />
  );
}

/**
 * The linked files a fresh read of the room's file list still doesn't have.
 * The list is cached and polled, so a message linking a file added a moment
 * ago usually arrives before the list knows of it; a missing file reads as
 * removed only once the list has been fetched again after it was missed.
 * A read that fails proves nothing, so it's tried again a little later.
 */
function useConfirmedGone(
  keys: string[],
  byKey: Map<string, Upload>,
  loading: boolean,
  recheck: () => Promise<boolean>,
): Set<string> {
  const [checked, setChecked] = useState<ReadonlySet<string>>(() => new Set());
  const [attempt, setAttempt] = useState(0);
  const unchecked = loading ? [] : keys.filter((k) => !byKey.has(k) && !checked.has(k));
  const asking = unchecked.join("\n");
  useEffect(() => {
    if (!asking) return;
    let live = true;
    let retry: ReturnType<typeof setTimeout> | undefined;
    void recheck().then((read) => {
      if (!live) return;
      if (read) setChecked((prev) => new Set([...prev, ...asking.split("\n")]));
      else retry = setTimeout(() => setAttempt((n) => n + 1), RECHECK_AFTER_MS);
    });
    return () => {
      live = false;
      clearTimeout(retry);
    };
  }, [asking, recheck, attempt]);
  return new Set(keys.filter((k) => !byKey.has(k) && checked.has(k)));
}

/** How long after a failed read of the room's files it's read again. */
const RECHECK_AFTER_MS = 5_000;

/** An upload key that names an image, for sizing its placeholder before the
 *  room's file list says what kind it is. */
const LIKELY_IMAGE = /\.(png|jpe?g|gif|webp|avif)$/i;
/** The same for a model drawn in the message. */
const LIKELY_MODEL = /\.(glb|gltf)$/i;

/** A thumbnail's height is fixed; its width starts at a placeholder and
 *  settles to the image's own shape once it loads, never past this. */
const THUMB_HEIGHT = 128;
const THUMB_MAX_WIDTH = 256;

/**
 * One image attachment. The hub doesn't record an image's size, so the frame
 * holds a fixed height from the start, with a skeleton in it while the image
 * loads; only the width changes when it arrives, so the message never jumps
 * vertically. An image that fails to load shows its name instead of an empty
 * frame, and still opens the preview.
 */
function ImageThumb({ upload, onOpen }: { upload: Upload; onOpen: (upload: Upload) => void }) {
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const [width, setWidth] = useState<number | null>(null);

  if (state === "failed") {
    return (
      <button
        type="button"
        onClick={() => onOpen(upload)}
        aria-label={`Preview ${upload.filename}`}
        className="inline-flex h-32 w-48 flex-col items-center justify-center gap-2 rounded-lg border border-border bg-surface px-3 text-center transition-colors hover:border-border2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
      >
        <ImageOff className="size-5 text-muted-foreground" />
        <span className="w-full truncate text-label text-text">{upload.filename}</span>
        <span className="text-micro text-faint">Couldn&apos;t load the image</span>
      </button>
    );
  }

  return (
    <button
      type="button"
      onClick={() => onOpen(upload)}
      aria-label={`Preview ${upload.filename}`}
      style={{ height: THUMB_HEIGHT, width: width ?? 192 }}
      className="relative overflow-hidden rounded-lg border border-border bg-surface transition-[border-color,width] duration-200 hover:border-border2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 motion-reduce:transition-none"
    >
      {state === "loading" && <Skeleton className="absolute inset-0 rounded-none" />}
      {/* eslint-disable-next-line @next/next/no-img-element -- the hub's bytes, not a static asset */}
      <img
        src={mediaUrl(upload.url)}
        alt={upload.filename}
        loading="lazy"
        onLoad={(e) => {
          const img = e.currentTarget;
          if (img.naturalHeight > 0) {
            setWidth(Math.min(THUMB_MAX_WIDTH, Math.max(64, Math.round((img.naturalWidth / img.naturalHeight) * THUMB_HEIGHT))));
          }
          setState("ready");
        }}
        onError={() => setState("failed")}
        className={`block h-full w-full object-cover transition-opacity duration-200 motion-reduce:transition-none ${state === "ready" ? "opacity-100" : "opacity-0"}`}
      />
    </button>
  );
}
