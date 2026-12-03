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
 * composer says so once, for a few seconds, with an Interrupt button. Nothing
 * stays under the message, and the room gets no line: an interrupt shows as a
 * ⚡ beside the message's time.
 */

import { useState } from "react";
import { Loader2, X, Zap } from "lucide-react";
import { KbdChord } from "@/components/ui/kbd";
import { useKeyAction } from "@/components/keymap-provider";
import { interruptMention } from "@/lib/api";
import { WorkingDot } from "@/components/composer-hints";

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
 * The line over the composer's right edge after a plain `@` went to a working
 * member: who's working and an Interrupt button, which ⌘↵ also presses while
 * `keyLive` (the box is empty). No box of its own, so it reads as a note on
 * the composer rather than a message.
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
  const onDismiss = onDone;
  const names = handles.map((h) => `@${h}`).join(", ");
  return (
    <div role="status" className="flex min-w-0 items-center justify-end gap-2 text-micro text-muted-foreground">
      {done ? (
        <span className="inline-flex items-center gap-1.5">
          <Zap className="size-3 text-accent" aria-hidden />
          Interrupted {names}
        </span>
      ) : (
        <>
          {error ? (
            <span className="truncate text-red">{error}</span>
          ) : (
            <span className="inline-flex min-w-0 items-center gap-1.5">
              <WorkingDot />
              <span className="truncate">
                <span className="text-text">{names}</span> {handles.length > 1 ? "are" : "is"} working
              </span>
            </span>
          )}
          <button
            type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => void interrupt()}
            disabled={sending}
            className="inline-flex flex-shrink-0 items-center gap-1.5 rounded-md px-1.5 py-0.5 font-medium text-accent transition-colors hover:bg-accent-soft"
          >
            {sending ? <Loader2 className="size-3 animate-spin" aria-hidden /> : <Zap className="size-3" aria-hidden />}
            Interrupt
            <KbdChord action="composer.interrupt" size="xs" tone="muted" />
          </button>
          <button
            type="button"
            aria-label="Dismiss"
            onMouseDown={(e) => e.preventDefault()}
            onClick={onDismiss}
            className="flex-shrink-0 rounded text-faint transition-colors hover:text-text"
          >
            <X className="size-3" />
          </button>
        </>
      )}
    </div>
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
