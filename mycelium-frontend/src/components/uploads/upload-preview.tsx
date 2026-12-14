// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import dynamic from "next/dynamic";
import { createElement, useEffect, useMemo, useRef, useState, type Ref } from "react";
import useSWR from "swr";
import {
  Box,
  ChevronLeft,
  ChevronRight,
  Download,
  File,
  FileArchive,
  FileAudio,
  FileImage,
  FileText,
  FileVideo,
  Loader2,
  type LucideIcon,
  type LucideProps,
} from "lucide-react";
import { MarkdownContent } from "@/components/markdown-content";
import { Dialog, DialogContent, DialogDescription, DialogTitle } from "@/components/ui/dialog";
import { Button, buttonVariants } from "@/components/ui/button";
import { CodeBlock } from "@/components/ui/code-block";
import { IconButton } from "@/components/ui/icon-button";
import { ZoomableImage, type ZoomKeys } from "@/components/uploads/zoomable-image";
import { ModelPreview } from "@/components/uploads/model-preview";
import { modelViewFor } from "@/lib/model-file";
import { CopyNotice, FileMenu, useFileCopy } from "@/components/uploads/image-menu";
import { Ago } from "@/lib/relative-time";
import { fetchUploadText, type Upload, type UploadKind } from "@/lib/api";
import { downloadUrl, formatBytes, kindLabel, mediaUrl, parseDelimited, textViewFor } from "@/lib/uploads";
import { cn } from "@/lib/utils";

const PdfPreview = dynamic(() => import("@/components/uploads/pdf-preview").then((m) => m.PdfPreview), {
  ssr: false,
  loading: () => <Loading what="the PDF" />,
});

const KIND_ICON: Record<UploadKind, LucideIcon> = {
  image: FileImage,
  pdf: FileText,
  text: FileText,
  audio: FileAudio,
  video: FileVideo,
  archive: FileArchive,
  document: FileText,
  model: Box,
};

/** The icon for a file of `kind`; a plain file for a kind this app doesn't know. */
export function kindIcon(kind: string): LucideIcon {
  return KIND_ICON[kind as UploadKind] ?? File;
}

/** {@link kindIcon}, drawn. */
export function KindIcon({ kind, ...props }: { kind: string } & LucideProps) {
  return createElement(kindIcon(kind), props);
}

/** The kinds drawn in the preview window; any other is offered as a download. */
const PREVIEWED = new Set(["image", "pdf", "text", "audio", "video", "model"]);

/** Why a model isn't drawn, with the way to open it anyway. */
function ModelUnavailable({ reason }: { reason: string }) {
  return (
    <p className="py-8 text-center text-ui text-muted-foreground">
      {reason} Download the file to open it.
    </p>
  );
}

/** Text past this is cut in the preview; the download has all of it. */
const TEXT_PREVIEW_CHARS = 200_000;

function Loading({ what }: { what: string }) {
  return (
    <div className="flex items-center gap-2 py-10 text-label text-muted-foreground">
      <Loader2 className="size-4 animate-spin" /> Loading {what}…
    </div>
  );
}

function TextPreview({ upload, onOpenMemory }: { upload: Upload; onOpenMemory?: (key: string) => void }) {
  const { data, error } = useSWR(["upload-text", upload.url, upload.sha256], () => fetchUploadText(upload));
  const view = textViewFor(upload.filename);
  const text = data && data.length > TEXT_PREVIEW_CHARS ? data.slice(0, TEXT_PREVIEW_CHARS) : data;
  const rows = useMemo(
    () => (text && view === "table" ? parseDelimited(text, upload.filename.toLowerCase().endsWith(".tsv") ? "\t" : ",") : []),
    [text, view, upload.filename],
  );

  if (error) return <p className="py-6 text-label text-muted-foreground">Couldn&apos;t load this file.</p>;
  if (text === undefined) return <Loading what="the file" />;
  const cut = data !== undefined && data.length > TEXT_PREVIEW_CHARS && (
    <p className="mt-2 text-micro text-faint">This preview is cut short. Download the file for all of it.</p>
  );

  if (view === "markdown") {
    return (
      <>
        <MarkdownContent className="contrast text-body leading-relaxed" onLinkClick={onOpenMemory}>
          {text}
        </MarkdownContent>
        {cut}
      </>
    );
  }
  if (view === "table" && rows.length) {
    const [head, ...body] = rows;
    return (
      <>
        <div className="overflow-auto rounded-lg border border-border">
          <table className="w-full border-collapse text-micro">
            <thead className="sticky top-0 bg-surface">
              <tr>
                {head.map((cell, i) => (
                  <th key={i} className="border-b border-border px-2 py-1 text-left font-medium text-text">
                    {cell}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {body.map((row, r) => (
                <tr key={r} className="odd:bg-hairline/40">
                  {row.map((cell, c) => (
                    <td key={c} className="px-2 py-1 align-top font-mono text-text">
                      {cell}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        {(rows.length >= 500 || cut) && (
          <p className="mt-2 text-micro text-faint">Showing the first {rows.length} rows. Download the file for all of it.</p>
        )}
      </>
    );
  }
  return (
    <>
      <CodeBlock
        text={text}
        className="overflow-y-auto rounded-lg border border-border bg-surface p-3 font-mono text-micro leading-relaxed text-text"
      />
      {cut}
    </>
  );
}

/** The file itself, drawn the way its kind is read: an image, a PDF's pages,
 *  text (rendered Markdown, a table, or source), or a player. */
export function UploadPreview({
  upload,
  onOpenMemory,
  className,
  zoom,
}: {
  upload: Upload;
  onOpenMemory?: (key: string) => void;
  className?: string;
  /** Let an image be zoomed and panned, taking the window's keys through this. */
  zoom?: Ref<ZoomKeys>;
}) {
  return (
    <div className={className}>
      {upload.kind === "image" &&
        (zoom ? (
          <ZoomableImage ref={zoom} src={mediaUrl(upload.url)} alt={upload.filename} />
        ) : (
          // eslint-disable-next-line @next/next/no-img-element -- the hub's bytes, not a static asset
          <img
            src={mediaUrl(upload.url)}
            alt={upload.filename}
            className="mx-auto block max-h-[70vh] max-w-full rounded-md object-contain"
          />
        ))}
      {upload.kind === "pdf" && <PdfPreview url={mediaUrl(upload.url)} />}
      {upload.kind === "text" && <TextPreview upload={upload} onOpenMemory={onOpenMemory} />}
      {upload.kind === "audio" && <audio controls preload="metadata" src={mediaUrl(upload.url)} className="w-full" />}
      {upload.kind === "video" && (
        <video controls preload="metadata" src={mediaUrl(upload.url)} className="mx-auto block max-h-[70vh] max-w-full rounded-md" />
      )}
      {upload.kind === "model" &&
        (modelViewFor(upload.filename) === "viewer" ? (
          <ModelPreview
            upload={upload}
            className="h-full min-h-[50vh]"
            fallback={(reason) => <ModelUnavailable reason={reason} />}
          />
        ) : (
          <ModelUnavailable reason="The app can't show this kind of 3D model." />
        ))}
      {!PREVIEWED.has(upload.kind) && (
        <p className="py-8 text-center text-ui text-muted-foreground">No preview. Download the file to open it.</p>
      )}
    </div>
  );
}

/** What it is, who added it and when, on one line. */
export function UploadFacts({ upload, className }: { upload: Upload; className?: string }) {
  return (
    <span className={cn("tabular text-micro text-muted-foreground", className)}>
      {kindLabel(upload.kind)} · {formatBytes(upload.size)} · {upload.created_by} · <Ago at={upload.created_at} />
    </span>
  );
}

export function DownloadButton({ upload, size = "sm" }: { upload: Upload; size?: "sm" | "xs" }) {
  return (
    <a href={downloadUrl(upload)} download={upload.filename} className={buttonVariants({ variant: "outline", size })}>
      <Download className="size-3.5" /> Download
    </a>
  );
}

/** The one `step` away from `current` in `set`, wrapping at the ends; `null`
 *  when there is nowhere to go (no set, a set of one, or `current` not in it). */
export function stepThrough(set: Upload[], current: Upload | null, step: 1 | -1): Upload | null {
  if (!current || set.length < 2) return null;
  const at = set.findIndex((u) => u.key === current.key);
  if (at < 0) return null;
  return set[(at + step + set.length) % set.length];
}

/** The set as a strip of small previews under the file: images as thumbnails,
 *  anything else as its kind's icon. The one shown is lit and kept in view;
 *  clicking another shows it. */
function Filmstrip({ set, current, onShow }: { set: Upload[]; current: Upload; onShow: (upload: Upload) => void }) {
  const activeRef = useRef<HTMLButtonElement>(null);
  useEffect(() => {
    activeRef.current?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [current.key]);

  return (
    <div className="flex min-w-0 gap-1.5 overflow-x-auto px-1 py-1">
      {set.map((u) => {
        const active = u.key === current.key;
        const Icon = kindIcon(u.kind);
        return (
          <button
            key={u.key}
            ref={active ? activeRef : undefined}
            type="button"
            onClick={() => onShow(u)}
            aria-label={`Show ${u.filename}`}
            aria-current={active || undefined}
            title={u.filename}
            className={cn(
              "flex size-12 flex-shrink-0 items-center justify-center overflow-hidden rounded-md border bg-surface transition",
              active
                ? "border-accent ring-1 ring-accent"
                : "border-border opacity-60 hover:opacity-100 focus-visible:opacity-100",
            )}
          >
            {u.kind === "image" ? (
              // eslint-disable-next-line @next/next/no-img-element -- the hub's bytes, not a static asset
              <img src={mediaUrl(u.url)} alt="" loading="lazy" className="size-full object-cover" />
            ) : (
              <Icon className="size-5 text-muted-foreground" />
            )}
          </button>
        );
      })}
    </div>
  );
}

/** The preview window: the file at a readable size, with its download. Given
 *  the `set` it was opened from (a message's attachments), it steps through
 *  them with its arrows or ← and →, wrapping at the ends, and shows the whole
 *  set as a strip along the bottom. An image can be zoomed and panned; while
 *  it's zoomed the arrow keys pan it instead, and each file opens at fit. */
export function UploadPreviewDialog({
  upload,
  onClose,
  onOpenMemory,
  set = [],
  onShow,
}: {
  upload: Upload | null;
  onClose: () => void;
  onOpenMemory?: (key: string) => void;
  /** The files it was opened among, in order. */
  set?: Upload[];
  /** Show another file of `set`; without it the window can't step. */
  onShow?: (upload: Upload) => void;
}) {
  // Keep the last file drawn while the window animates closed.
  const [shown, setShown] = useState(upload);
  if (upload && upload !== shown) setShown(upload);

  const zoom = useRef<ZoomKeys>(null);
  const copy = useFileCopy();
  const stepping = Boolean(onShow) && set.length > 1;
  const image = shown?.kind === "image";
  // Stepping through a set with an image in it keeps the window one size, so
  // the arrows don't make it jump between a PDF's size and an image's.
  // A model gets the room to turn it in, as an image does.
  const model = shown?.kind === "model";
  const large = image || model || (stepping && set.some((u) => u.kind === "image"));
  const at = shown ? set.findIndex((u) => u.key === shown.key) : -1;
  const go = (step: 1 | -1) => {
    const next = stepThrough(set, shown, step);
    if (next && onShow) onShow(next);
  };

  return (
    <Dialog open={upload !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent
        className={cn(
          "flex flex-col gap-0 p-0",
          // An image gets nearly the whole window, whatever its shape: the
          // frame is the viewport, so zooming in has room on both axes.
          large
            ? "h-[calc(100dvh-2rem)] max-w-[calc(100vw-2rem)] sm:max-w-[calc(100vw-4rem)] sm:h-[calc(100dvh-4rem)]"
            : "max-h-[90vh] sm:max-w-4xl",
        )}
        onKeyDown={(e) => {
          // Not while typing, or while a player has focus and wants its own keys.
          const tag = (e.target as HTMLElement).tagName;
          if (tag === "INPUT" || tag === "TEXTAREA" || tag === "AUDIO" || tag === "VIDEO") return;
          // ⌘C (Ctrl+C) copies the image, unless some text is selected to copy instead.
          const selected = window.getSelection()?.toString().trim();
          if (image && shown && (e.metaKey || e.ctrlKey) && !e.altKey && e.key.toLowerCase() === "c" && !selected) {
            e.preventDefault();
            copy.image(shown);
            return;
          }
          if (e.metaKey || e.ctrlKey || e.altKey) return;
          // A zoomed image takes + − 0 and the arrows first.
          if (zoom.current?.key(e.key)) {
            e.preventDefault();
            return;
          }
          if (!stepping) return;
          if (e.key === "ArrowRight") {
            e.preventDefault();
            go(1);
          } else if (e.key === "ArrowLeft") {
            e.preventDefault();
            go(-1);
          }
        }}
      >
        {shown && (
          <>
            <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-border py-2.5 pr-12 pl-4">
              <div className="min-w-0 flex-1">
                <DialogTitle className="truncate text-label text-text">{shown.filename}</DialogTitle>
                <DialogDescription>
                  <UploadFacts upload={shown} />
                </DialogDescription>
              </div>
              {onOpenMemory && (
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => {
                    onClose();
                    onOpenMemory(shown.key);
                  }}
                >
                  Open in memory
                </Button>
              )}
              <DownloadButton upload={shown} />
            </div>
            <div className={cn("relative min-h-0", image ? "flex-1 p-2" : cn("overflow-auto p-4", large && "flex-1"))}>
              {/* Keyed by file, so each one opens at fit. */}
              {image ? (
                <FileMenu upload={shown} copy={copy}>
                  <div className="h-full">
                    <UploadPreview key={shown.key} upload={shown} onOpenMemory={onOpenMemory} zoom={zoom} className="h-full" />
                  </div>
                </FileMenu>
              ) : (
                <UploadPreview
                  key={shown.key}
                  upload={shown}
                  onOpenMemory={onOpenMemory}
                  zoom={zoom}
                  className={model ? "h-full" : undefined}
                />
              )}
              <CopyNotice notice={copy.notice} className="absolute inset-x-0 bottom-12 flex justify-center" />
            </div>
            {stepping && onShow && (
              <div className="flex items-center gap-2 border-t border-border px-3 py-1.5">
                {/* Balances the count, so the strip sits in the middle. */}
                <span aria-hidden className="w-12 flex-shrink-0" />
                <div className="flex min-w-0 flex-1 items-center justify-center gap-1">
                  <IconButton label="Previous file" side="top" onClick={() => go(-1)}>
                    <ChevronLeft />
                  </IconButton>
                  <Filmstrip set={set} current={shown} onShow={onShow} />
                  <IconButton label="Next file" side="top" onClick={() => go(1)}>
                    <ChevronRight />
                  </IconButton>
                </div>
                <span className="w-12 flex-shrink-0 text-right tabular text-micro text-muted-foreground">
                  {at + 1} of {set.length}
                </span>
              </div>
            )}
          </>
        )}
      </DialogContent>
    </Dialog>
  );
}
