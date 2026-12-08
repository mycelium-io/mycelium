// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useMemo, type ReactNode } from "react";
import { Tooltip } from "@/components/ui/tooltip";
import { upstreamAge, upstreamForHref, type RoomStatus, type UpstreamRef } from "@/lib/board/upstream";
import { useRoomStatus } from "@/lib/room-data";
import { cn } from "@/lib/utils";

const MESSAGE_ORIGIN = "message:";

/** What a message's answers draw as: everything a chip shows. A row compares
 *  these rather than the lists, so a status poll that changed nothing it shows
 *  doesn't draw it again. */
export function drawnAs(answers: UpstreamRef[] | undefined): string {
  return (answers ?? [])
    .map((a) => [a.ref, a.url, a.state, a.label, upstreamAge(a.age_seconds)].join("|"))
    .join("\n");
}

/** Every message's answers from the room's status, by message id. */
export function upstreamByMessage(status: RoomStatus | null | undefined): Map<string, UpstreamRef[]> {
  const byMessage = new Map<string, UpstreamRef[]>();
  if (!status) return byMessage;
  const byRef = new Map(status.refs.map((r) => [r.ref, r]));
  for (const [origin, keys] of Object.entries(status.rows ?? {})) {
    if (!origin.startsWith(MESSAGE_ORIGIN)) continue;
    const answers = keys.map((k) => byRef.get(k)).filter((r): r is UpstreamRef => r !== undefined);
    if (answers.length) byMessage.set(origin.slice(MESSAGE_ORIGIN.length), answers);
  }
  return byMessage;
}

/** The room's answers for the links in its messages, read once for the whole
 *  list and handed to each row. */
export function useUpstreamByMessage(roomName: string): Map<string, UpstreamRef[]> {
  const { status } = useRoomStatus(roomName);
  return useMemo(() => upstreamByMessage(status), [status]);
}

/** What a message draws after a link: the chip for whatever that link points
 *  at, when the hub has an answer for it. */
export function linkStatusFor(answers: UpstreamRef[] | undefined): ((href: string) => ReactNode) | undefined {
  if (!answers?.length) return undefined;
  return function linkStatus(href: string) {
    const answer = upstreamForHref(answers, href);
    return answer ? <UpstreamChip answer={answer} /> : null;
  };
}

/** The dot's color, by the board's six states. */
const TONE: Record<string, string> = {
  failed: "bg-red",
  blocked: "bg-yellow",
  pending: "bg-yellow",
  ok: "bg-green",
  done: "bg-accent",
  unknown: "bg-faint",
};

/**
 * Where a linked thing stands, drawn just after the link to it in a message:
 * "CI failing", "approved", "merged". It is the same answer the board's row
 * shows, from the hub's status cache, so it is never fetched here. Nothing
 * is drawn until the hub has an answer.
 */
export function UpstreamChip({ answer, className }: { answer: UpstreamRef; className?: string }) {
  if (!answer.state || !answer.label) return null;
  const age = upstreamAge(answer.age_seconds);
  return (
    <Tooltip content={age ? `${answer.id} · checked ${age}` : answer.id} side="top">
      <span
        data-testid="upstream-chip"
        className={cn(
          "mx-1 inline-flex max-w-48 items-baseline gap-1 rounded border border-border px-1 align-baseline text-micro leading-tight text-muted-foreground",
          className,
        )}
      >
        <span aria-hidden className={cn("size-1.5 shrink-0 self-center rounded-full", TONE[answer.state] ?? TONE.unknown)} />
        <span className="truncate">{answer.label}</span>
      </span>
    </Tooltip>
  );
}
