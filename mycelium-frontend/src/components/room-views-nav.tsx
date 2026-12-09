// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { Activity, CalendarClock, Folder, Link2, ListChecks, MessagesSquare, type LucideIcon } from "lucide-react";
import { KeyBadge } from "@/components/key-badge";
import { KbdChord } from "@/components/ui/kbd";
import { Tooltip } from "@/components/ui/tooltip";
import { ROOM_VIEWS, VIEW_LABELS, type View } from "@/lib/room-dock";
import { cn } from "@/lib/utils";

/** The open room's views, as the Rooms rail draws them under the room. */
export interface RoomViewsNav {
  view: View;
  onView: (view: View) => void;
  /** The Channel's message count, shown on its row. */
  channelCount: number | null;
  /** How many schedules the room has, shown on its row when there are any. */
  scheduleCount?: number | null;
}

/** The count a view's row shows, or null for none. */
function countOf(v: View, { channelCount, scheduleCount }: Pick<RoomViewsNav, "channelCount" | "scheduleCount">) {
  if (v === "channel") return channelCount;
  if (v === "schedules") return scheduleCount ? scheduleCount : null;
  return null;
}

const NOUNS: Partial<Record<View, [string, string]>> = {
  channel: ["message", "messages"],
  schedules: ["schedule", "schedules"],
};

/** "1 schedule", "3 schedules": what a screen reader hears for a view's count. */
function countLabel(v: View, count: number) {
  const [one, many] = NOUNS[v] ?? ["", ""];
  return `${count} ${count === 1 ? one : many}`;
}

export const VIEW_ICONS: Record<View, LucideIcon> = {
  channel: MessagesSquare,
  stream: Activity,
  board: ListChecks,
  files: Folder,
  links: Link2,
  schedules: CalendarClock,
};

/**
 * Under the open room in the Rooms rail: its views, one row each, like a
 * folder's contents in a file tree. The one in the view pane is marked; each
 * row names its key on hover (⌘1 to ⌘6 in the desktop app).
 */
export function RoomViewsList({ view, onView, ...counts }: RoomViewsNav) {
  return (
    <nav aria-label="Room views" className="mb-1 flex flex-col">
      {ROOM_VIEWS.map(v => {
        const Icon = VIEW_ICONS[v];
        const current = v === view;
        const count = countOf(v, counts);
        return (
          <button
            key={v}
            type="button"
            aria-current={current ? "page" : undefined}
            data-tour={`tab-${v}`}
            onClick={() => onView(v)}
            className={cn(
              "group/view relative flex h-6 items-center gap-2 rounded pl-7 pr-1.5 text-left text-label transition-colors",
              current ? "bg-hairline text-text" : "text-muted-foreground hover:bg-hairline hover:text-text",
            )}
          >
            <Icon className="size-3.5 flex-shrink-0 text-faint" strokeWidth={1.8} />
            <span className="min-w-0 flex-1 truncate">{VIEW_LABELS[v]}</span>
            {count != null && <span className="text-micro tabular text-faint group-hover/view:hidden">{count}</span>}
            <span className="hidden group-hover/view:inline">
              <KbdChord action={`pane.${v}`} size="xs" tone="muted" />
            </span>
            <KeyBadge action={`pane.${v}`} />
          </button>
        );
      })}
    </nav>
  );
}

/**
 * The folded Rooms rail's version: every view as an icon under the room's
 * monogram, the one shown marked, each one a click away like the rows they
 * fold from.
 */
export function RoomViewIcons({ view, onView, ...counts }: RoomViewsNav) {
  return (
    <nav aria-label="Room views" className="mt-1 flex flex-col items-center gap-0.5">
      {ROOM_VIEWS.map(v => {
        const Icon = VIEW_ICONS[v];
        const current = v === view;
        const count = countOf(v, counts);
        return (
          <Tooltip
            key={v}
            side="right"
            content={
              <span className="flex items-center gap-1.5">
                {VIEW_LABELS[v]}
                <KbdChord action={`pane.${v}`} size="xs" tone="muted" />
              </span>
            }
          >
            <button
              type="button"
              aria-label={VIEW_LABELS[v]}
              aria-current={current ? "page" : undefined}
              onClick={() => onView(v)}
              className={cn(
                "relative flex size-6 items-center justify-center rounded transition-colors hover:bg-hairline hover:text-text",
                current ? "bg-hairline text-text" : "text-faint",
              )}
            >
              <Icon className="size-3.5" strokeWidth={1.8} />
              {count != null && (
                <span
                  aria-label={countLabel(v, count)}
                  className="absolute -right-1 -top-1 rounded-full bg-elevated px-0.5 text-[9px] tabular leading-3 text-muted-foreground"
                >
                  {count > 99 ? "99+" : count}
                </span>
              )}
              <KeyBadge action={`pane.${v}`} overlay />
            </button>
          </Tooltip>
        );
      })}
    </nav>
  );
}
