// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * Zen mode, a mock: a room as just its chat and composer, full screen.
 *
 * Nothing else is on screen until it's reached for. The room's other parts
 * are the same components the room page draws, brought in from the edges:
 *   - the top edge shows the room's name, the way out and the keys;
 *   - the left edge brings in the rooms (`[` pins it);
 *   - the right edge brings in members, memory and agents (`]` pins it);
 *   - a memory or thread opened from the chat peeks in beside it, and expands
 *     to the whole screen; Esc steps back out, one layer at a time.
 */

import Link from "next/link";
import { useParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { ArrowLeft, Maximize2, Minimize2, X } from "lucide-react";
import { AgentOpenerProvider } from "@/components/agent-opener";
import { EventStream } from "@/components/event-stream";
import { InstallModalProvider } from "@/components/install-modal";
import { useKeyScope } from "@/components/keymap-provider";
import { MemoryView } from "@/components/memory-view";
import { RoomChatBox } from "@/components/room-chat-box";
import { RoomInspector } from "@/components/room-inspector";
import { RoomsSidebar } from "@/components/rooms-sidebar";
import { ThreadView } from "@/components/thread-view";
import { IconButton } from "@/components/ui/icon-button";
import { Kbd, KbdChord } from "@/components/ui/kbd";
import { parseRoomNameParam } from "@/lib/memory-routes";
import { useRoomThreads } from "@/lib/room-data";
import { cn } from "@/lib/utils";

type Peek = { kind: "memory"; key: string } | { kind: "thread"; episode: string };
type Edge = "rooms" | "room" | null;

/** Whether a key press was typed into a field, where `[` and `]` are text. */
const typing = (e: KeyboardEvent) => {
  const el = e.target as HTMLElement | null;
  return !!el && (el.isContentEditable || /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName));
};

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
      onMouseLeave={onLeave}
      className={cn(
        // Over everything, the peek too: it's what the pointer went to the edge for.
        "absolute inset-y-3 z-40 flex overflow-hidden rounded-xl border border-border bg-surface shadow-xl transition duration-200",
        side === "left" ? "left-3" : "right-3",
        open ? "translate-x-0 opacity-100" : side === "left" ? "pointer-events-none -translate-x-4 opacity-0" : "pointer-events-none translate-x-4 opacity-0",
        className,
      )}
    >
      {children}
    </div>
  );
}

function ZenRoom({ roomName }: { roomName: string }) {
  useKeyScope("room");
  const threads = useRoomThreads(roomName);
  const [peek, setPeek] = useState<Peek | null>(null);
  const [wide, setWide] = useState(false);
  // An edge shown because the pointer went to it, or pinned by its key.
  const [edge, setEdge] = useState<Edge>(null);
  const [pinned, setPinned] = useState<Edge>(null);
  const shown = pinned ?? edge;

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

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      // Esc steps back one layer: a wide peek, then the peek, then an edge.
      if (e.key === "Escape") {
        if (wide) setWide(false);
        else if (peek) closePeek();
        else if (shown) {
          setPinned(null);
          setEdge(null);
        } else return;
        e.preventDefault();
        return;
      }
      if (typing(e) || e.metaKey || e.ctrlKey || e.altKey) return;
      if (e.key === "[" || e.key === "]") {
        const side: Edge = e.key === "[" ? "rooms" : "room";
        setPinned((p) => (p === side ? null : side));
        e.preventDefault();
      }
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [wide, peek, shown, closePeek]);

  const threadTarget = useMemo(
    () => (peek?.kind === "thread" ? { episode: peek.episode, title: threads.get(peek.episode)?.title ?? null } : null),
    [peek, threads],
  );

  return (
    <div className="fixed inset-0 overflow-hidden bg-background text-text">
      {/* The top edge: the room, the way out and the keys, shown on approach. */}
      <div className="group/top absolute inset-x-0 top-0 z-20 h-12">
        <div className="flex h-full items-center gap-3 px-4 text-label text-muted-foreground opacity-0 transition-opacity duration-200 group-hover/top:opacity-100">
          <Link
            href={`/room/${encodeURIComponent(roomName)}`}
            className="flex items-center gap-1.5 rounded-md px-1.5 py-1 transition-colors hover:bg-hairline hover:text-text"
          >
            <ArrowLeft className="size-3.5" />
            Leave zen
          </Link>
          <button
            type="button"
            onClick={() => setPinned((p) => (p === "rooms" ? null : "rooms"))}
            className="rounded-md px-1.5 py-1 font-medium text-text transition-colors hover:bg-hairline"
          >
            {roomName}
          </button>
          <span className="ml-auto flex items-center gap-3 text-micro">
            <span className="flex items-center gap-1">
              <Kbd>[</Kbd> Rooms
            </span>
            <span className="flex items-center gap-1">
              <Kbd>]</Kbd> Room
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
      <div aria-hidden className="absolute inset-y-0 left-0 z-20 w-3" onMouseEnter={() => setEdge("rooms")} />
      <div aria-hidden className="absolute inset-y-0 right-0 z-20 w-3" onMouseEnter={() => setEdge("room")} />

      {/* The chat and composer, centered, and nothing else. */}
      <main
        className={cn(
          "mx-auto flex h-full max-w-2xl flex-col pt-12 transition-opacity duration-200",
          peek && !wide && "lg:mr-auto lg:ml-12",
          wide && "opacity-0",
        )}
      >
        <div className="min-h-0 flex-1">
          <EventStream roomName={roomName} onOpenMemory={openMemory} onOpenThread={openThread} activity={false} />
        </div>
        <div className="pb-6">
          <RoomChatBox roomName={roomName} onOpenMemory={openMemory} receivesInserts />
        </div>
      </main>

      {/* Rooms, from the left. */}
      <EdgeCard side="left" open={shown === "rooms"} onLeave={() => setEdge(null)} className="w-64">
        <RoomsSidebar activeRoom={roomName} />
      </EdgeCard>

      {/* The room: members, memory and what each agent is doing, from the right. */}
      <EdgeCard side="right" open={shown === "room"} onLeave={() => setEdge(null)} className="w-80">
        <RoomInspector roomName={roomName} open onOpenMemory={openMemory} />
      </EdgeCard>

      {/* A memory or thread, peeking in beside the chat, or the whole screen. */}
      {peek && (
        <aside
          className={cn(
            // Over the top edge's bar, so its own buttons take their clicks.
            "absolute inset-y-0 right-0 z-30 flex flex-col border-l border-border bg-background shadow-2xl transition-all duration-200",
            wide ? "w-full" : "w-full max-w-xl",
          )}
        >
          <div className="flex h-10 shrink-0 items-center gap-1 border-b border-border px-2">
            <span className="min-w-0 flex-1 truncate px-1 text-label text-muted-foreground">
              {peek.kind === "memory" ? peek.key : (threadTarget?.title ?? "Thread")}
            </span>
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

/** Zen mode for a room, at `/room/{room}/zen`. */
export default function ZenPage() {
  const params = useParams();
  const roomName = parseRoomNameParam(params.name as string);
  // What the app shell gives every page, without the shell itself.
  return (
    <InstallModalProvider>
      <AgentOpenerProvider roomName={roomName}>
        <Suspense fallback={null}>
          <ZenRoom roomName={roomName} />
        </Suspense>
      </AgentOpenerProvider>
    </InstallModalProvider>
  );
}
