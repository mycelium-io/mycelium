// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * The Memory rail's Recent view: the room's memories by when they last
 * changed, grouped as `lib/memory-recent` says. A row is one line at the
 * tree's density: what the memory is called, who changed it last, and when.
 * Its key, which is what `[[` inserts, takes the title's place on hover or
 * focus, so it's always one move away without growing the row. The tooltip
 * has the rest: the folder, who made it and when, and its version.
 */

import { useMemo, useState } from "react";
import { ChevronRight, FileText, Paperclip } from "lucide-react";
import { MemoryMenu } from "@/components/menus/memory-menu";
import { Monogram } from "@/components/ui/monogram";
import type { MemorySummary } from "@/lib/api";
import { groupRecent, stampOf, type Grain } from "@/lib/memory-recent";
import { cn } from "@/lib/utils";

/** Matches the folder tree's rows. */
const ROW_H = 22;

function when(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", year: "numeric", hour: "numeric", minute: "2-digit" });
}

function tooltip(m: MemorySummary): string {
  const at = m.key.lastIndexOf("/");
  const lines = [m.key];
  if (at > 0) lines.push(`In ${m.key.slice(0, at)}`);
  lines.push(`Changed ${when(m.updated_at)} by ${m.updated_by ?? m.created_by}`);
  if (m.created_at && m.created_at !== m.updated_at) lines.push(`Made ${when(m.created_at)} by ${m.created_by}`);
  lines.push(`Version ${m.version}`);
  return lines.join("\n");
}

function Row({
  room,
  memory: m,
  grain,
  onOpen,
  indent = false,
}: {
  room: string;
  memory: MemorySummary;
  grain: Grain;
  onOpen: (key: string) => void;
  indent?: boolean;
}) {
  // A title that's only the file's name says nothing the key doesn't.
  const titled = Boolean(m.title) && m.title !== m.key && m.title !== m.key.split("/").pop();
  return (
    <MemoryMenu room={room} memoryKey={m.key} memory={m} onOpen={onOpen}>
    <button
      type="button"
      title={tooltip(m)}
      onClick={() => onOpen(m.key)}
      className="group flex w-full items-center gap-1.5 rounded pr-2 text-left text-label outline-none transition-colors hover:bg-hairline focus-visible:bg-hairline"
      style={{ height: ROW_H, paddingLeft: indent ? 26 : 8 }}
    >
      <FileText className="size-3.5 shrink-0 text-faint" strokeWidth={1.8} aria-hidden />
      {titled ? (
        <span className="min-w-0 flex-1 truncate">
          <span className="text-text group-hover:hidden group-focus-visible:hidden">{m.title}</span>
          <span className="hidden font-mono text-text group-hover:inline group-focus-visible:inline">{m.key}</span>
        </span>
      ) : (
        <span className="min-w-0 flex-1 truncate font-mono text-text">{m.key}</span>
      )}
      <Monogram handle={m.updated_by ?? m.created_by} className="size-4 shrink-0 text-[8px]" />
      <span className="w-12 shrink-0 text-right text-micro tabular text-faint">{stampOf(m.updated_at, grain)}</span>
    </button>
    </MemoryMenu>
  );
}

/** A group's uploads as one row, opened in place. */
function Files({
  room,
  files,
  grain,
  onOpen,
}: {
  room: string;
  files: MemorySummary[];
  grain: Grain;
  onOpen: (key: string) => void;
}) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-1.5 rounded pr-2 text-left text-label text-muted-foreground outline-none transition-colors hover:bg-hairline focus-visible:bg-hairline"
        style={{ height: ROW_H, paddingLeft: 8 }}
      >
        <Paperclip className="size-3.5 shrink-0 text-faint" strokeWidth={1.8} aria-hidden />
        <span>{files.length === 1 ? "1 file" : `${files.length} files`}</span>
        <ChevronRight className={cn("size-3 text-faint transition-transform", open && "rotate-90")} aria-hidden />
        <span className="ml-auto w-12 text-right text-micro tabular text-faint">{stampOf(files[0].updated_at, grain)}</span>
      </button>
      {open && files.map((f) => <Row key={f.key} room={room} memory={f} grain={grain} onOpen={onOpen} indent />)}
    </>
  );
}

export function MemoryRecent({
  room,
  memories,
  onOpen,
  now,
}: {
  room: string;
  memories: readonly MemorySummary[];
  onOpen: (key: string) => void;
  /** Seen from when; tests pass one. */
  now?: Date;
}) {
  const groups = useMemo(() => groupRecent(memories, now), [memories, now]);
  if (groups.length === 0) return <p className="px-3 py-2 text-micro text-faint">No memories match.</p>;
  return (
    <div className="flex flex-col gap-2 py-1">
      {groups.map((g) => (
        <section key={g.key} aria-label={g.label}>
          <h3 className="m-0 flex items-baseline gap-1.5 px-2 pb-0.5 text-micro font-medium text-muted-foreground">
            {g.label}
            <span className="tabular font-normal text-faint">{g.count}</span>
          </h3>
          {g.entries.map((e) =>
            e.kind === "memory" ? (
              <Row key={e.memory.key} room={room} memory={e.memory} grain={g.grain} onOpen={onOpen} />
            ) : (
              <Files key={`files-${g.key}`} room={room} files={e.files} grain={g.grain} onOpen={onOpen} />
            ),
          )}
        </section>
      ))}
    </div>
  );
}
