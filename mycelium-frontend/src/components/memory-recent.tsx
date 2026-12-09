// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * MOCK: the Memory rail's Recent view. The room's memories by when they last
 * changed, newest first, under a heading per day. A row is as dense as a tree
 * row: the memory's title, its folder faint after it, then who changed it and
 * the time. The tooltip has the rest: the full key, when it was made, and
 * its version.
 *
 * Uploads are memories too, and a busy day of screenshots would bury the rest.
 * So each day's uploads fold into one row, "4 files", that opens in place.
 */

import { useMemo, useState } from "react";
import { ChevronRight, FileText, Paperclip } from "lucide-react";
import type { MemorySummary } from "@/lib/api";
import { Monogram } from "@/components/ui/monogram";
import { cn } from "@/lib/utils";

const ROW_H = 22;

function folderOf(key: string): string {
  const at = key.lastIndexOf("/");
  return at > 0 ? key.slice(0, at) : "";
}

/**
 * The groups widen with age, so a quiet room doesn't get a heading per row:
 * Today, Yesterday, This week, Last week, then a month at a time. Each kind
 * of group stamps its rows at the grain that tells them apart: the time today
 * and yesterday, the weekday this week and last, the date in a month, and the
 * month and year in another year.
 */
type Grain = "time" | "weekday" | "date" | "month";

function daysAgo(iso: string, now: Date): number {
  return Math.round((new Date(now.toDateString()).getTime() - new Date(new Date(iso).toDateString()).getTime()) / 86_400_000);
}

function bucketOf(iso: string, now = new Date()): { key: string; label: string; grain: Grain } {
  const d = new Date(iso);
  const ago = daysAgo(iso, now);
  // Weeks start on Monday.
  const weekday = (now.getDay() + 6) % 7;
  if (ago <= 0) return { key: "today", label: "Today", grain: "time" };
  if (ago === 1) return { key: "yesterday", label: "Yesterday", grain: "time" };
  if (ago <= weekday) return { key: "this-week", label: "This week", grain: "weekday" };
  if (ago <= weekday + 7) return { key: "last-week", label: "Last week", grain: "weekday" };
  const sameYear = d.getFullYear() === now.getFullYear();
  if (sameYear || ago < 365) {
    return {
      key: `${d.getFullYear()}-${d.getMonth()}`,
      label: d.toLocaleDateString(undefined, sameYear ? { month: "long" } : { month: "long", year: "numeric" }),
      grain: "date",
    };
  }
  return { key: `${d.getFullYear()}`, label: String(d.getFullYear()), grain: "month" };
}

function stamp(iso: string, grain: Grain): string {
  const d = new Date(iso);
  if (grain === "time") return d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
  if (grain === "weekday") return d.toLocaleDateString(undefined, { weekday: "short" });
  if (grain === "date") return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
  return d.toLocaleDateString(undefined, { month: "short" });
}

function fullDate(iso: string): string {
  return new Date(iso).toLocaleString(undefined, { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" });
}

function tip(m: MemorySummary): string {
  const folder = folderOf(m.key);
  const lines = [m.key];
  if (folder) lines.push(`In ${folder}`);
  lines.push(`Changed ${fullDate(m.updated_at)} by ${m.updated_by ?? m.created_by}`);
  if (m.created_at && m.created_at !== m.updated_at) lines.push(`Made ${fullDate(m.created_at)} by ${m.created_by}`);
  lines.push(`Version ${m.version}`);
  return lines.join("\n");
}

/** The rail is narrow, so the title gets the room: who changed it is a small
 *  avatar, and the folder and the rest are in the tooltip. */
function Row({
  m,
  onOpen,
  grain,
  indent = false,
}: {
  m: MemorySummary;
  onOpen: (key: string) => void;
  grain: Grain;
  indent?: boolean;
}) {
  const by = m.updated_by ?? m.created_by;
  // A title that's only the file's name says nothing the path doesn't.
  const titled = m.title && m.title !== m.key && m.title !== m.key.split("/").pop();
  return (
    <button
      type="button"
      title={tip(m)}
      onClick={() => onOpen(m.key)}
      className="group flex w-full items-center gap-1.5 rounded pr-2 text-left text-label transition-colors hover:bg-hairline focus-visible:bg-hairline"
      style={{ height: ROW_H, paddingLeft: indent ? 26 : 8 }}
    >
      <FileText className="size-3.5 shrink-0 text-faint" strokeWidth={1.8} />
      {/* One line: what it's called, and on hover or focus where it is, the
          path [[ takes, in the same place so the row never grows. */}
      {titled ? (
        <span className="min-w-0 flex-1 truncate">
          <span className="text-text group-hover:hidden group-focus-visible:hidden">{m.title}</span>
          <span className="hidden font-mono text-text group-hover:inline group-focus-visible:inline">{m.key}</span>
        </span>
      ) : (
        <span className="min-w-0 flex-1 truncate font-mono text-text">{m.key}</span>
      )}
      <Monogram handle={by} className="size-4 shrink-0 text-[8px]" />
      <span className="w-12 shrink-0 text-right text-micro tabular text-faint">{stamp(m.updated_at, grain)}</span>
    </button>
  );
}

/** A group's uploads as one row, opened in place. */
function Files({ files, onOpen, grain }: { files: MemorySummary[]; onOpen: (key: string) => void; grain: Grain }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center gap-1.5 rounded pr-2 text-left text-label text-muted-foreground transition-colors hover:bg-hairline"
        style={{ height: ROW_H, paddingLeft: 8 }}
      >
        <Paperclip className="size-3.5 shrink-0 text-faint" strokeWidth={1.8} />
        <span>{files.length === 1 ? "1 file" : `${files.length} files`}</span>
        <ChevronRight className={cn("size-3 text-faint transition-transform", open && "rotate-90")} />
        <span className="ml-auto w-12 text-right text-micro tabular text-faint">{stamp(files[0].updated_at, grain)}</span>
      </button>
      {open && files.map((f) => <Row key={f.key} m={f} onOpen={onOpen} grain={grain} indent />)}
    </>
  );
}

export function MemoryRecent({ memories, onOpen }: { memories: MemorySummary[]; onOpen: (key: string) => void }) {
  const days = useMemo(() => {
    const sorted = [...memories].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
    const out: { key: string; label: string; grain: Grain; items: MemorySummary[]; files: MemorySummary[] }[] = [];
    for (const m of sorted) {
      const bucket = bucketOf(m.updated_at);
      let day = out.at(-1);
      if (day?.key !== bucket.key) {
        day = { ...bucket, items: [], files: [] };
        out.push(day);
      }
      (m.key.startsWith("uploads/") ? day.files : day.items).push(m);
    }
    return out;
  }, [memories]);

  if (days.length === 0) return <p className="px-3 py-2 text-micro text-faint">No memories match.</p>;
  return (
    <div className="flex flex-col gap-2 py-1">
      {days.map((d) => (
        <section key={d.key} aria-label={d.label}>
          <h3 className="m-0 flex items-baseline gap-1.5 px-2 pb-0.5 text-micro font-medium text-muted-foreground">
            {d.label}
            <span className="tabular font-normal text-faint">{d.items.length + d.files.length}</span>
          </h3>
          {d.items.map((m) => (
            <Row key={m.key} m={m} onOpen={onOpen} grain={d.grain} />
          ))}
          {d.files.length > 0 && <Files files={d.files} onOpen={onOpen} grain={d.grain} />}
        </section>
      ))}
    </div>
  );
}

// MOCK: invented memories over five days, for `?memories=demo`.
export function demoMemories(now = Date.now()): MemorySummary[] {
  const H = 3_600_000;
  const at = (hoursAgo: number) => new Date(now - hoursAgo * H).toISOString();
  const m = (key: string, title: string, by: string, hoursAgo: number, version: number, madeHoursAgo = hoursAgo): MemorySummary => ({
    key,
    title,
    version,
    created_by: by,
    updated_by: by,
    created_at: at(madeHoursAgo),
    updated_at: at(hoursAgo),
  });
  return [
    // Today, a busy one.
    m("decisions/refund-retries", "Retries reuse the idempotency key", "builder", 0.3, 4, 50),
    m("work/fix-refund-retries", "Fix refund retries", "lead", 0.6, 7, 30),
    m("context/stripe-webhooks", "How Stripe's webhooks arrive", "research", 1.1, 2, 26),
    m("status/checkout", "Checkout status", "builder", 1.4, 12, 200),
    m("uploads/refund-flow.png", "refund-flow.png", "builder", 1.6, 1),
    m("uploads/receipt-mobile.png", "receipt-mobile.png", "june", 2.0, 1),
    m("decisions/apple-pay-launch", "Turn on Apple Pay Friday morning", "ada", 2.5, 3, 80),
    m("work/apple-pay-real-iphone", "Test Apple Pay on a real iPhone", "reviewer", 3.1, 5, 80),
    m("context/pricing-call", "Notes from the pricing call", "morgan", 3.4, 1),
    m("uploads/pricing-deck.pdf", "pricing-deck.pdf", "morgan", 3.5, 1),
    m("failed/double-charge-email", "Emailing support on every double charge", "planner", 4.2, 2, 30),
    m("uploads/stripe-dashboard.png", "stripe-dashboard.png", "research", 4.8, 1),
    // Yesterday.
    m("context/test-cards", "Staging only takes test cards", "reviewer", 26, 1),
    m("work/split-ledger-import", "Split the ledger import", "lead", 27, 3, 60),
    m("decisions/ledger-batch-size", "Import ledger rows in batches of 500", "builder", 29, 2, 60),
    m("uploads/ledger-timing.png", "ledger-timing.png", "builder", 29.2, 1),
    // Earlier.
    m("context/checkout-v4", "Checkout v4 screens", "june", 50, 4, 140),
    m("decisions/stripe-move", "Move card payments to Stripe", "ada", 52, 2, 160),
    m("status/ledger", "Ledger status", "planner", 74, 6, 300),
    m("context/agents", "Who does what in this room", "lead", 98, 3, 400),
    // Last week.
    m("decisions/one-hub", "One hub for the whole team", "ada", 24 * 8, 2, 24 * 20),
    m("context/release-checklist", "Release checklist", "lead", 24 * 10, 5, 24 * 40),
    // Months back, a few a month.
    m("decisions/kanban-columns", "Four columns on the board", "ada", 24 * 21, 1),
    m("uploads/board-sketch.png", "board-sketch.png", "june", 24 * 23, 1),
    m("context/onboarding", "How a new agent joins", "lead", 24 * 34, 4, 24 * 90),
    m("failed/polling-wakes", "Waking agents by polling", "research", 24 * 47, 1),
    m("decisions/markdown-store", "Memories are markdown files", "ada", 24 * 63, 2, 24 * 120),
    m("context/glossary", "Words we use", "lead", 24 * 95, 6, 24 * 200),
    // Last year.
    m("decisions/name", "Call it Mycelium", "ada", 24 * 380, 1),
    m("context/first-notes", "First notes", "ada", 24 * 400, 1),
  ];
}
