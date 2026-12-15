// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * What a room message says, in a line.
 *
 * Every surface that renders a room message as prose — the channel feed, the
 * board's daily log — reads it through {@link parseEvent}, and every surface
 * that needs the parsed envelope without the prose (the notification
 * classifier, the message inspector) shares {@link unwrapContent}, the
 * parse-and-fall-back preamble: content may be a JSON string or an object,
 * the payload may be nested under `.payload`, fall back rather than throw.
 * A change to a payload's shape lands here once, not once per surface.
 */

import { NOTICE_TYPE, PING_TYPE, envelopeOf, frameType, noticeOf, pingOf } from "@/lib/threads";
import type { MessageReactions } from "@/lib/api";
import { conductorLineOf, type ConductorLine } from "@/lib/conductor-line";
import { answerOf, askOf, type ApprovalAsk, type AskReply } from "@/lib/approvals";

export interface Event {
  /** Render key only — synthesized, so a message republished by a status
   *  transition can't collide with the row it updates. */
  id: string;
  /** The backend's id for this message, where it has one. Stable across reads
   *  (the transcript derives it from the envelope id), which is what a search
   *  result points at. A live frame names it as `read_id`, so a message that
   *  arrived live and the same one read from history share it. */
  messageId: string | null;
  /** A live frame's own id, the envelope id that an edit or a ping names the
   *  message by; `null` for a message read from history. */
  wireId: string | null;
  type: string;
  content: string;
  sender: string;
  recipient: string | null;
  time: string;
  /** The full stamp, for ordering two reads into one feed. */
  at: string;
  // The episode URN this event belongs to, when it rode one. Negotiation
  // turns share their mediator's episode; casual chat carries the room default
  // or none. Lets the feed group/fold one negotiation's turns together.
  episode: string | null;
  /** The id of the message this one revises, when it is an amendment. The feed
   *  folds it into that message rather than showing it as a row of its own. */
  amends: string | null;
  /** The same message's id as the history read gives it (`amends_read_id`):
   *  a row read from history knows only that id, not the wire id in `amends`. */
  amendsRead?: string | null;
  /** True once an amendment has revised this message's text. */
  edited: boolean;
  /** The emoji on this message and who put each on, as the hub folded them. */
  reactions: MessageReactions[];
  /** When this is a reaction (live only; a read has folded it already): the
   *  message it's on, by its envelope id and its read id, the emoji, and
   *  whether it puts the emoji on or takes it off. The feed folds it into that
   *  message and never shows it as a row. */
  reacts: Reacts | null;
  /** The thread a **ping** is about — never the episode the ping itself rode,
   *  which is the room. Null on everything that is not a ping. */
  thread: string | null;
  /** Who wrote in the thread, on a ping. The row's own sender is the system
   *  that raised it, which is nobody, so the writer is read from the payload. */
  pingSenders: string[];
  /** A conductor post's structured line, which the feed draws instead of its
   *  prose (the prompt its members read). Null on everything else. */
  conductor: ConductorLine | null;
  /** An agent's ask of one person (an approval), which the feed draws as a
   *  card. Null on everything else. */
  ask: ApprovalAsk | null;
  /** The answer this message carries to an ask, which the feed folds into
   *  that ask's card. Null on everything else. */
  answers: AskReply | null;
  raw: Record<string, unknown>;
  /** The message as the hub sent it, before any of the above was read off it,
   *  for "View raw message". */
  wire?: Record<string, unknown>;
}

export interface Reacts {
  wireId: string;
  messageId: string | null;
  emoji: string;
  on: boolean;
}

/** A live frame's reaction, or null when it isn't one. */
function reactsOf(header: Record<string, unknown>, parents: unknown, raw: Record<string, unknown>): Reacts | null {
  const reaction = raw.reaction as Record<string, unknown> | undefined;
  const parent = Array.isArray(parents) && typeof parents[0] === "string" ? parents[0] : raw.reacts;
  if (header.subkind !== "reaction" && typeof raw.reacts !== "string") return null;
  if (typeof parent !== "string" || !reaction || typeof reaction.emoji !== "string") return null;
  return {
    wireId: parent,
    messageId: typeof reaction.message === "string" ? reaction.message : null,
    emoji: reaction.emoji,
    on: reaction.on !== false,
  };
}

/** The reactions a read carries, keeping only well-formed ones. */
function reactionsOf(value: unknown): MessageReactions[] {
  if (!Array.isArray(value)) return [];
  return value.filter(
    (r): r is MessageReactions =>
      !!r && typeof r.emoji === "string" && Array.isArray(r.by) && r.by.every((h: unknown) => typeof h === "string"),
  );
}

/**
 * `reactions` with `who`'s `emoji` put on or taken off: a new emoji goes last,
 * and one nobody has on any more goes.
 */
export function withReaction(reactions: MessageReactions[], emoji: string, who: string, on: boolean): MessageReactions[] {
  const found = reactions.find((r) => r.emoji === emoji);
  if (on) {
    if (!found) return [...reactions, { emoji, by: [who] }];
    if (found.by.includes(who)) return reactions;
    return reactions.map((r) => (r === found ? { ...r, by: [...r.by, who] } : r));
  }
  if (!found?.by.includes(who)) return reactions;
  return reactions
    .map((r) => (r === found ? { ...r, by: r.by.filter((h) => h !== who) } : r))
    .filter((r) => r.by.length > 0);
}

export const CHAT_TYPES = new Set(["broadcast", "direct", "announce", "delegate"]);

const messageType = (msg: Record<string, unknown>): string =>
  frameType((msg.message_type as string) || (msg.type as string) || "unknown");

/**
 * The envelope a wire message carries, unwrapped.
 *
 * Chat messages carry a plain string in `content` (returned as `{text}` — the
 * shape the chat branches read); coordination events carry a JSON blob, as a
 * string or already an object. Nothing to unwrap means the message itself is
 * the payload (route-level events carry their fields flat), and an unparseable
 * blob falls back the same way rather than throwing — a reader never fails
 * because one frame was malformed.
 */
export function unwrapContent(msg: Record<string, unknown>): Record<string, unknown> {
  const mtype = messageType(msg);
  try {
    if (typeof msg.content === "string") {
      if (CHAT_TYPES.has(mtype)) return { text: msg.content };
      return JSON.parse(msg.content) as Record<string, unknown>;
    }
    if (msg.content) return msg.content as Record<string, unknown>;
    return msg;
  } catch {
    return CHAT_TYPES.has(mtype) ? { text: msg.content } : msg;
  }
}

export function parseEvent(msg: Record<string, unknown>): Event {
  let mtype = messageType(msg);
  const sender = (msg.sender_handle as string) || (msg.updated_by as string) || "?";
  const recipient = (msg.recipient_handle as string) || null;
  const created = (msg.created_at as string) || new Date().toISOString();
  const time = created.slice(11, 19);

  let content = "";
  let raw = unwrapContent(msg);
  let thread: string | null = null;
  let pingSender: string | null = null;

  switch (mtype) {
    case "broadcast":
    case "direct":
    case "announce":
    case "delegate":
      content = (raw.text as string) || (msg.content as string) || "";
      break;
    case "coordination_join": {
      const handle = (raw.handle as string) || sender;
      const intent = raw.intent as string;
      content = `${handle} joined${intent ? `: ${intent}` : ""}`;
      break;
    }
    case "coordination_leave": {
      // Raised on the bus alone (routes/sessions.py), with the handle beside
      // the system sender.
      const handle = (msg.agent_handle as string) || sender;
      raw = { ...raw, handle };
      content = `${handle} left`;
      break;
    }
    case "coordination_start":
      content = `Episode started with ${raw.agent_count || "?"} agents`;
      break;
    case "coordination_tick": {
      // Ticks wrap their fields under .payload
      const tick = (raw.payload as Record<string, unknown>) || raw;
      const round = tick.round ?? "?";
      const action = tick.action ?? "tick";
      const participant = tick.participant_id ?? "?";
      content = `Round ${round}: ${participant} → ${action}`;
      if (tick.current_offer) content += ` ${JSON.stringify(tick.current_offer)}`;
      break;
    }
    case "coordination_consensus": {
      const broken = raw.broken === true;
      const assignments = raw.assignments as Record<string, string>;
      const tasks = Array.isArray(raw.tasks) ? (raw.tasks as string[]) : [];
      content = "";
      if (assignments) content += Object.entries(assignments).map(([k, v]) => `${k}=${v}`).join(", ");
      // Consensus isn't the end; it compiles into work the room can pick up.
      if (!broken && tasks.length) {
        content += ` · compiled → ${tasks.length} ${tasks.length === 1 ? "row" : "rows"}`;
      }
      break;
    }
    case "memory_changed": {
      const key = (raw.key || msg.key) as string;
      const version = (raw.version || msg.version) as number;
      const by = (raw.updated_by || msg.updated_by) as string;
      content = `${key} v${version} by ${by}`;
      break;
    }
    case "envelope_exchange": {
      // A ping rides the exchange kind like everything else, so it has to be
      // recognized before the prose unwrap below — which would otherwise turn
      // it into an empty chat row from `system`, the one shape a thread exists
      // to keep out of the room.
      const ping = pingOf(raw);
      if (ping) {
        thread = ping.episode;
        pingSender = ping.sender;
        mtype = PING_TYPE;
        // The thread message it is about, so the channel can quote its first line.
        raw = { ...raw, pingMessage: ping.message };
        break;
      }
      // A board event — a task filed, claimed, handed back, resolved — rides the
      // same exchange kind, named before the prose unwrap for the same reason a
      // ping is: it is a notice about the board, not a chat row. `thread` holds
      // the task's own thread to open.
      const notice = noticeOf(raw);
      if (notice) {
        thread = notice.episode;
        content = notice.title ?? notice.key;
        mtype = NOTICE_TYPE;
        raw = {
          ...raw,
          taskKey: notice.key,
          by: notice.by,
          kind: notice.kind,
          subkind: notice.subkind,
          for: notice.assignee,
          speakers: notice.speakers,
          released: notice.released,
          change: notice.change,
          ref: notice.ref,
          url: notice.url,
          who: notice.who,
        };
        break;
      }
      // The live SSE stream wraps human/agent messages as an exchange message
      // envelope, while the REST snapshot (loaded on mount/refresh) delivers the
      // same message as a plain "broadcast". Unwrap the prose and normalize to
      // the chat shape so the live feed matches a refresh instead of silently
      // dropping the message.
      content = (raw.content as string) || "";
      mtype = recipient ? "direct" : "broadcast";
      break;
    }
    case "envelope_commit": {
      // Unwrap the commit message envelope into the coordination_consensus shape
      // the channel notice row and the message inspector both read.
      const envelope = envelopeOf(raw) ?? {};
      const header = (envelope.header as Record<string, unknown> | undefined) ?? {};
      const payload = (envelope.payload as Record<string, unknown> | undefined) ?? {};
      const data = (payload.data as Record<string, unknown> | undefined) ?? {};
      const message = header.message as Record<string, unknown> | undefined;
      content = (raw.content as string) || "";
      raw = {
        ...raw,
        // `resolved` is how a conductor run ends well, as `converged` is a
        // negotiation's; only `rejected` is the one that came to nothing.
        broken: header.subkind === "rejected",
        outcome: header.subkind,
        protocol: data.protocol,
        steps: data.steps,
        assignments: data.assignments,
        episode: message?.episode,
        // A conductor run's close line, for the channel's line about how the
        // run ended.
        conductor: data.conductor,
      };
      mtype = "coordination_consensus";
      break;
    }
    case "envelope_knowledge": {
      // A memory push (e.g. a compiled task landing in the room) rides as
      // a "knowledge" message envelope. Recognized as its own system notice rather
      // than falling to the unhandled-type fallback.
      const envelope = envelopeOf(raw) ?? {};
      const payload = (envelope.payload as Record<string, unknown> | undefined) ?? {};
      const data = (payload.data as Record<string, unknown> | undefined) ?? {};
      content = (raw.content as string) || `${(data.key as string) ?? "memory"} updated`;
      raw = {
        ...raw,
        key: data.key,
        updated_by: data.updated_by,
        version: data.version,
        // A save names the version it was made over; none means the memory
        // didn't exist before it (a deleted key counts its versions on).
        created: "base_version" in data && data.base_version === null,
        body: typeof data.content === "string" ? data.content : "",
      };
      break;
    }
    default:
      // A message type nothing above handles would otherwise vanish from the
      // channel view without a trace (as an unhandled exchange once did). Surface it
      // loudly so an unsupported/renamed type can't fail silently again.
      console.warn(
        `[mycelium] EventStream: unhandled message_type "${mtype}" — ` +
          "rendered as a raw fallback and likely hidden from the channel view",
        msg,
      );
      content = (msg.content as string) || JSON.stringify(msg).slice(0, 100);
  }

  const episode =
    (msg.episode as string) ||
    ((raw.header as Record<string, unknown> | undefined)?.message as
      | Record<string, unknown>
      | undefined)?.episode as string ||
    null;

  // An amendment names the message it revises: over SSE that's the message's
  // subkind + parents, on the REST snapshot the backend has already folded it and
  // only the `edited_at` stamp survives.
  const envelopeHeader = (envelopeOf(raw)?.header ?? {}) as Record<string, unknown>;
  const parents = (envelopeHeader.message as Record<string, unknown> | undefined)?.parents;
  const amends =
    envelopeHeader.subkind === "amend" && Array.isArray(parents) && typeof parents[0] === "string"
      ? (parents[0] as string)
      : typeof msg.amends === "string"
        ? msg.amends
        : null;

  return {
    id: `${Date.now()}-${Math.random()}`,
    messageId:
      typeof msg.read_id === "string" ? msg.read_id : typeof msg.id === "string" ? msg.id : null,
    wireId: typeof msg.read_id === "string" && typeof msg.id === "string" ? msg.id : null,
    type: mtype,
    content,
    sender,
    recipient,
    time,
    at: created,
    episode,
    amends,
    amendsRead: amends !== null && typeof msg.amends_read_id === "string" ? msg.amends_read_id : null,
    edited: typeof msg.edited_at === "string",
    reactions: reactionsOf(msg.reactions),
    reacts: reactsOf(envelopeHeader, parents, { ...msg, ...raw }),
    thread,
    pingSenders: pingSender ? [pingSender] : [],
    conductor: CHAT_TYPES.has(mtype)
      ? conductorLineOf({ content: msg.content, metadata: msg.metadata })
      : null,
    ask: CHAT_TYPES.has(mtype) ? askOf({ content: msg.content, metadata: msg.metadata }) : null,
    answers: CHAT_TYPES.has(mtype) ? answerOf({ content: msg.content, metadata: msg.metadata }) : null,
    raw,
    wire: msg,
  };
}
