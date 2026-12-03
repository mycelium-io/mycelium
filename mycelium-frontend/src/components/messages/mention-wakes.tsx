// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * Turning a sent `@` into an interrupt.
 *
 * A plain `@` reaches a working member only when its turn ends, so a message
 * that changes what it's doing can arrive after it has done it. The composer's
 * `@` list already marks a working member and offers `@!`, so most of the time
 * that's decided before sending. When a plain `@` went to one anyway, the
 * composer offers an Interrupt button once, for a few seconds. Nothing
 * stays under the message, and the room gets no line: an interrupt shows as a
 * ⚡ beside the message's time.
 */

import { useState } from "react";
import { Loader2, X, Zap } from "lucide-react";
import { KbdChord } from "@/components/ui/kbd";
import { useKeyAction } from "@/components/keymap-provider";
import { interruptMention } from "@/lib/api";

/** How long the line after sending stays, unless the pointer is on it. */
export const SENT_TO_WORKING_MS = 8_000;

/** Who a message's sender interrupted with it, and when. */
export interface Interrupted {
  by: string;
  handle: string;
  at: string;
}

/** The live frame the hub sends when a sender interrupts someone with a
 *  message already sent (`interrupts._announce`); it draws no row. */
export const INTERRUPTED_FRAME = "message_interrupted";

/**
 * The offer in the composer's own toolbar, beside send, after a plain `@` went
 * to a working member: an Interrupt button naming them, which ⌘↵ also presses
 * while `keyLive` (the box is empty). It sits inside the box rather than over
 * it, so the "is working" line above the composer never runs into it.
 */
export function SentToWorking({
  roomName,
  messageId,
  handles,
  me,
  onDone,
  keyLive = false,
}: {
  roomName: string;
  messageId: string;
  handles: string[];
  me: string;
  onDone: () => void;
  keyLive?: boolean;
}) {
  const [sending, setSending] = useState(false);
  const [done, setDone] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const interrupt = async () => {
    if (sending || done) return;
    setSending(true);
    setError(null);
    try {
      for (const h of handles) await interruptMention(roomName, messageId, h, me);
      setDone(true);
      setTimeout(onDone, 1500);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't interrupt");
    } finally {
      setSending(false);
    }
  };
  useKeyAction("composer.interrupt", () => void interrupt(), { enabled: keyLive && !done });
  const names = handles.map((h) => `@${h}`).join(", ");
  return (
    <div
      role="status"
      className="flex h-7 min-w-0 items-center gap-1 rounded-md border border-border bg-surface pl-1 pr-1 text-micro text-muted-foreground motion-safe:animate-in motion-safe:fade-in-0"
    >
      {done ? (
        <span className="inline-flex min-w-0 items-center gap-1.5 pr-1">
          <Zap className="size-3 shrink-0 text-accent" aria-hidden />
          <span className="truncate">Interrupted {names}</span>
        </span>
      ) : error ? (
        <>
          <span className="truncate text-red">{error}</span>
          <DismissButton onClick={onDone} />
        </>
      ) : (
        <>
          <button
            type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => void interrupt()}
            disabled={sending}
            title={`${names} ${handles.length > 1 ? "are" : "is"} working`}
            className="inline-flex min-w-0 items-center gap-1.5 rounded px-1 py-0.5 font-medium text-accent transition-colors hover:bg-accent-soft"
          >
            {sending ? (
              <Loader2 className="size-3 shrink-0 animate-spin" aria-hidden />
            ) : (
              <Zap className="size-3 shrink-0" aria-hidden />
            )}
            <span className="truncate">Interrupt {names}</span>
            <KbdChord action="composer.interrupt" size="xs" tone="muted" />
          </button>
          <DismissButton onClick={onDone} />
        </>
      )}
    </div>
  );
}

function DismissButton({ onClick }: { onClick: () => void }) {
  return (
    <button
      type="button"
      aria-label="Dismiss"
      onMouseDown={(e) => e.preventDefault()}
      onClick={onClick}
      className="grid size-5 shrink-0 place-items-center rounded text-faint transition-colors hover:bg-hairline hover:text-text"
    >
      <X className="size-3" />
    </button>
  );
}

/** A ⚡ beside a message's time when its sender interrupted someone with it. */
export function InterruptMark({ marks }: { marks: readonly Interrupted[] | undefined }) {
  if (!marks?.length) return null;
  const who = marks.map((m) => `@${m.handle}`).join(", ");
  return (
    <span
      role="img"
      aria-label={`Interrupted ${who}`}
      title={`Interrupted ${who}`}
      className="inline-flex flex-shrink-0 items-center text-accent"
    >
      <Zap className="size-3" aria-hidden />
    </span>
  );
}
