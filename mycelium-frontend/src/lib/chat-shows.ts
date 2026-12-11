// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/** What a room's chat shows besides what's said in it, from the room's
 *  settings: its threads' messages (`chat-thread-messages`), board moves
 *  (`chat-board-moves`) and pull-request changes (`chat-pr-changes`).
 *
 *  The hub never sends a thread's text in the channel. A thread write raises a
 *  ping naming the message, and the chat quotes the first line of that
 *  message where it has it loaded. */

import type { Event } from "@/lib/room-events";
import type { ThreadMessagesInChat } from "@/lib/room-settings";
import { NOTICE_TYPE, PING_TYPE } from "@/lib/threads";

export interface ChatShows {
  boardMoves: ReadonlySet<string>;
  prChanges: ReadonlySet<string>;
  threadMessages: ThreadMessagesInChat;
}

/** A ping as the chat draws it: whose message it quotes, its first line, and
 *  how many of the thread's messages the line stands for. */
export interface PingLine {
  said: Event;
  quote: string;
  count: number;
}

/** Whether an activity event (a ping or a notice) also gets a line in the
 *  chat. Each stays on the activity rail either way. */
export function alsoInChat(event: Event, shows: ChatShows): boolean {
  if (event.type === PING_TYPE) return shows.threadMessages !== "off";
  if (event.type !== NOTICE_TYPE) return false;
  const subkind = (event.raw.subkind as string) || "filed";
  if (subkind === "upstream") return shows.prChanges.has((event.raw.change as string | undefined) ?? "");
  return shows.boardMoves.has(subkind);
}

function firstLine(text: string): string | undefined {
  return text.split("\n").find((line) => line.trim())?.trim();
}

/**
 * The line each ping draws, by the ping's id; a ping not in the map draws
 * nothing. `each`: one line per ping, quoting its own message. `latest`: a
 * ping followed by another from the same thread folds into the later one,
 * which says how many it stands for and quotes the newest of their messages
 * that is loaded. A ping (or run) with nothing loaded to quote is left to the
 * rail, and with `off` no ping draws.
 */
export function pingLinesOf(
  rows: readonly Event[],
  saidById: ReadonlyMap<string, Event>,
  mode: ThreadMessagesInChat,
): Map<string, PingLine> {
  const lines = new Map<string, PingLine>();
  if (mode === "off") return lines;
  let run: string[] = [];
  rows.forEach((ev, i) => {
    if (ev.type !== PING_TYPE) return;
    run.push((ev.raw.pingMessage as string | undefined) ?? "");
    const next = rows[i + 1];
    if (mode === "latest" && next?.type === PING_TYPE && next.thread === ev.thread) return;
    const said = [...run]
      .reverse()
      .map((id) => saidById.get(id))
      .find(Boolean);
    const quote = said && firstLine(said.content);
    if (said && quote) lines.set(ev.id, { said, quote, count: run.length });
    run = [];
  });
  return lines;
}
