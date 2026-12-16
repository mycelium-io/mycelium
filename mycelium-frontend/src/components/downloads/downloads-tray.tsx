// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useState } from "react";
import { ArrowDownToLine, FileText, FolderOpen, Image as ImageIcon, RotateCw, Sparkles, X } from "lucide-react";
import { Button } from "@/components/ui/button";
import { IconButton } from "@/components/ui/icon-button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { downloadActions, useDownloads, type DownloadItem } from "@/lib/downloads";
import { useHubFileActions } from "@/lib/hub-files";
import { formatBytes } from "@/lib/uploads";
import { cn } from "@/lib/utils";

/** What the rows do; the app's own commands, swapped out in tests. */
export type DownloadActions = typeof downloadActions;

/** How far along everything still downloading is, 0 to 1; null when nothing is. */
export function overallProgress(items: readonly DownloadItem[]): number | null {
  const active = items.filter((i) => i.state === "active");
  if (!active.length) return null;
  const known = active.filter((i) => i.total);
  if (!known.length) return 0;
  const total = known.reduce((s, i) => s + (i.total ?? 0), 0);
  return known.reduce((s, i) => s + i.received, 0) / total;
}

/** A ring that fills as `progress` goes from 0 to 1. */
function ProgressRing({ progress }: { progress: number }) {
  const r = 6.5;
  const c = 2 * Math.PI * r;
  return (
    <svg viewBox="0 0 16 16" className="size-4 -rotate-90" aria-hidden>
      <circle cx="8" cy="8" r={r} fill="none" stroke="currentColor" strokeOpacity={0.2} strokeWidth={2} />
      <circle
        cx="8"
        cy="8"
        r={r}
        fill="none"
        stroke="var(--accent)"
        strokeWidth={2}
        strokeLinecap="round"
        strokeDasharray={c}
        strokeDashoffset={c * (1 - Math.min(1, Math.max(0, progress)))}
      />
    </svg>
  );
}

/** The line under a row's name: how far along, done, or why it failed. */
export function rowDetail(item: DownloadItem): string {
  if (item.state === "failed") return item.error ? `Failed: ${item.error}` : "Failed";
  if (item.state === "ready") return "Ready to install";
  if (item.state === "done") return formatBytes(item.total ?? item.received);
  const sofar = item.received ? formatBytes(item.received) : "Starting";
  const of = item.total ? ` of ${formatBytes(item.total)}` : "";
  return `${item.kind === "update" ? "Update · " : ""}${sofar}${of}`;
}

function RowIcon({ item }: { item: DownloadItem }) {
  const Icon = item.kind === "update" ? Sparkles : item.kind === "image" ? ImageIcon : FileText;
  return (
    <Icon aria-hidden className={cn("size-4 shrink-0", item.kind === "update" ? "text-accent" : "text-muted-foreground")} />
  );
}

/** One row: what it is, how far along, and what can be done with it. */
function DownloadRow({
  item,
  fileManager,
  actions,
  act,
}: {
  item: DownloadItem;
  fileManager: string;
  actions: DownloadActions;
  act: (run: () => Promise<unknown>) => void;
}) {
  const fraction = item.total ? item.received / item.total : null;
  return (
    <li className="flex items-center gap-2.5 px-3 py-1.5">
      <RowIcon item={item} />
      <div className="min-w-0 flex-1">
        <div className="truncate text-label text-text">{item.name}</div>
        <div className={cn("truncate text-micro", item.state === "failed" ? "text-red" : "text-faint")}>
          {rowDetail(item)}
        </div>
        {item.state === "active" && (
          <div className="mt-1 h-0.5 overflow-hidden rounded-full bg-hairline">
            {/* No size given: a short still bar, not a moving one. */}
            <div
              className="h-full rounded-full bg-accent"
              style={{ width: fraction === null ? "30%" : `${Math.round(fraction * 100)}%` }}
            />
          </div>
        )}
      </div>
      {item.state === "active" && item.canCancel && (
        <IconButton label="Cancel" size="xs" onClick={() => act(() => actions.cancel(item.id))}>
          <X />
        </IconButton>
      )}
      {item.state === "failed" && item.canRetry && (
        <IconButton label="Retry" size="xs" onClick={() => act(() => actions.retry(item.id))}>
          <RotateCw />
        </IconButton>
      )}
      {item.state === "done" && (
        <IconButton label={`Show in ${fileManager}`} size="xs" onClick={() => act(() => actions.reveal(item.id))}>
          <FolderOpen />
        </IconButton>
      )}
      {item.state === "ready" && (
        <Button size="xs" variant="default" onClick={() => act(() => actions.restart())}>
          Restart to update
        </Button>
      )}
    </li>
  );
}

/** The list the title bar's downloads button opens. */
export function DownloadsList({
  items,
  fileManager = "Finder",
  actions = downloadActions,
}: {
  items: readonly DownloadItem[];
  fileManager?: string;
  actions?: DownloadActions;
}) {
  const [error, setError] = useState<string | null>(null);
  const act = (run: () => Promise<unknown>) => {
    setError(null);
    run().catch((e: unknown) => setError(e instanceof Error && e.message ? e.message : "That didn't work."));
  };
  const finished = items.some((i) => i.state === "done" || (i.state === "failed" && i.kind !== "update"));
  return (
    <div>
      <div className="flex h-8 items-center justify-between border-b border-border px-3">
        <span className="text-label font-medium text-text">Downloads</span>
        {finished && (
          <button
            type="button"
            className="text-micro text-muted-foreground hover:text-text"
            onClick={() => act(() => actions.clear())}
          >
            Clear
          </button>
        )}
      </div>
      {error && (
        <p role="alert" className="border-b border-border px-3 py-1.5 text-micro text-red">
          {error}
        </p>
      )}
      <ul className="max-h-80 overflow-y-auto py-1">
        {items.map((item) => (
          <DownloadRow key={item.id} item={item} fileManager={fileManager} actions={actions} act={act} />
        ))}
      </ul>
    </div>
  );
}

/**
 * The title bar's downloads button, in the desktop app: there while anything
 * is in the list. A ring fills while anything downloads; a dot says an update
 * is ready to install. Opens the list.
 */
export function DownloadsTray({ items: given, actions }: { items?: readonly DownloadItem[]; actions?: DownloadActions }) {
  const live = useDownloads();
  const items = given ?? live;
  const { fileManager } = useHubFileActions();
  if (!items.length) return null;
  const progress = overallProgress(items);
  const ready = items.some((i) => i.state === "ready");
  const label = ready ? "Downloads: an update is ready to install" : "Downloads";
  return (
    <Popover>
      <PopoverTrigger
        render={
          <IconButton label={label} size="sm" side="bottom">
            <span className="relative grid place-items-center">
              {progress === null ? <ArrowDownToLine /> : <ProgressRing progress={progress} />}
              {ready && <span aria-hidden className="absolute -right-0.5 -top-0.5 size-1.5 rounded-full bg-accent" />}
            </span>
          </IconButton>
        }
      />
      <PopoverContent className="w-80 overflow-hidden">
        <DownloadsList items={items} fileManager={fileManager} actions={actions} />
      </PopoverContent>
    </Popover>
  );
}
