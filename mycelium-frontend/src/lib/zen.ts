// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

// Zen mode: a room as just its chat (`app/room/[name]/zen`). It's reached
// from a room and left again by the same action: its key (`view.zen`), the
// palette, or the desktop app's View menu, which fires `ZEN_EVENT` in the page.

import { useCallback, useEffect } from "react";
import { useRouter } from "next/navigation";
import { useKeyAction } from "@/components/keymap-provider";

/** Fired on `window` by the desktop app's View › Zen Mode. */
export const ZEN_EVENT = "mycelium:zen";

export const roomHref = (room: string) => `/room/${encodeURIComponent(room)}`;
export const zenHref = (room: string) => `${roomHref(room)}/zen`;

/** Run `go` on the zen action, from its key or the View menu. */
export function useZenToggle(go: () => void): void {
  useKeyAction("view.zen", go);
  useEffect(() => {
    window.addEventListener(ZEN_EVENT, go);
    return () => window.removeEventListener(ZEN_EVENT, go);
  }, [go]);
}

/** How long leaving zen takes to play before the room comes back. */
export const ZEN_LEAVE_MS = 220;

/** Into zen from a room. */
export function useEnterZen(room: string): () => void {
  const router = useRouter();
  return useCallback(() => router.push(zenHref(room)), [router, room]);
}
