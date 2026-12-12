// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The Memory rail's Recent view: a room's memories by when they last changed,
 * newest first.
 *
 * The groups widen with age, so a quiet room doesn't get a heading per row:
 * Today, Yesterday, This week, Last week, then a month at a time this year
 * and in the twelve months before it, then a year at a time. Each group
 * stamps its rows at the grain that tells them apart: the time today and
 * yesterday, the weekday this week and last, the date in a month, and the
 * month in a year.
 *
 * Uploads are memories too, and a busy day of screenshots would bury the
 * rest, so each group's uploads fold into one entry, placed by its newest file.
 */

import type { MemorySummary } from "@/lib/api";

export type Grain = "time" | "weekday" | "date" | "month";

export type RecentEntry =
  | { kind: "memory"; memory: MemorySummary }
  | { kind: "files"; files: MemorySummary[] };

export interface RecentGroup {
  key: string;
  label: string;
  grain: Grain;
  /** How many memories the group holds, files counted one by one. */
  count: number;
  entries: RecentEntry[];
}

const DAY = 86_400_000;

function daysBetween(then: Date, now: Date): number {
  const a = new Date(then.getFullYear(), then.getMonth(), then.getDate()).getTime();
  const b = new Date(now.getFullYear(), now.getMonth(), now.getDate()).getTime();
  return Math.round((b - a) / DAY);
}

/** The group a change at `iso` falls in, seen from `now`. Weeks start on Monday. */
export function groupOf(iso: string, now: Date): { key: string; label: string; grain: Grain } {
  const d = new Date(iso);
  const ago = daysBetween(d, now);
  const intoWeek = (now.getDay() + 6) % 7;
  if (ago <= 0) return { key: "today", label: "Today", grain: "time" };
  if (ago === 1) return { key: "yesterday", label: "Yesterday", grain: "time" };
  if (ago <= intoWeek) return { key: "this-week", label: "This week", grain: "weekday" };
  if (ago <= intoWeek + 7) return { key: "last-week", label: "Last week", grain: "weekday" };
  const sameYear = d.getFullYear() === now.getFullYear();
  if (sameYear || ago < 365) {
    return {
      key: `${d.getFullYear()}-${d.getMonth()}`,
      label: d.toLocaleDateString(undefined, sameYear ? { month: "long" } : { month: "long", year: "numeric" }),
      grain: "date",
    };
  }
  return { key: String(d.getFullYear()), label: String(d.getFullYear()), grain: "month" };
}

/** A row's stamp, at its group's grain. */
export function stampOf(iso: string, grain: Grain): string {
  const d = new Date(iso);
  switch (grain) {
    case "time":
      return d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
    case "weekday":
      return d.toLocaleDateString(undefined, { weekday: "short" });
    case "date":
      return d.toLocaleDateString(undefined, { month: "short", day: "numeric" });
    case "month":
      return d.toLocaleDateString(undefined, { month: "short" });
  }
}

export function isUpload(key: string): boolean {
  return key.startsWith("uploads/");
}

/** `memories` grouped by when they last changed, newest first, seen from `now`. */
export function groupRecent(memories: readonly MemorySummary[], now = new Date()): RecentGroup[] {
  const sorted = [...memories].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  const groups: RecentGroup[] = [];
  for (const m of sorted) {
    const where = groupOf(m.updated_at, now);
    let group = groups.at(-1);
    if (group?.key !== where.key) {
      group = { ...where, count: 0, entries: [] };
      groups.push(group);
    }
    group.count += 1;
    if (!isUpload(m.key)) {
      group.entries.push({ kind: "memory", memory: m });
      continue;
    }
    // The group's files are one entry, where its newest file (the first, as
    // they come newest first) would have been.
    const files = group.entries.find((e): e is Extract<RecentEntry, { kind: "files" }> => e.kind === "files");
    if (files) files.files.push(m);
    else group.entries.push({ kind: "files", files: [m] });
  }
  return groups;
}
