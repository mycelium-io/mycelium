// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * Zen mode: a room as just its chat and composer, full screen
 * (`app/room/[name]/zen`).
 *
 * Nothing else is on screen until it's reached for. The room's other parts
 * are the same components the room page draws, brought in from the edges:
 *   - the top edge shows the room's name, the way out and the keys, and they
 *     show by themselves for a moment as zen opens;
 *   - the left edge brings in the rooms (`alt+b` pins it, as it folds the
 *     rooms rail in a room; `[` and `]` step between rooms, staying in zen);
 *   - the right edge brings in members, memory and agents (`\` pins it, and
 *     `alt+a` and `alt+m` open it at Members or Memory, as in a room);
 *   - a memory or thread opened from the chat peeks in beside it, and expands
 *     to the whole screen; Esc steps back out, one layer at a time.
 * The way in and out is one action (`view.zen`, ⌥Z, and the desktop app's
 * View › Zen Mode), and the chat eases in and out when motion isn't reduced.
 */

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ArrowLeft, Maximize2, Minimize2, X } from "lucide-react";
import { EventStream } from "@/components/event-stream";
import { useKeyAction, useKeyScope } from "@/components/keymap-provider";
import { MemoryView } from "@/components/memory-view";
import { RoomChatBox } from "@/components/room-chat-box";
import { RoomInspector, type Tab } from "@/components/room-inspector";
import { RoomsSidebar } from "@/components/rooms-sidebar";
import { ThreadView } from "@/components/thread-view";
import { IconButton } from "@/components/ui/icon-button";
import { Kbd, KbdChord } from "@/components/ui/kbd";
import { useRoomThreads } from "@/lib/room-data";
import { cn } from "@/lib/utils";
import { ZEN_LEAVE_MS, roomHref, useZenToggle, zenHref } from "@/lib/zen";

/** How long a room's name, the way out and the keys stay up as zen opens. */
export const ZEN_TITLE_MS = 2500;

type Peek = { kind: "memory"; key: string } | { kind: "thread"; episode: string };
type Edge = "rooms" | "room" | null;

/** A card that floats in from one edge, over the chat, never beside it. */
function EdgeCard({
  side,
  open,
  onLeave,
  className,
  children,
}: {
  side: "left" | "right";
  open: boolean;
  onLeave: () => void;
  className?: string;
  children: ReactNode;
}) {
  return (
    <div
      data-edge={side}
      data-open={open || undefined}
      aria-hidden={!open}
      inert={!open}
      onMouseLeave={onLeave}
      className={cn(
        // Over everything, the peek too: it's what the pointer went to the edge for.
        "absolute inset-y-3 z-40 flex max-w-full overflow-hidden rounded-xl border border-border bg-surface shadow-xl transition duration-200",
        side === "left" ? "left-3" : "right-3",
        open ? "translate-x-0 opacity-100" : side === "left" ? "pointer-events-none -translate-x-4 opacity-0" : "pointer-events-none translate-x-4 opacity-0",
        className,
      )}
    >
      {children}
    </div>
  );
}

export function ZenRoom({ roomName }: { roomName: string }) {
  useKeyScope("room");
  const threads = useRoomThreads(roomName);
  const [peek, setPeek] = useState<Peek | null>(null);
  const [wide, setWide] = useState(false);
  // An edge shown because the pointer went to it, or pinned by its key.
  const [edge, setEdge] = useState<Edge>(null);
  const [pinned, setPinned] = useState<Edge>(null);
  const shown = pinned ?? edge;

  // The room's name stays up for a moment after the room opens, then fades.
  const [arrived, setArrived] = useState(true);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- a new room shows its name again
    setArrived(true);
    const t = setTimeout(() => setArrived(false), ZEN_TITLE_MS);
    return () => clearTimeout(t);
  }, [roomName]);

  const openMemory = useCallback((key: string) => {
    setPeek({ kind: "memory", key });
    setEdge(null);
  }, []);
  const openThread = useCallback((episode: string) => {
    setPeek({ kind: "thread", episode });
    setEdge(null);
  }, []);
  const closePeek = useCallback(() => {
    setPeek(null);
    setWide(false);
  }, []);

  // Esc steps back one layer: a wide peek, then the peek, then an edge.
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      if (wide) setWide(false);
      else if (peek) closePeek();
      else if (shown) {
        setPinned(null);
        setEdge(null);
      } else return;
      e.preventDefault();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [wide, peek, shown, closePeek]);

  // The rails' own keys, meaning here what they mean in a room, so zen adds
  // none: the rooms (`alt+b`), the room's panel (`\`), and its Members or
  // Memory (`alt+a`, `alt+m`). `[` and `]` still step between rooms.
  const pin = (side: Edge) => setPinned((p) => (p === side ? null : side));
  const [tab, setTab] = useState<Tab>("agents");
  const [reveal, setReveal] = useState(0);
  const openTab = (next: Tab) => {
    setTab(next);
    setReveal((n) => n + 1);
    setPinned("room");
  };
  useKeyAction("rooms.toggle", () => pin("rooms"));
  useKeyAction("rail.toggle", () => pin("room"));
  useKeyAction("rail.agents", () => openTab("agents"));
  useKeyAction("rail.memory", () => openTab("memory"));

  // The same action that came in goes back out: its key, the View menu or
  // Leave zen. The chat eases out first, as it eased in, then the room returns.
  const router = useRouter();
  const [leaving, setLeaving] = useState(false);
  const leave = useCallback(() => {
    setLeaving(true);
    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    setTimeout(() => router.push(roomHref(roomName)), reduced ? 0 : ZEN_LEAVE_MS);
  }, [router, roomName]);
  useZenToggle(leave);

  const threadTarget = useMemo(
    () => (peek?.kind === "thread" ? { episode: peek.episode, title: threads.get(peek.episode)?.title ?? null } : null),
    [peek, threads],
  );
  const peekTitle = peek?.kind === "memory" ? peek.key : (threadTarget?.title ?? "Thread");

  return (
    <div className="fixed inset-0 overflow-hidden bg-background text-text">
      {/* The top edge: the room, the way out and the keys, shown on approach. */}
      <div className="group/top absolute inset-x-0 top-0 z-20 h-12">
        {/* The room's name, centered: there when the room opens, faded once
            you're reading, and back whenever the pointer comes to the top. */}
        <button
          type="button"
          data-arrived={arrived || undefined}
          onClick={() => pin("rooms")}
          className={cn(
            "absolute left-1/2 top-3 -translate-x-1/2 rounded-md px-2 py-0.5 text-body font-medium text-text transition-opacity duration-700 hover:bg-hairline group-hover/top:opacity-100",
            arrived ? "opacity-100" : "opacity-0",
          )}
        >
          {roomName}
        </button>
        {/* The way out and the keys: up with the room's name as zen opens, so
            they're seen once, then only when the pointer comes to the top. */}
        <div
          className={cn(
            "flex h-full items-center gap-3 px-4 text-label text-muted-foreground transition-opacity duration-700 group-hover/top:opacity-100",
            arrived ? "opacity-100" : "opacity-0",
          )}
        >
          <Link
            href={roomHref(roomName)}
            onClick={(e) => {
              if (e.metaKey || e.ctrlKey || e.shiftKey || e.button !== 0) return;
              e.preventDefault();
              leave();
            }}
            className="flex items-center gap-1.5 rounded-md px-1.5 py-1 transition-colors hover:bg-hairline hover:text-text"
          >
            <ArrowLeft className="size-3.5" />
            Leave zen
            <KbdChord action="view.zen" />
          </Link>
          {/* A narrow window has no room for the keys beside the name. */}
          <span className="ml-auto hidden items-center gap-3 text-micro md:flex">
            <span className="flex items-center gap-1">
              <KbdChord action="rooms.toggle" /> Rooms
            </span>
            <span className="flex items-center gap-1">
              <KbdChord action="rail.toggle" /> Members and memory
            </span>
            <span className="flex items-center gap-1">
              <KbdChord chord="mod+k" /> Go to
            </span>
            <span className="flex items-center gap-1">
              <Kbd>Esc</Kbd> Back
            </span>
          </span>
        </div>
      </div>

      {/* The edges the pointer reaches for. */}
      <div aria-hidden data-edge-zone="rooms" className="absolute inset-y-0 left-0 z-20 w-3" onMouseEnter={() => setEdge("rooms")} />
      <div aria-hidden data-edge-zone="room" className="absolute inset-y-0 right-0 z-20 w-3" onMouseEnter={() => setEdge("room")} />

      {/* The chat and composer, centered, and nothing else. */}
      <main
        className={cn(
          "mx-auto flex h-full max-w-2xl flex-col px-4 pt-12 transition-opacity duration-200",
          // Entering: the chat settles into the middle as the room's frame falls
          // away. Once, and not at all when motion is reduced.
          "motion-safe:animate-in motion-safe:fade-in-0 motion-safe:zoom-in-95 motion-safe:slide-in-from-bottom-4 motion-safe:duration-500 motion-safe:ease-out",
          peek && !wide && "lg:mr-auto lg:ml-12",
          wide && "opacity-0",
          leaving && "motion-safe:scale-95 opacity-0",
        )}
      >
        <div className="min-h-0 flex-1">
          <EventStream roomName={roomName} onOpenMemory={openMemory} onOpenThread={openThread} activity={false} />
        </div>
        <div className="pb-6">
          <RoomChatBox roomName={roomName} onOpenMemory={openMemory} receivesInserts />
        </div>
      </main>

      {/* Rooms, from the left. A room picked here, or `[` and `]`, opens in zen too. */}
      <EdgeCard side="left" open={shown === "rooms"} onLeave={() => setEdge(null)} className="w-64">
        <RoomsSidebar activeRoom={roomName} roomHref={zenHref} />
      </EdgeCard>

      {/* The room: members, memory and what each agent is doing, from the right. */}
      <EdgeCard side="right" open={shown === "room"} onLeave={() => setEdge(null)} className="w-80">
        <RoomInspector roomName={roomName} open tab={tab} reveal={reveal} onTabChange={setTab} onOpenMemory={openMemory} />
      </EdgeCard>

      {/* A memory or thread, peeking in beside the chat (all of a narrow
          window), or the whole screen. */}
      {peek && (
        <aside
          aria-label={peekTitle}
          data-wide={wide || undefined}
          className={cn(
            // Over the top edge's bar, so its own buttons take their clicks.
            "absolute inset-y-0 right-0 z-30 flex flex-col border-l border-border bg-background shadow-2xl transition-all duration-200",
            wide ? "w-full" : "w-full max-w-xl",
          )}
        >
          <div className="flex h-10 shrink-0 items-center gap-1 border-b border-border px-2">
            <span className="min-w-0 flex-1 truncate px-1 text-label text-muted-foreground">{peekTitle}</span>
            <IconButton label={wide ? "Back to the chat" : "Full screen"} onClick={() => setWide((w) => !w)}>
              {wide ? <Minimize2 /> : <Maximize2 />}
            </IconButton>
            <IconButton label="Close" onClick={closePeek}>
              <X />
            </IconButton>
          </div>
          <div className={cn("min-h-0 flex-1", wide && "mx-auto w-full max-w-3xl")}>
            {peek.kind === "memory" ? (
              <MemoryView key={peek.key} roomName={roomName} memoryKey={peek.key} onOpenMemory={openMemory} />
            ) : (
              threadTarget && (
                <ThreadView roomName={roomName} target={threadTarget} onClose={closePeek} showClose={false} onOpenMemory={openMemory} />
              )
            )}
          </div>
        </aside>
      )}
    </div>
  );
}
