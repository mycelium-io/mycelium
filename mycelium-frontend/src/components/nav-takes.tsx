// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * MOCK: three structural takes on the side nav, picked with `?nav=d|e|f`.
 *   d  Two columns. A strip of rooms, and beside it the open room's own nav.
 *   e  The nav holds only rooms. A room's pages are tabs over the workspace.
 *   f  The nav is the open room's. Other rooms sit behind a switcher.
 */

import Link from "next/link";
import { useState } from "react";
import { ChevronsUpDown, PanelLeftClose, Plus } from "lucide-react";
import type { Room } from "@/lib/api";
import { useRoomMembers, useRoomMemories } from "@/lib/room-data";
import { isOpenWork } from "@/lib/use-status";
import { memoryTitle } from "@/lib/memory-preview";
import { memoryHref } from "@/lib/memory-routes";
import { relativeTime } from "@/lib/relative-time";
import { ROOM_VIEWS, VIEW_LABELS } from "@/lib/room-dock";
import { RoomAvatar } from "@/components/ui/room-avatar";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { VIEW_ICONS, type RoomViewsNav } from "@/components/room-views-nav";
import { cn } from "@/lib/utils";

export interface NavTakeProps {
  rooms: Room[];
  activeRoom: string | null;
  roomViews?: RoomViewsNav;
  unreadByRoom: Map<string, number>;
  onOpen: (room: Room) => void;
  onCollapse?: () => void;
}

const STATUS_DOT: Record<string, string> = {
  working: "bg-accent",
  idle: "bg-muted-foreground",
  blocked: "bg-yellow",
  done: "bg-green",
};

/** A room's pages as rows, roomy. */
function Pages({ view, onView, channelCount }: RoomViewsNav) {
  return (
    <nav aria-label="Room views" className="flex flex-col gap-0.5">
      {ROOM_VIEWS.map(v => {
        const Icon = VIEW_ICONS[v];
        const current = v === view;
        return (
          <button
            key={v}
            type="button"
            aria-current={current ? "page" : undefined}
            onClick={() => onView(v)}
            className={cn(
              "flex h-8 items-center gap-2.5 rounded-md px-2 text-left text-label transition-colors",
              current ? "bg-hairline font-medium text-text" : "text-muted-foreground hover:bg-hairline hover:text-text",
            )}
          >
            <Icon className={cn("size-4 flex-shrink-0", current ? "text-accent" : "text-faint")} strokeWidth={1.8} />
            <span className="min-w-0 flex-1 truncate">{VIEW_LABELS[v]}</span>
            {v === "channel" && channelCount !== null && (
              <span className="text-micro tabular text-faint">{channelCount}</span>
            )}
          </button>
        );
      })}
    </nav>
  );
}

function SectionHead({ children, count }: { children: string; count?: number }) {
  return (
    <div className="flex h-7 items-center gap-2 px-2 text-micro font-medium text-faint">
      {children}
      {count !== undefined && <span className="tabular">{count}</span>}
    </div>
  );
}

/** The open room's tasks and who's in it, under its pages. */
function RoomBody({ room, roomViews }: { room: string; roomViews?: RoomViewsNav }) {
  const { memories } = useRoomMemories(room);
  const { members } = useRoomMembers(room);
  const open = memories.filter(isOpenWork).slice(0, 6);
  const total = memories.filter(isOpenWork).length;
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-2 pb-3">
      {roomViews && <Pages {...roomViews} />}
      <div>
        <SectionHead count={total}>Open tasks</SectionHead>
        <div className="flex flex-col">
          {open.map(m => (
            <Link
              key={m.key}
              href={memoryHref(room, m.key)}
              className="flex h-7 items-center gap-2.5 rounded-md px-2 text-label text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
            >
              <span
                className={cn(
                  "size-1.5 flex-shrink-0 rounded-full",
                  m.meta?.status === "blocked" ? "bg-red" : m.meta?.assignment ? "bg-accent" : "bg-green",
                )}
              />
              <span className="min-w-0 truncate">{memoryTitle(m)}</span>
            </Link>
          ))}
        </div>
      </div>
      {members.length > 0 && (
        <div>
          <SectionHead count={members.length}>Members</SectionHead>
          <div className="flex flex-col">
            {members.map(m => (
              <div key={m.handle} className="flex h-7 items-center gap-2.5 px-2 text-label text-muted-foreground">
                <span className={cn("size-1.5 flex-shrink-0 rounded-full", STATUS_DOT[m.status ?? ""] ?? "bg-faint")} />
                <span className="min-w-0 flex-1 truncate">@{m.handle}</span>
                {m.status && <span className="text-micro text-faint">{m.status}</span>}
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

/** d: a strip of rooms, and the open room's nav beside it. */
export function TwoColumnNav({ rooms, activeRoom, roomViews, unreadByRoom, onOpen }: NavTakeProps) {
  const room = rooms.find(r => r.name === activeRoom);
  return (
    <aside data-tour="rooms" className="flex min-w-0 flex-1 overflow-hidden bg-surface/50">
      <div className="flex w-[60px] flex-none flex-col items-center gap-2.5 border-r border-border bg-surface py-3">
        {rooms.map(r => {
          const active = r.name === activeRoom;
          const unread = active ? 0 : unreadByRoom.get(r.name) ?? 0;
          return (
            <button
              key={r.name}
              type="button"
              aria-label={r.name}
              title={r.name}
              onClick={() => onOpen(r)}
              className="relative"
            >
              {active && <span className="absolute -left-3 top-1/2 h-6 w-1 -translate-y-1/2 rounded-r-full bg-accent" />}
              <RoomAvatar
                name={r.name}
                className={cn(
                  "size-9 text-[11px] transition-[border-radius]",
                  active ? "rounded-lg ring-2 ring-accent/60" : "rounded-xl opacity-80 hover:rounded-lg hover:opacity-100",
                )}
              />
              {unread > 0 && (
                <span className="absolute -right-1 -top-1 size-2.5 rounded-full bg-accent ring-2 ring-surface" />
              )}
            </button>
          );
        })}
        <button
          type="button"
          aria-label="New room"
          className="flex size-9 items-center justify-center rounded-xl border border-dashed border-border text-faint transition-colors hover:border-border2 hover:text-text"
        >
          <Plus className="size-4" />
        </button>
      </div>
      <div className="flex min-w-0 flex-1 flex-col">
        {room ? (
          <>
            <div className="px-4 pt-4 pb-3">
              <div className="truncate text-ui font-medium text-text">{room.title || room.name}</div>
              {room.description && (
                <p className="mt-0.5 line-clamp-2 text-micro text-faint">{room.description}</p>
              )}
            </div>
            <RoomBody room={room.name} roomViews={roomViews} />
          </>
        ) : (
          <p className="px-4 pt-4 text-label text-faint">Pick a room</p>
        )}
      </div>
    </aside>
  );
}

/** e: only rooms, each with a second line. Its pages are tabs over the workspace. */
export function RoomsOnlyNav({ rooms, activeRoom, unreadByRoom, onOpen, onCollapse }: NavTakeProps) {
  const now = Date.now();
  return (
    <aside data-tour="rooms" className="flex min-w-0 flex-1 flex-col overflow-hidden bg-surface/50">
      <div className="flex h-11 flex-shrink-0 items-center gap-2 px-4">
        <span className="text-label font-medium text-text">Rooms</span>
        <span className="text-micro tabular text-faint">{rooms.length}</span>
        <button type="button" aria-label="New room" className="ml-auto text-faint hover:text-text">
          <Plus className="size-4" />
        </button>
        <button type="button" aria-label="Hide rooms" onClick={onCollapse} className="text-faint hover:text-text">
          <PanelLeftClose className="size-4" />
        </button>
      </div>
      <nav className="flex flex-col gap-1 overflow-y-auto px-2 pb-3">
        {rooms.map(r => {
          const active = r.name === activeRoom;
          const unread = active ? 0 : unreadByRoom.get(r.name) ?? 0;
          const at = Date.parse(r.last_activity ?? r.created_at);
          return (
            <button
              key={r.name}
              type="button"
              onClick={() => onOpen(r)}
              aria-current={active ? "page" : undefined}
              className={cn(
                "flex items-center gap-3 rounded-lg px-2.5 py-2 text-left transition-colors",
                active ? "bg-hairline" : "hover:bg-hairline",
              )}
            >
              <RoomAvatar name={r.name} className="size-9 rounded-lg text-[11px]" />
              <span className="min-w-0 flex-1">
                <span className="flex items-center gap-2">
                  <span
                    className={cn(
                      "min-w-0 flex-1 truncate text-body",
                      active || unread > 0 ? "font-medium text-text" : "text-muted-foreground",
                    )}
                  >
                    {r.name}
                  </span>
                </span>
                <span className="flex items-center gap-2">
                  <span className="min-w-0 flex-1 truncate text-micro text-faint">
                    {r.description || `Active ${relativeTime(at, now)}`}
                  </span>
                  {unread > 0 && (
                    <span className="flex h-4 min-w-4 flex-shrink-0 items-center justify-center rounded-full bg-accent px-1 text-[10px] font-semibold tabular leading-none text-accent-fg">
                      {unread > 9 ? "9+" : unread}
                    </span>
                  )}
                </span>
              </span>
            </button>
          );
        })}
      </nav>
    </aside>
  );
}

/** e's other half: the room's pages as tabs across the top of the workspace. */
export function RoomViewTabs({ view, onView, channelCount }: RoomViewsNav) {
  return (
    <nav aria-label="Room views" className="flex h-11 flex-shrink-0 items-end gap-1 border-b border-border px-4">
      {ROOM_VIEWS.map(v => {
        const Icon = VIEW_ICONS[v];
        const current = v === view;
        return (
          <button
            key={v}
            type="button"
            aria-current={current ? "page" : undefined}
            onClick={() => onView(v)}
            className={cn(
              "relative flex h-9 items-center gap-2 px-3 text-label transition-colors",
              current ? "text-text" : "text-muted-foreground hover:text-text",
            )}
          >
            <Icon className={cn("size-3.5", current ? "text-accent" : "text-faint")} strokeWidth={1.8} />
            {VIEW_LABELS[v]}
            {v === "channel" && channelCount !== null && (
              <span className="text-micro tabular text-faint">{channelCount}</span>
            )}
            {current && <span className="absolute inset-x-2 -bottom-px h-0.5 rounded-full bg-accent" />}
          </button>
        );
      })}
    </nav>
  );
}

/** f: the open room's own nav, with every other room behind a switcher. */
export function RoomFirstNav({ rooms, activeRoom, roomViews, unreadByRoom, onOpen }: NavTakeProps) {
  const [open, setOpen] = useState(false);
  const room = rooms.find(r => r.name === activeRoom);
  const unreadElsewhere = rooms.filter(r => r.name !== activeRoom && (unreadByRoom.get(r.name) ?? 0) > 0).length;
  return (
    <aside data-tour="rooms" className="flex min-w-0 flex-1 flex-col overflow-hidden bg-surface/50">
      <div className="p-2">
        <Popover open={open} onOpenChange={setOpen}>
          <PopoverTrigger className="flex w-full items-center gap-3 rounded-lg border border-border bg-surface px-2.5 py-2 text-left transition-colors hover:border-border2 data-[popup-open]:border-border2">
            <RoomAvatar name={room?.name ?? "?"} className="size-8 rounded-lg text-[10px]" />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-body font-medium text-text">{room?.name ?? "Pick a room"}</span>
              <span className="block truncate text-micro text-faint">
                {unreadElsewhere > 0 ? `${unreadElsewhere} other rooms unread` : `${rooms.length} rooms`}
              </span>
            </span>
            <ChevronsUpDown className="size-4 flex-shrink-0 text-faint" />
          </PopoverTrigger>
          <PopoverContent align="start" className="w-64 p-1">
            {rooms.map(r => {
              const unread = r.name === activeRoom ? 0 : unreadByRoom.get(r.name) ?? 0;
              return (
                <button
                  key={r.name}
                  type="button"
                  onClick={() => {
                    setOpen(false);
                    onOpen(r);
                  }}
                  className="flex w-full items-center gap-2.5 rounded-md px-2 py-1.5 text-left text-label transition-colors hover:bg-hairline"
                >
                  <RoomAvatar name={r.name} className="size-5 rounded-[5px] text-[9px]" />
                  <span className={cn("min-w-0 flex-1 truncate", r.name === activeRoom ? "font-medium text-text" : "text-muted-foreground")}>
                    {r.name}
                  </span>
                  {unread > 0 && <span className="size-2 rounded-full bg-accent" />}
                </button>
              );
            })}
          </PopoverContent>
        </Popover>
      </div>
      {room && <RoomBody room={room.name} roomViews={roomViews} />}
    </aside>
  );
}
