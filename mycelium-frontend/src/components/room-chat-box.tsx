// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { GrowTextarea } from "@/components/ui/grow-textarea";
import {
  ApiError,
  createEngine,
  createMemories,
  launchRunnerAgent,
  type EngineKind,
  type Runner,
} from "@/lib/api";
import { signFor } from "@/lib/device-key";
import { CandidateList, Signature, type Candidate, type Slot } from "@/components/composer-hints";
import { SendPlaneIcon } from "@/components/send-plane-icon";
import {
  useMentionGroups,
  useRoomMemories,
  useRoomProtocols,
  useRoomRevalidate,
  useRoomRoster,
  useRoomSkills,
} from "@/lib/room-data";
import {
  BigSendWarning,
  GroupMentionCard,
  WAKE_WARN_AT,
  silenceGroups,
  type BigSend,
} from "@/components/group-mention-card";
import type { MentionGroupMember } from "@/lib/api";
import { useKeyAction } from "@/components/keymap-provider";
import { useCurrentUser } from "@/components/current-user";
import { useClientSetting } from "@/lib/client-settings";
import { carriesLink, droppedLink, insertLink } from "@/lib/dropped-link";
import { Kbd, KbdChord } from "@/components/ui/kbd";
import { IntentDialog } from "@/components/intent-dialog";
import { NewMemoryDialog } from "@/components/new-memory-dialog";
import { AddMemberDialog, ENGINE_KINDS } from "@/components/add-member-dialog";
import { expandPath, handleValid, normHandle, tildePath } from "@/components/launch-agent-dialog";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import {
  INTERRUPT_MENTION_SIGIL,
  heldSigil,
  pickedSigil,
  withSigil,
  MENTION_GROUPS,
  MENTION_SIGIL,
  NOT_INTERRUPTIBLE,
  SILENT_MENTION_SIGIL,
  isMentionGroup,
  mentionMode,
  type MentionGroupName,
  parseInterruptMentions,
  parseMentions,
  parseSilentMentions,
} from "@/lib/mentions";
import { SENT_TO_WORKING_MS, SentToWorking } from "@/components/messages/mention-wakes";
import { RECENT_MENTIONS_CHANGED, readRecentMentions, recordMentions } from "@/lib/recent-mentions";
import { composerMentions, type ComposerMentionKind } from "@/lib/composer-mentions";
import { MentionLayer } from "@/components/mention-layer";
import { ghostOf } from "@/lib/composer-ghost";
import { mentionRank, nameOf, useNames } from "@/lib/people";
import { draftKey, loadDraft, loadSent, rememberSent, saveDraft } from "@/lib/drafts";
import { sendPending } from "@/lib/pending-messages";
import { Clock, FileText, ListTodo, Paperclip, Plus, UserPlus, X } from "lucide-react";
import { NewScheduleDialog } from "@/components/schedules/new-schedule-dialog";
import type { View } from "@/lib/room-dock";
import { PendingAttachments, usePendingUploads } from "@/components/uploads/composer-attachments";
import { acceptAttribute, pastedTextFile } from "@/lib/uploads";
import { MicToggle } from "@/components/voice/mic-toggle";
import { useVoiceInput } from "@/components/voice/use-voice-input";
import { appendHeard } from "@/lib/voice";
import { parseCapture } from "@/lib/board/capture";
import { fileCapture } from "@/lib/board/file-capture";
import {
  COMPOSER_COMMANDS,
  argValue,
  matchChoices,
  memoryKeyChoices,
  missingArg,
  parseCommand,
  parseSummon,
  SCHEDULE_TIMINGS,
  scheduleDraft,
  type ScheduleDraft,
  type ParsedSummon,
  type Choice,
  type ChoiceSource,
  type ParsedCommand,
} from "@/lib/composer-commands";
import {
  JOB_STATUS_LABEL,
  hostMissing,
  hostOf,
  launchable,
  runnerName,
  startHelp,
  startReport,
  startsInHerdr,
  useRunnerJob,
  useRunners,
} from "@/lib/runners";
import { terminalLink, useIsDesktop } from "@/lib/desktop";
import { STANDARD_FOLDERS, keyProblem, threadKey } from "@/lib/memory-location";
import { agentLabel } from "@/lib/agent-label";
import {
  closedShortcode,
  emojiNow,
  loadEmoji,
  readRecentEmoji,
  recordEmoji,
  searchEmoji,
  shortcodeAt,
  withEmoji,
  type EmojiTable,
} from "@/lib/emoji";
import { COMPOSER_INSERT_EVENT, appendToDraft, type ComposerInsert } from "@/lib/message-actions";
import { cn } from "@/lib/utils";
import { isMacPlatform } from "@/lib/keymap";
import {
  applyQuoteEdit,
  backspaceInQuote,
  isQuoteChord,
  newlineInQuote,
  quoteMarkerAt,
  quotePaste,
  toggleQuote,
} from "@/lib/composer-quotes";

interface Props {
  roomName: string;
  /** Fired once the hub has a sent message, so the parent can re-read its conversation. */
  onSent?: () => void;
  className?: string;
  /**
   * The thread this composer writes into. Without one it writes to the room —
   * the same composer either way, since a thread is a tag over the room's own
   * channel and not a second place to type.
   */
  episode?: string | null;
  /** What to call that thread in the placeholder, e.g. a task's title. */
  threadLabel?: string | null;
  /** Opens a memory by key, e.g. the one the + or `/memory` just wrote. */
  onOpenMemory?: (key: string) => void;
  /** Opens one of the room's views, e.g. Schedules after `/schedule` saves one. */
  onOpenView?: (view: View) => void;
  /** Set inside a column of content (a task's Discussion) rather than at the
   *  foot of a pane: no rule above it and no inset of its own, so its box lines
   *  up with the text above it. */
  inline?: boolean;
  /** Takes what a channel message's Reply and Quote add (`lib/message-actions.ts`).
   *  Only the channel's own composer does, so one click writes into one box. A
   *  thread's composer takes its own thread's without asking. */
  receivesInserts?: boolean;
}

/** What the composer says once a schedule is saved; it links to the Schedules tab. */
const SCHEDULED = "Scheduled.";

/** The composer's text box metrics, shared by the textarea and the layer that
 *  colors its mentions, which must lay the text out identically. */
const COMPOSER_TEXT = "px-4 pb-2 pt-3.5 text-body font-[430] leading-relaxed";

/** How tall the composer grows before its text scrolls. */
const COMPOSER_MAX_ROWS = 10;

/** The hint row under the composer: what each typed sigil does. The sigils
 *  are drawn as keycaps, since they're what you type. */
const COMPOSER_SIGILS = [
  ["@", "mention"],
  ["@~", "silent"],
  ["@!", "interrupt"],
  ["[[", "memory"],
  ["/", "command"],
  [":", "emoji"],
] as const;

/** What the composer's + adds. Files ride on the message, so they're offered
 *  in a thread too; the rest add to the room, so only its own composer has them. */
const ADD_ITEMS = [
  { kind: "files", label: "Files…", about: "attach to this message", icon: Paperclip },
  { kind: "task", label: "Task or flow…", about: "work for someone to pick up", icon: ListTodo },
  { kind: "memory", label: "Memory…", about: "something the room should keep", icon: FileText },
  { kind: "schedule", label: "Schedule…", about: "wake an agent on a timer", icon: Clock },
  { kind: "member", label: "Agent…", about: "bring an agent or a person in", icon: UserPlus },
] as const;

// Four sigils, four vocabularies, one composer:
//   @   → agents        → inserts `@handle`
//   [[  → memories      → inserts `[[key]]` (resolves to myc://, clickable in chat)
//   /   → skills        → inserts `/name`
//   :   → emoji         → inserts the emoji itself (🎉 for `:tada`), per `lib/emoji.ts`
// Each detects an in-flight token by the cursor's prefix, offers a candidate
// popover, and inserts on select — the same machinery the `@` mention always had.
// A command's argument with a known set of values (`arg`) completes the same way.
// A conductor summon's flow name (`flow`) completes the same way again.
type TriggerKind = "agent" | "memory" | "skill" | "emoji" | "arg" | "flow";

interface Trigger {
  kind: TriggerKind;
  /** Index where the sigil begins (`@`, `[[`, `/` or `:`) — the start of the replaced span. */
  start: number;
  /** The end of the replaced span: the cursor, or past it to the end of the
   *  word the cursor is in (`wholeToken`). */
  end: number;
  query: string;
  /** The sigil an agent trigger was typed with: `@`, `@~` (named silently) or
   *  `@!` (interrupts it), per `lib/mentions.ts`. The pick keeps it. */
  sigil?: string;
}


/** Detect an in-flight trigger from the cursor's prefix. Order matters: `[[`
 *  is checked before `/` and `@` since a memory key can itself contain slashes. */
function detectTrigger(prefix: string, cursor: number): Trigger | null {
  const mem = prefix.match(/\[\[([^\]\n]*)$/);
  if (mem) {
    return { kind: "memory", start: cursor - mem[1].length - 2, end: cursor, query: mem[1] };
  }
  const agent = prefix.match(/(?:^|\s)(@[~!]?)([a-z0-9._-]*)$/i);
  if (agent) {
    const [, sigil, query] = agent;
    const start = cursor - query.length - sigil.length;
    return { kind: "agent", start, end: cursor, query: query.toLowerCase(), sigil };
  }
  const skill = prefix.match(/(?:^|\s)\/([a-z0-9._-]*)$/i);
  if (skill) {
    return { kind: "skill", start: cursor - skill[1].length - 1, end: cursor, query: skill[1].toLowerCase() };
  }
  // Last: a `:` only starts one after whitespace and outside code (`lib/emoji.ts`).
  const emoji = shortcodeAt(prefix);
  if (emoji) return { kind: "emoji", start: emoji.start, end: cursor, query: emoji.query };
  return null;
}

function memoryKey(m: { key: string }): string {
  return m.key;
}

// Commands are the one kind of `/` that runs rather than inserts a reference,
// and only as the first word of the message: `/task fix it` files a task, while
// a `/name` anywhere else is a skill for an agent to read. They are listed
// ahead of the room's skills, and a skill with the same name is still reachable
// by picking it from the list. What each takes is `lib/composer-commands.ts`.

/** The trigger at `cursor` in `text`: a command argument's values or a summon's
 *  flow first, then the sigils. `conductors` are the handles a summon can start with. */
function triggerAt(text: string, cursor: number, conductors: readonly string[]): Trigger | null {
  const summon = parseSummon(text, cursor, conductors, []);
  if (summon?.active === "flow" && summon.word) {
    const { start, end, value } = summon.word;
    return { kind: "flow", start, end, query: value.slice(0, cursor - start) };
  }
  const parsed = parseCommand(text, cursor);
  if (parsed && parsed.active !== null && parsed.word) {
    const arg = parsed.command.args[parsed.active];
    const { start, end, value } = parsed.word;
    if (arg.choices) return { kind: "arg", start, end, query: value.slice(0, cursor - start) };
    // A new handle is a name being made up, not a member to mention.
    if (arg.names) return null;
  }
  const found = detectTrigger(text.slice(0, cursor), cursor);
  return found && wholeToken(found, text);
}

/** What still belongs to a trigger's word after the cursor, by kind. A handle
 *  has the mention parser's characters (`lib/mentions.ts`). A skill name can
 *  hold a dot but never ends on one, so a sentence's full stop stays put. */
const TOKEN_TAIL: Partial<Record<TriggerKind, RegExp>> = {
  agent: /^[\w-]+/,
  skill: /^[a-z0-9._-]*[a-z0-9_-]/i,
  memory: /^[^\]\n]*\]\]/,
};

/** Widen a trigger to the whole word the cursor is in. Going back into
 *  `@mycelium-chat-buddy` to type `!` after the `@` puts the cursor before the
 *  handle: the list filters by all of it and a pick replaces all of it, rather
 *  than completing from the cursor and leaving the old handle behind it. */
function wholeToken(trigger: Trigger, text: string): Trigger {
  const tail = TOKEN_TAIL[trigger.kind]?.exec(text.slice(trigger.end))?.[0];
  if (!tail) return trigger;
  const rest = trigger.kind === "memory" ? tail.slice(0, -2) : tail.toLowerCase();
  return { ...trigger, end: trigger.end + tail.length, query: trigger.query + rest };
}

/** Which row a new list opens on. An optional argument not yet started opens
 *  on none, so Enter still sends what's there; ↓ or Tab picks from it. */
function openingHighlight(text: string, cursor: number, trigger: Trigger | null): number {
  if (trigger?.kind !== "arg" || trigger.query !== "") return 0;
  const parsed = parseCommand(text, cursor);
  const arg = parsed?.active != null ? parsed.command.args[parsed.active] : undefined;
  return arg?.optional ? -1 : 0;
}

/** The machine an `/agent` starts on: the one named, else the first of yours that can start the harness. */
function pickMachine(machines: Runner[], named: string, harness: string): Runner | undefined {
  if (named) {
    const n = named.toLowerCase();
    return machines.find((r) => r.id.toLowerCase() === n || r.label.toLowerCase() === n);
  }
  const h = harness.toLowerCase();
  return (
    machines.find((r) => launchable(r).some((f) => f.id === h || f.name.toLowerCase() === h)) ??
    machines.find((r) => r.herdr) ??
    machines[0]
  );
}

/** An agent a `/agent` asked a machine to start, followed until it has. */
interface Launch {
  runner: string;
  job: string;
  handle: string;
  /** The machine's name and the agent CLI's, as a failure says them. */
  machine: string;
  cli: string;
  /** Whether it starts in herdr, whose terminal the app can open. */
  herdr: boolean;
}

export function RoomChatBox({
  roomName,
  onSent,
  className,
  episode = null,
  threadLabel = null,
  onOpenMemory,
  onOpenView,
  inline = false,
  receivesInserts = false,
}: Props) {
  const [content, setContent] = useState("");
  // Stepping back through what you've sent here: which one is in the box, and
  // what was typed before the first Up, put back by Down past the newest.
  const [recall, setRecall] = useState<{ index: number; draft: string } | null>(null);
  // What's typed is kept per room (and per thread) until it's sent, so moving
  // to another room and back finds it where it was. Read after mount, since the
  // server render has no browser storage; `draftFor` says whose text `content`
  // is, so a switch never writes one room's text under another's key.
  const key = draftKey(roomName, episode);
  const [draftFor, setDraftFor] = useState<string | null>(null);
  useEffect(() => {
    if (draftFor === key) saveDraft(key, content);
  }, [content, key, draftFor]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setContent(loadDraft(key));
    setDraftFor(key);
  }, [key]);
  // A human message is sent as the acting-as principal — the single source of
  // "who am I" (the account menu), not a per-composer handle. Anonymous falls
  // back to "user" so the room still has a sender to attribute the message to.
  const { principal } = useCurrentUser();
  const [sendKey] = useClientSetting("general.send");
  const [longPaste] = useClientSetting("general.long-paste");
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // A send that would wake many agents, held until the writer says how. It
  // stands only for the text it was asked about, so editing takes it back.
  const [asked, setBigSend] = useState<(BigSend & { text: string }) | null>(null);
  const bigSend = asked && asked.text === content ? asked : null;
  const [trigger, setTrigger] = useState<Trigger | null>(null);
  const [highlight, setHighlight] = useState(0);
  // The sigil a held modifier would make Enter write in the `@` list.
  const [held, setHeld] = useState<string | null>(null);
  // A schedule being made, as `/schedule` or the + filled it in, while its dialog is open.
  const [scheduling, setScheduling] = useState<ScheduleDraft | null>(null);
  const [starting, setStarting] = useState(false);
  // What the + offers, and the title a `/memory` opened the memory dialog with.
  const [adding, setAdding] = useState(false);
  const [memoryTitle, setMemoryTitle] = useState<string | null>(null);
  const [memoryFolder, setMemoryFolder] = useState("context");
  const [addingMember, setAddingMember] = useState(false);
  const inputRef = useRef<HTMLTextAreaElement | null>(null);
  const [scrolls, setScrolls] = useState(false);
  // Where the cursor is, so a command being typed knows which argument it is on.
  const [cursor, setCursor] = useState(0);
  // Counts what a message's Reply, Quote or Ask has added to the draft.
  const [inserted, setInserted] = useState(0);
  const parsed = useMemo(() => parseCommand(content, cursor), [content, cursor]);
  // A message's Reply or Quote adds to the end of the draft, and the cursor
  // goes to the end, after it, once the box has drawn it. A message in a
  // thread goes to that thread's composer; one in the channel, to the room's.
  // A thread open in two places goes to the composer in the one clicked in.
  useEffect(() => {
    if (!receivesInserts && !episode) return;
    const onInsert = (e: Event) => {
      const { room, text, episode: thread = null, from } = (e as CustomEvent<ComposerInsert>).detail;
      if (room !== roomName || thread !== episode) return;
      const pane = episode ? inputRef.current?.closest("[data-thread]") : null;
      if (from && pane && !pane.contains(from)) return;
      setContent((draft) => appendToDraft(draft, text));
      requestAnimationFrame(() => {
        const el = inputRef.current;
        if (!el) return;
        el.focus();
        el.setSelectionRange(el.value.length, el.value.length);
        setCursor(el.value.length);
        setInserted((n) => n + 1);
      });
    };
    window.addEventListener(COMPOSER_INSERT_EVENT, onInsert);
    return () => window.removeEventListener(COMPOSER_INSERT_EVENT, onInsert);
  }, [receivesInserts, roomName, episode]);
  // What a command that ran says afterwards (an engine added), and an agent
  // being started on a machine, followed until it is in the room.
  const [notice, setNotice] = useState<string | null>(null);
  // The memory a notice is about, so it can offer to open it.
  const [noticeKey, setNoticeKey] = useState<string | null>(null);
  const [launch, setLaunch] = useState<Launch | null>(null);
  const dismissLaunch = useCallback(() => setLaunch(null), []);
  // A plain `@` just went to members mid-turn; said once, briefly.
  const [toWorking, setToWorking] = useState<{ messageId: string; handles: string[] } | null>(null);
  const dismissToWorking = useCallback(() => setToWorking(null), []);
  useEffect(() => {
    if (!toWorking) return;
    const t = setTimeout(dismissToWorking, SENT_TO_WORKING_MS);
    return () => clearTimeout(t);
  }, [toWorking, dismissToWorking]);
  // Files the next message carries: picked, dropped on the box or pasted.
  const attachments = usePendingUploads(roomName, principal.trim() || "user");
  const fileInput = useRef<HTMLInputElement | null>(null);
  const [dragging, setDragging] = useState(false);
  // A long paste that went in as a file. Its Undo shows while the file is
  // still attached, so removing the file or sending the message ends it too.
  const [pastedAs, setPasted] = useState<{ id: string; text: string } | null>(null);
  const pasted = pastedAs && attachments.items.some((p) => p.id === pastedAs.id) ? pastedAs : null;
  // The mic: on until it's turned off, adding what's said to the draft.
  const mic = useVoiceInput(
    useCallback((text: string) => setContent((draft) => appendHeard(draft, text)), []),
    setError,
  );
  const revalidateRoom = useRoomRevalidate(roomName);
  // Your machines are read only while an `/agent` is being typed.
  const { connected: machines, loading: machinesLoading } = useRunners({
    enabled: parsed?.command.name === "agent",
  });

  // `@` reaches everyone in the room, off the same roster the Members rail
  // renders; `[[` reads the room's memory keys and `/` its skills. All three
  // are shared reads — opening a room fetches each of them once, however many
  // panels are looking.
  const { agents, people, others, presence } = useRoomRoster(roomName);
  const { memories } = useRoomMemories(roomName);
  const memoryKeys = useMemo(() => memories.map(memoryKey), [memories]);
  const { skills } = useRoomSkills(roomName);

  // A message that starts by mentioning a conductor is a summon, with a
  // grammar of its own. The room's flows are read only once one is started.
  const conductors = useMemo(
    () => agents.filter((a) => a.adapter === "engine" && a.kind === "conductor").map((a) => a.handle.toLowerCase()),
    [agents],
  );
  // An insert ending in `@` (a selection's Ask) opens the member list, as
  // typing the `@` would. Each insert is looked at once.
  const triggeredInsert = useRef(0);
  useEffect(() => {
    if (!inserted || inserted === triggeredInsert.current) return;
    triggeredInsert.current = inserted;
    const el = inputRef.current;
    if (el) setTrigger(triggerAt(el.value, el.value.length, conductors));
  }, [inserted, conductors]);
  const summoning = parseSummon(content, content.length, conductors, []) !== null;
  const { protocols } = useRoomProtocols(summoning ? roomName : "");
  const summon = useMemo(
    () => parseSummon(content, cursor, conductors, protocols),
    [content, cursor, conductors, protocols],
  );

  // The composer is a keybind target. Focus lands on the next frame because the
  // same keypress may be switching the channel pane back into view, and a
  // hidden textarea can't take focus.
  useKeyAction("focus.chat", () => {
    requestAnimationFrame(() => inputRef.current?.focus());
  });

  // Every message box on screen hears the mic's key, so only one acts: the box
  // you're in, or the room's own box when you aren't in any.
  const rootRef = useRef<HTMLDivElement | null>(null);
  useKeyAction(
    "composer.mic",
    () => {
      const active = document.activeElement;
      const inThisBox = Boolean(active && rootRef.current?.contains(active));
      const inAnyBox = Boolean(active?.closest("[data-tour='composer']"));
      if (inThisBox || (!inAnyBox && !episode)) void mic.toggle();
    },
    { enabled: mic.available },
  );

  // `:` names come from a list loaded the first time one is typed.
  const [emojiTable, setEmojiTable] = useState<EmojiTable | null>(emojiNow);
  const wantsEmoji = emojiTable === null && content.includes(":");
  const emojiStart = trigger?.kind === "emoji" ? trigger.start : -1;
  useEffect(() => {
    // A failed load leaves `:` plain for now; the next shortcode started tries again.
    if (wantsEmoji) loadEmoji().then(setEmojiTable, () => {});
  }, [wantsEmoji, emojiStart]);
  const [recentEmoji, setRecentEmoji] = useState<string[]>([]);
  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect -- browser storage, read after mount
    setRecentEmoji(readRecentEmoji());
  }, []);
  const usedEmoji = useCallback((emoji: string) => {
    recordEmoji(emoji);
    setRecentEmoji(readRecentEmoji());
  }, []);

  const handleChange = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    // Editing a recalled message makes it yours to send; Up starts from the newest again.
    setRecall(null);
    let next = e.target.value;
    let at = e.target.selectionStart ?? next.length;
    // A space (or a new line) typed after a whole `:name:` turns it into its emoji.
    const typed = next.length === content.length + 1 ? next[at - 1] : "";
    const closed = emojiTable && /\s/.test(typed) ? closedShortcode(next.slice(0, at - 1), emojiTable) : null;
    if (closed) {
      const before = next.slice(0, closed.start) + closed.emoji;
      next = before + next.slice(at - 1);
      at = before.length + 1;
      usedEmoji(closed.emoji);
      requestAnimationFrame(() => {
        const node = inputRef.current;
        if (node && node.value === next) node.setSelectionRange(at, at);
      });
    }
    setContent(next);
    setCursor(at);
    const found = triggerAt(next, at, conductors);
    setTrigger(found);
    if (found) setHighlight(openingHighlight(next, at, found));
    setError(null);
    setNotice(null);
  };

  // The values an argument can take, as they stand now.
  const choicesFor = useCallback(
    (source: ChoiceSource, p: ParsedCommand): Choice[] => {
      switch (source) {
        case "engine":
          return ENGINE_KINDS.map((e) => ({ value: e.kind, about: e.blurb }));
        case "memory-key":
          return memoryKeyChoices(memoryKeys, STANDARD_FOLDERS, p.word?.value ?? "");
        case "machine":
          return machines.map((r) => ({
            value: r.id,
            about: [r.label !== r.id ? r.label : "", hostOf(r).name].filter(Boolean).join(" · "),
          }));
        case "harness": {
          const named = argValue(p, "machine");
          const pool = named ? machines.filter((r) => r === pickMachine(machines, named, "")) : machines;
          const seen = new Map<string, Choice>();
          for (const r of pool) {
            for (const f of launchable(r)) {
              if (!seen.has(f.id)) {
                // A CLI's version often says its own name again: "2.1.2 (Claude Code)".
                const version = f.version ? ` ${f.version.replace(/\s*\([^)]*\)\s*$/, "")}` : "";
                seen.set(f.id, { value: f.id, about: `${f.name}${version} on ${runnerName(r)}` });
              }
            }
          }
          return [...seen.values()];
        }
        case "folder": {
          const r = pickMachine(machines, argValue(p, "machine"), argValue(p, "harness"));
          return (r?.roots ?? []).map((root) => ({ value: tildePath(root), about: runnerName(r) }));
        }
        case "agent":
          // The agents a schedule can wake: the room's members, not its engines.
          return agents
            .filter((a) => a.adapter !== "engine")
            .map((a) => ({ value: `@${a.handle}`, about: agentLabel(a) }));
        case "timing":
          return [...SCHEDULE_TIMINGS];
      }
    },
    [agents, machines, memoryKeys],
  );

  // Agents first, then people — the roster's order, labeled for the popover.
  // A person who gave a name is found by it and shown by it.
  const names = useNames();
  // Who you mentioned last, newest first among equally good matches.
  const [recent, setRecent] = useState(() => readRecentMentions(roomName));
  useEffect(() => {
    const read = () => setRecent(readRecentMentions(roomName));
    read();
    window.addEventListener(RECENT_MENTIONS_CHANGED, read);
    return () => window.removeEventListener(RECENT_MENTIONS_CHANGED, read);
  }, [roomName]);
  const mentionRoster = useMemo(
    () => [
      ...agents.map((a) => ({
        handle: a.handle,
        name: undefined as string | undefined,
        secondary: agentLabel(a),
        tertiary: a.description as string | undefined,
        engine: a.adapter === "engine",
        // Mid-turn, so a plain `@` reaches it only when its turn ends.
        working: presence.get(a.handle.toLowerCase())?.status === "working",
      })),
      ...people.map((p) => ({
        handle: p.handle,
        name: nameOf(names, p.handle),
        secondary: p.you ? "you" : "person",
        tertiary: undefined as string | undefined,
        engine: false,
        working: false,
      })),
      // Present or holding a task, but neither a person nor an agent here:
      // still someone a message can reach.
      ...others.map((o) => ({
        handle: o.handle,
        name: undefined as string | undefined,
        secondary: o.present ? "here" : "holds a task",
        tertiary: undefined as string | undefined,
        engine: false,
        working: false,
      })),
    ],
    [agents, people, others, names, presence],
  );

  // The mentions being typed, each colored by whether it reaches a member: the
  // same roster the `@` popover offers.
  const memberHandles = useMemo(
    () => new Set([...mentionRoster.map((m) => m.handle.toLowerCase()), ...MENTION_GROUPS]),
    [mentionRoster],
  );
  const typedMentions = useMemo(() => composerMentions(content, memberHandles), [content, memberHandles]);

  // Who `@here` and `@all` reach, asked of the hub once an `@` is being typed
  // or a group is in the text: the answer delivery uses, so what the card and
  // the warning say is who gets woken.
  const typedGroups = useMemo(
    () => typedMentions.filter((m) => m.resolved && isMentionGroup(m.handle)),
    [typedMentions],
  );
  const { groups } = useMentionGroups(
    roomName,
    episode,
    principal.trim() || "user",
    trigger?.kind === "agent" || typedGroups.length > 0,
  );
  const mentionLayer = useRef<HTMLDivElement>(null);
  // Kept at the textarea's scroll on every change too, not only on a scroll:
  // the layer appears with the first mention, wherever the text is scrolled.
  useLayoutEffect(() => {
    if (mentionLayer.current && inputRef.current) mentionLayer.current.scrollTop = inputRef.current.scrollTop;
  });

  const candidates = useMemo<Candidate[]>(() => {
    if (trigger === null) return [];
    if (trigger.kind === "flow") {
      const all = protocols.map((p) => ({ value: p.name, about: p.description }));
      if (all.some((c) => c.value === summon?.flow?.value.toLowerCase())) return [];
      return matchChoices(all, trigger.query)
        .slice(0, 8)
        .map((c) => {
          const roles = protocols.find((p) => p.name === c.value)?.roles ?? [];
          return {
            id: `flow:${c.value}`,
            insert: c.value,
            primary: c.value,
            // Who it asks for, which is what tells two flows apart at a glance.
            secondary: roles.length ? roles.map((r) => `@${r}`).join(" ") : "anyone",
            tertiary: c.about,
          };
        });
    }
    if (trigger.kind === "arg") {
      const arg = parsed?.active != null ? parsed.command.args[parsed.active] : undefined;
      if (!parsed || !arg?.choices) return [];
      const all = choicesFor(arg.choices, parsed);
      // Typed out in full: nothing left to complete, so Enter sends.
      if (all.some((c) => !c.open && c.value === parsed.word?.value)) return [];
      return matchChoices(all, trigger.query)
        .slice(0, 8)
        .map((c) => ({
          id: `arg:${c.value}`,
          insert: c.value,
          open: c.open,
          primary: c.value,
          secondary: arg.name,
          tertiary: c.about,
        }));
    }
    if (trigger.kind === "agent") {
      // Best match first; among equal matches whoever you mentioned last,
      // then the roster's own order.
      const last = (h: string) => recent[h.toLowerCase()] ?? 0;
      const pool = mentionRoster
        .map((r, i) => ({ r, i, rank: mentionRank(trigger.query, r.handle, r.name) }))
        .filter((x): x is typeof x & { rank: number } => x.rank !== null)
        .sort((a, b) => a.rank - b.rank || last(b.r.handle) - last(a.r.handle) || a.i - b.i)
        .map((x) => x.r);
      // The groups, each with how many it reaches: in a thread `@here` is the
      // people taking part, outside one it's everyone. They come last, after
      // every member: reaching many is never the row Enter picks by accident.
      // Offered only for what they start with, so `@a` doesn't offer `@here`.
      const groupRows = MENTION_GROUPS.filter((g) => g.startsWith(trigger.query.trim().toLowerCase())).map((g) => {
        const count = groups?.[g].count;
        const where = g === "here" && episode ? "in this task" : "in the room";
        return {
          id: `group:${g}`,
          insert: `${trigger.sigil ?? MENTION_SIGIL}${g}`,
          primary: `@${g}`,
          secondary: "group",
          tertiary: count === undefined ? where : `${count} ${where}`,
        };
      });
      const memberRows = pool.slice(0, 8).map((r) => ({
        id: r.handle,
        insert: `${trigger.sigil ?? MENTION_SIGIL}${r.handle}`,
        primary: r.name ?? `@${r.handle}`,
        named: Boolean(r.name),
        secondary: r.name ? `@${r.handle} · ${r.secondary}` : r.secondary,
        // An engine works only when mentioned, so there's nothing to stop.
        tertiary: trigger.sigil === INTERRUPT_MENTION_SIGIL && r.engine ? NOT_INTERRUPTIBLE : r.tertiary,
        working: r.working,
        // A plain `@` to a member mid-turn offers the interrupt beside it.
        interrupt:
          r.working && trigger.sigil !== INTERRUPT_MENTION_SIGIL && trigger.sigil !== SILENT_MENTION_SIGIL
            ?`${INTERRUPT_MENTION_SIGIL}${r.handle}` : undefined,
      }));
      return [...memberRows, ...groupRows];
    }
    if (trigger.kind === "emoji") {
      if (!emojiTable) return [];
      return searchEmoji(emojiTable, trigger.query, recentEmoji).map((m) => ({
        id: `emoji:${m.name}`,
        insert: m.emoji,
        primary: `${m.emoji}  :${m.name}:`,
        secondary: "emoji",
        tertiary: m.description,
      }));
    }
    if (trigger.kind === "memory") {
      const q = trigger.query.toLowerCase();
      const pool = q
        ? memories.filter((m) => memoryKey(m).toLowerCase().includes(q))
        : memories;
      return pool.slice(0, 6).map((m) => ({
        id: memoryKey(m),
        insert: `[[${memoryKey(m)}]]`,
        primary: `[[${memoryKey(m)}]]`,
        // A page draws in the message when it's written `![[key]]`.
        secondary: String(m.meta?.view ?? "").toLowerCase() === "html" ? "page" : "memory",
        tertiary: `v${m.version} · ${m.created_by}`,
      }));
    }
    // `/`: the commands first (only as the message's first word, the one place
    // they run), then the room's skills.
    const q = trigger.query;
    const commands = trigger.start === 0 ? COMPOSER_COMMANDS.filter((c) => c.name.startsWith(q)) : [];
    const pool = q ? skills.filter((s) => s.name.toLowerCase().startsWith(q)) : skills;
    return [
      ...commands.map((c) => ({
        id: `command:${c.name}`,
        insert: `/${c.name}`,
        primary: `/${c.name}`,
        secondary: "command",
        tertiary: c.about,
      })),
      ...pool.slice(0, 6).map((s) => ({
        id: s.name,
        insert: `/${s.name}`,
        primary: `/${s.name}`,
        secondary: "skill",
        tertiary: s.description || undefined,
      })),
    ];
  }, [choicesFor, emojiTable, episode, groups, mentionRoster, memories, parsed, protocols, recent, recentEmoji, skills, summon, trigger]);

  const accept = useCallback(
    (candidate: Candidate) => {
      if (trigger === null) return;
      if (trigger.kind === "emoji") usedEmoji(candidate.insert);
      const before = content.slice(0, trigger.start);
      const after = content.slice(trigger.end);
      // A word picked in the middle of the text keeps the space already after
      // it, and adds none before punctuation that ends it.
      const spaced = !candidate.open && /^\s/.test(after);
      const punctuated = /^[.,;:!?)\]]/.test(after);
      const insertion = candidate.open || spaced || punctuated ? candidate.insert : `${candidate.insert} `;
      const next = `${before}${insertion}${after}`;
      const pos = before.length + insertion.length + (spaced ? 1 : 0);
      setContent(next);
      setCursor(pos);
      // A command's next argument offers its values straight away.
      const following = triggerAt(next, pos, conductors);
      setTrigger(following);
      setHighlight(openingHighlight(next, pos, following));
      // Restore the cursor after the inserted token, unless typing already
      // moved on (a completion is often followed straight away by more).
      requestAnimationFrame(() => {
        const node = inputRef.current;
        if (!node || node.value !== next) return;
        node.focus();
        node.setSelectionRange(pos, pos);
      });
    },
    [conductors, content, trigger, usedEmoji],
  );

  // `/agent <handle> <harness> [folder] [machine]`: the same launch the Add
  // member dialog queues, with what it asks for typed instead. Says what is
  // wrong and returns null rather than queuing a start that cannot work.
  const startAgent = useCallback(
    async (command: ParsedCommand, me: string): Promise<Launch | null> => {
      const handle = normHandle(argValue(command, "handle"));
      if (!handleValid(handle)) {
        setError(`@${handle} can't be a handle: use lowercase letters, digits, - and _.`);
        return null;
      }
      const harness = argValue(command, "harness");
      const named = argValue(command, "machine");
      const runner = pickMachine(machines, named, harness);
      if (!runner) {
        setError(
          machinesLoading
            ? "Still looking for your machines. Try again in a moment."
            : named
              ? `None of your machines is called ${named}.`
              : "None of your machines is connected. Start `mycelium runner` on one, then add it from Machines.",
        );
        return null;
      }
      if (!runner.herdr) {
        setError(hostMissing(runner));
        return null;
      }
      const h = harness.toLowerCase();
      const framework = launchable(runner).find((f) => f.id === h || f.name.toLowerCase() === h);
      if (!framework) {
        const can = launchable(runner).map((f) => f.id);
        setError(
          `${runnerName(runner)} can't start ${harness}.` + (can.length ? ` It can start ${can.join(", ")}.` : ""),
        );
        return null;
      }
      const folder = argValue(command, "folder");
      const cwd = folder ? expandPath(folder, runner.roots) : undefined;
      const signature = await signFor(runner, {
        kind: "launch",
        job: { room: roomName, handle, framework: framework.id, cwd: cwd ?? null, worktree: false },
      });
      const job = await launchRunnerAgent(runner.id, {
        room: roomName,
        handle,
        framework: framework.id,
        cwd,
        created_by: me,
        ...(signature ? { signature } : {}),
      });
      return {
        runner: runner.id,
        job: job.id,
        handle,
        machine: runnerName(runner),
        cli: framework.name,
        herdr: startsInHerdr(runner),
      };
    },
    [machines, machinesLoading, roomName],
  );

  const submit = useCallback(async (override?: string) => {
    setBigSend(null);
    const body = (override ?? content).trim();
    const files = attachments.links;
    // A message waits for its files, so it never links one still on its way.
    if ((!body && !files.length) || sending || attachments.busy) return;
    const handle = principal.trim() || "user";
    const command = body ? parseCommand(body) : null;
    const cleared = () => {
      setContent("");
      setCursor(0);
      setTrigger(null);
    };
    if (command) {
      const missing = missingArg(command);
      if (missing) {
        setError(missing);
        return;
      }
    }
    const memoryAt = command?.command.name === "memory" ? argValue(command, "key").replace(/\/+$/, "") : "";
    const memoryText = command?.command.name === "memory" ? argValue(command, "text") : "";
    if (command?.command.name === "memory" && !memoryText) {
      // Nothing to write yet: the editor takes it from there, opened where the key points.
      const cut = memoryAt.lastIndexOf("/");
      setMemoryFolder(cut >= 0 ? memoryAt.slice(0, cut) : "context");
      setMemoryTitle(memoryAt.slice(cut + 1).replace(/[-_]+/g, " "));
      cleared();
      return;
    }
    if (command?.command.name === "memory") {
      const problem = keyProblem(memoryAt);
      if (problem) {
        setError(`${problem} The key is folder/name, as in context/launch-plan.`);
        return;
      }
    }
    if (command?.command.name === "schedule") {
      // A schedule spends model turns again and again, so `/schedule` only
      // fills in the form: it's saved from there, once the person has looked.
      setScheduling(scheduleDraft(command));
      cleared();
      return;
    }
    if (!command) {
      // A message keeps the emoji, never the `:name:` typed for it, so whoever
      // reads it (an agent through the CLI too) sees 🎉 with nothing to render.
      const text = await withEmoji(body, emojiTable);
      // A message is drawn in its conversation straight away and the box is
      // free again; sending, and saying when it couldn't, is the pending row's.
      setError(null);
      setNotice(null);
      if (body) rememberSent(roomName, body);
      setRecall(null);
      cleared();
      attachments.clear();
      // Whoever this names goes to the top of the next `@` list.
      recordMentions(roomName, [...parseMentions(body), ...parseSilentMentions(body)]);
      // Who a plain `@` reached mid-turn (an `@!` already interrupts).
      const interrupting = new Set(parseInterruptMentions(body).map((h) => h.toLowerCase()));
      const working = parseMentions(body).filter(
        (h) => !interrupting.has(h.toLowerCase()) && mentionRoster.some((r) => r.working && r.handle.toLowerCase() === h.toLowerCase()),
      );
      setToWorking(null);
      void sendPending(roomName, {
        sender: handle,
        content: [text, files.join(" ")].filter(Boolean).join("\n\n"),
        episode,
      }).then((sent) => {
        if (sent === false) return;
        onSent?.();
        if (sent && working.length) setToWorking({ messageId: sent, handles: working });
      });
      return;
    }
    setSending(true);
    setError(null);
    setNotice(null);
    try {
      switch (command?.command.name) {
        case "task":
          await fileCapture(
            roomName,
            parseCapture(argValue(command, "what"), handle, new Date().toISOString()),
            handle,
          );
          break;
        case "agent": {
          const started = await startAgent(command, handle);
          if (!started) return;
          setLaunch(started);
          break;
        }
        case "memory": {
          // Replacing one is on purpose (the list said so), and only the version seen.
          const existing = memories.find((m) => m.key === memoryAt);
          await createMemories(roomName, [
            {
              key: memoryAt,
              value: memoryText,
              content_text: memoryText,
              created_by: handle,
              ...(existing && { base_version: existing.version }),
            },
          ]);
          revalidateRoom();
          setNotice(existing ? `Updated ${memoryAt}.` : `Saved ${memoryAt}.`);
          setNoticeKey(memoryAt);
          break;
        }
        case "engine": {
          const kind = argValue(command, "kind").toLowerCase();
          if (!ENGINE_KINDS.some((e) => e.kind === kind)) {
            setError(`There's no ${kind} engine. It can be ${ENGINE_KINDS.map((e) => e.kind).join(", ")}.`);
            return;
          }
          const name = normHandle(argValue(command, "handle") || kind);
          if (!handleValid(name)) {
            setError(`@${name} can't be a handle: use lowercase letters, digits, - and _.`);
            return;
          }
          await createEngine(roomName, { handle: name, kind: kind as EngineKind, description: "", created_by: handle });
          revalidateRoom();
          setNotice(`Added @${name}. Mention it to put it to work.`);
          setNoticeKey(null);
          break;
        }
        case "thread": {
          // A conversation of its own: a context/ page, which carries a thread
          // from the moment it exists like every memory, opened on its
          // discussion. One that already has that name is opened, not replaced.
          const title = argValue(command, "title").trim();
          const key = threadKey(title);
          if (!key) {
            setError("Say what it's about in words, so it has a name.");
            return;
          }
          // Create only: `base_version: 0` makes the hub refuse (409) a key that
          // already exists, so a page this browser hasn't heard of yet, or one
          // made a moment ago elsewhere, is opened rather than overwritten. The
          // cached list only saves the round trip when it already knows.
          if (!memories.some((m) => m.key === key)) {
            try {
              await createMemories(roomName, [
                { key, value: `# ${title}`, content_text: `# ${title}`, created_by: handle, base_version: 0 },
              ]);
            } catch (err) {
              if (!(err instanceof ApiError && err.status === 409)) throw err;
            }
            revalidateRoom();
          }
          if (onOpenMemory) onOpenMemory(key);
          else {
            setNotice(`Started ${key}.`);
            setNoticeKey(key);
          }
          break;
        }
      }
      if (body) rememberSent(roomName, body);
      setRecall(null);
      cleared();
      onSent?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setSending(false);
      // The textarea is disabled while sending; it re-enables on the next
      // render, so refocus after that commit lands to keep the user typing.
      requestAnimationFrame(() => inputRef.current?.focus());
    }
  }, [content, emojiTable, episode, onSent, onOpenMemory, roomName, principal, sending, startAgent, revalidateRoom, memories, attachments, mentionRoster]);

  const attachFrom = (list: FileList | null | undefined) => {
    if (list?.length) attachments.add(Array.from(list));
  };
  /** A long paste goes in as a text file. The selection it would have
   *  replaced stays, so Undo can put the text there as the paste would have. */
  const attachPaste = (text: string) => {
    const taken = attachments.items.map((p) => p.file.name);
    const [id] = attachments.add([pastedTextFile(text, new Date(), taken)]);
    if (id) setPasted({ id, text });
  };
  const undoPaste = () => {
    if (!pasted) return;
    attachments.remove(pasted.id);
    const node = inputRef.current;
    const start = node?.selectionStart ?? content.length;
    const end = node?.selectionEnd ?? start;
    const next = content.slice(0, start) + pasted.text + content.slice(end);
    const at = start + pasted.text.length;
    setContent(next);
    setCursor(at);
    setPasted(null);
    requestAnimationFrame(() => {
      const el = inputRef.current;
      if (!el || el.value !== next) return;
      el.focus();
      el.setSelectionRange(at, at);
    });
  };
  const carriesFiles = (e: React.DragEvent) => Array.from(e.dataTransfer.types).includes("Files");
  const carriesALink = (e: React.DragEvent) => carriesLink(Array.from(e.dataTransfer.types));
  // A link dropped on the composer goes in as text where the caret is, never
  // loaded in place of the app.
  const dropLink = (e: React.DragEvent) => {
    const link = droppedLink(e.dataTransfer);
    if (!link) return;
    const node = inputRef.current;
    const start = node?.selectionStart ?? content.length;
    const end = node?.selectionEnd ?? start;
    const { text: next, caret } = insertLink(content, start, end, link);
    setContent(next);
    setCursor(caret);
    requestAnimationFrame(() => {
      const el = inputRef.current;
      if (!el || el.value !== next) return;
      el.focus();
      el.setSelectionRange(caret, caret);
    });
  };

  // Where this lands is the one thing the composer must never be coy about: the
  // same box writes to the room and into a thread, and the difference is whether
  // an argument stays inside a task or becomes everyone's.
  // The sigils live in the hint row below rather than in here: a placeholder is
  // gone the moment anybody types, and on a narrow box it wrapped the field to
  // two lines to say something the reader had already stopped reading.
  const placeholder = episode ? `Reply in ${threadLabel || "this thread"}…` : "Message the room…";

  // The button renders without chrome at rest; it colors up and grows a
  // hover surface once there is something to send.
  const armed = (content.trim().length > 0 || attachments.links.length > 0) && !sending && !attachments.busy;

  // Sends, unless the groups mentioned would wake many agents: then it asks
  // first. Each agent woken starts a turn, so the count that asks is agents;
  // people are only notified. A silent group wakes nobody and doesn't count.
  const send = () => {
    if (groups) {
      const woken = new Map<string, MentionGroupMember>();
      let interruptsAll = false;
      for (const m of typedGroups) {
        if (m.kind === "silent") continue;
        const name = m.handle as MentionGroupName;
        if (m.kind === "interrupt" && name === "all") interruptsAll = true;
        for (const member of groups[name].members) woken.set(member.handle, member);
      }
      const agents = [...woken.values()].filter((m) => m.kind === "agent").length;
      if (agents >= WAKE_WARN_AT || (interruptsAll && agents > 0)) {
        setBigSend({ agents, people: woken.size - agents, interruptsAll, text: content });
        return;
      }
    }
    void submit();
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    setHeld(heldSigil(e, isMacPlatform()));
    if (bigSend) {
      if (e.key === "Enter" && !e.shiftKey) {
        e.preventDefault();
        void submit();
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setBigSend(null);
        return;
      }
    }
    if (trigger !== null && candidates.length > 0) {
      if (e.key === "ArrowDown") {
        e.preventDefault();
        setHighlight((h) => (h + 1) % candidates.length);
        return;
      }
      if (e.key === "ArrowUp") {
        e.preventDefault();
        setHighlight((h) => (h <= 0 ? candidates.length - 1 : h - 1));
        return;
      }
      // Enter picks the lit row; with none lit (an optional argument offering
      // itself) it sends. Tab always completes, to the first row if none is lit.
      // In the `@` list, the key picks the mention's form too: Shift+Enter an
      // interrupt, Mod+Enter a silent one (contracts/mentions.json `pick_keys`).
      if (e.key === "Tab" || (e.key === "Enter" && highlight >= 0)) {
        e.preventDefault();
        const row = candidates[Math.max(0, highlight)];
        const sigil = trigger.kind === "agent" ? pickedSigil(e, isMacPlatform()) : null;
        accept(sigil ? { ...row, insert: withSigil(row.insert, sigil) } : row);
        return;
      }
      if (e.key === "Escape") {
        e.preventDefault();
        setTrigger(null);
        return;
      }
    }
    // Up at the very start of the box steps back through what you've sent in
    // this room, and Down at its very end steps forward, back to what you'd
    // typed. Anywhere else in what you're writing the arrows move the cursor
    // as they always do, and Up on the top line takes it to the start, so
    // pressing Up again recalls. A line that wraps is never mistaken for the
    // top or bottom one.
    const plain = !e.shiftKey && !e.altKey && !e.metaKey && !e.ctrlKey && !e.nativeEvent.isComposing;
    if (plain && (e.key === "ArrowUp" || e.key === "ArrowDown")) {
      const box = e.currentTarget;
      const caret = box.selectionStart;
      const collapsed = caret === box.selectionEnd;
      const sent = loadSent(roomName);
      // A recalled message you haven't changed is still history: the arrows
      // keep stepping from wherever the cursor is.
      const browsing = recall !== null && content === sent[recall.index];
      let next: { index: number; draft: string } | null | undefined;
      if (e.key === "ArrowUp" && collapsed && (browsing || caret === 0)) {
        const index = (recall ? recall.index : sent.length) - 1;
        if (index >= 0) next = { index, draft: recall ? recall.draft : content };
      } else if (e.key === "ArrowDown" && recall && collapsed && (browsing || caret === box.value.length)) {
        next = recall.index + 1 < sent.length ? { ...recall, index: recall.index + 1 } : null;
      }
      if (next !== undefined) {
        e.preventDefault();
        const text = next ? sent[next.index] : (recall?.draft ?? "");
        setRecall(next);
        setContent(text);
        setCursor(text.length);
        setTrigger(null);
        requestAnimationFrame(() => {
          const node = inputRef.current;
          if (node && node.value === text) node.setSelectionRange(text.length, text.length);
        });
        return;
      }
    }
    // Which key sends is the person's setting; the other makes a new line.
    const command = e.metaKey || e.ctrlKey;
    const sends = e.key === "Enter" && !e.shiftKey && (sendKey === "mod-enter" ? command : !command);
    // Block quotes (`lib/composer-quotes`): ⌘⇧. quotes the selected lines, a
    // new line in a quote continues it, and a new line on an empty quoted
    // line, or Backspace after a bare marker, leaves it.
    if (!e.nativeEvent.isComposing) {
      const box = e.currentTarget;
      const edit = isQuoteChord(e, isMacPlatform())
        ? toggleQuote(box.value, box.selectionStart, box.selectionEnd)
        : e.key === "Enter" && !sends && !command && !e.altKey
          ? newlineInQuote(box.value, box.selectionStart, box.selectionEnd)
          : e.key === "Backspace" && !command && !e.altKey && !e.shiftKey
            ? backspaceInQuote(box.value, box.selectionStart, box.selectionEnd)
            : null;
      if (edit) {
        e.preventDefault();
        applyQuoteEdit(box, edit);
        return;
      }
    }
    // An empty box's ⌘↵ is the Interrupt's while the line offers one.
    if (e.key === "Enter" && command && toWorking && !content.trim()) return;
    if (e.key === "Enter" && !e.shiftKey && (sendKey === "mod-enter" ? command : !command)) {
      e.preventDefault();
      send();
    }
  };

  const showCandidates = trigger !== null && candidates.length > 0;
  // `@!` and `@~` say what they'll do, over the list and to a screen reader.
  // A held Shift or Mod says what Enter will write instead, before it's pressed.
  const mode = trigger?.kind === "agent" ? mentionMode(held ?? trigger.sigil) : null;
  // Who a group reaches: the lit row's, while the `@` list is open, or the
  // one the cursor is on, in what's already written.
  const lit = showCandidates ? candidates[highlight] : undefined;
  // The rest of the lit row, faint after the cursor, while the list is open.
  const ghost = showCandidates ? ghostOf(content, cursor, trigger, lit) : "";
  // The layer under the textarea draws the text whenever it has something to
  // add to it: a colored mention or the ghost.
  const layered = typedMentions.length > 0 || ghost !== "";
  const litGroup = lit?.id.startsWith("group:")
    ? {
        name: lit.id.slice("group:".length) as MentionGroupName,
        kind: (trigger?.kind === "agent" && trigger.sigil === INTERRUPT_MENTION_SIGIL
          ? "interrupt"
          : trigger?.kind === "agent" && trigger.sigil === SILENT_MENTION_SIGIL
            ? "silent"
            : "mention") as ComposerMentionKind,
      }
    : null;
  const caretGroup = showCandidates || bigSend ? undefined : typedGroups.find((m) => cursor >= m.start && cursor <= m.end);
  const shownGroup = litGroup ?? (caretGroup ? { name: caretGroup.handle as MentionGroupName, kind: caretGroup.kind } : null);
  const status = error ? (
    <StatusLine tone="error" onDismiss={() => setError(null)}>
      {error}
    </StatusLine>
  ) : pasted ? (
    <StatusLine onDismiss={() => setPasted(null)}>
      Pasted as a file.{" "}
      <button
        type="button"
        onMouseDown={(e) => e.preventDefault()}
        onClick={undoPaste}
        className="text-accent hover:underline"
      >
        Undo
      </button>
    </StatusLine>
  ) : launch ? (
    <LaunchStatus launch={launch} roomName={roomName} onDismiss={dismissLaunch} />
  ) : notice ? (
    <StatusLine onDismiss={() => setNotice(null)}>
      {notice}
      {notice === SCHEDULED && onOpenView && (
        <>
          {" "}
          <button
            type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
              onOpenView("schedules");
              setNotice(null);
            }}
            className="text-accent hover:underline"
          >
            See it in Schedules
          </button>
        </>
      )}
      {noticeKey && onOpenMemory && (
        <>
          {" "}
          <button
            type="button"
            onMouseDown={(e) => e.preventDefault()}
            onClick={() => {
              onOpenMemory(noticeKey);
              setNotice(null);
            }}
            className="text-accent hover:underline"
          >
            Open it
          </button>
        </>
      )}
    </StatusLine>
  ) : null;

  const sigilHints = COMPOSER_SIGILS.map(([sigil, label], i) => (
    <span key={sigil}>
      {i > 0 && " · "}
      <Kbd size="xs" tone="muted">
        {sigil}
      </Kbd>{" "}
      {label}
    </span>
  ));
  const keyHints = (
    <>
      {sendKey === "mod-enter" ? (
        <>
          <KbdChord size="xs" tone="muted" chord="mod+Enter" /> send
        </>
      ) : (
        <>
          <Kbd size="xs" tone="muted">⇧+Enter</Kbd> newline
        </>
      )}
      <KbdChord size="xs" tone="muted" action="palette.open" /> commands
    </>
  );

  // The strip paints no background of its own: it sits on the channel, a
  // thread's pane or a task's page, and should match each.
  return (
    <div
      ref={rootRef}
      data-tour="composer"
      className={cn(
        "@container flex-shrink-0",
        inline ? "pt-2" : "border-t border-border px-5 pt-4 pb-2",
        className,
      )}
    >
      <div className="group/composer relative">
        {/* Always here, so a screen reader announces the mention mode the
            moment `@!` or `@~` turns it on. */}
        <span aria-live="polite" data-testid="mention-mode-announce" className="sr-only">
          {mode ? `${mode.label} mention: ${mode.about}` : ""}
        </span>
        {/* Over the box, nearest it last: what the word being typed can be,
            the command's signature with that argument lit, then what the
            last command said. None of it moves the box. */}
        {/* After a plain `@` went to someone working: its own row over the
            box, on the right. It takes room rather than floating, so the
            "is working" line above it and the stack over it never cover it. */}
        {toWorking && (
          <div className="mb-2 flex min-w-0 justify-end">
            <SentToWorking
              roomName={roomName}
              messageId={toWorking.messageId}
              handles={toWorking.handles}
              me={principal.trim() || "user"}
              onDone={dismissToWorking}
              keyLive={!content.trim()}
            />
          </div>
        )}
        {(showCandidates || parsed || summon || status || shownGroup || bigSend) && (
        <div
          className={cn(
            "absolute bottom-full left-0 z-20 mb-2 flex w-full flex-col gap-1.5",
            litGroup ? "max-w-2xl" : "max-w-md",
          )}
        >
        {shownGroup && !litGroup && groups && (
          <GroupMentionCard groups={groups} name={shownGroup.name} kind={shownGroup.kind} inThread={Boolean(episode)} />
        )}
        {showCandidates && (
          // A lit group says who it reaches: beside the list where the box is
          // wide enough, over it in a narrow pane like a thread's.
          <div className="flex flex-col gap-2 @xl:flex-row-reverse @xl:items-end @xl:justify-end">
            {litGroup && groups && (
              <GroupMentionCard groups={groups} name={litGroup.name} kind={litGroup.kind} inThread={Boolean(episode)} />
            )}
            <div className="min-w-0 @xl:max-w-md @xl:flex-1">
              <CandidateList
                candidates={candidates}
                highlight={highlight}
                onPick={accept}
                onHover={setHighlight}
                dense={trigger?.kind === "emoji"}
                mode={mode}
              />
            </div>
          </div>
        )}
        {bigSend && (
          <BigSendWarning
            send={bigSend}
            onCancel={() => setBigSend(null)}
            onSilent={() => void submit(silenceGroups(content))}
            onSend={() => void submit()}
          />
        )}
        {parsed && <CommandSignature parsed={parsed} completes={showCandidates} />}
        {summon && <SummonSignature summon={summon} completes={showCandidates} inTask={Boolean(episode)} />}
        {status}
        </div>
        )}

        {/* The text gets the box's full width, and what acts on it sits on a
            quiet row underneath, as a chat composer draws it rather than a
            form field: nothing beside the text, so a wrapped line starts
            where the first one did. */}
        <div
          className={cn(
            "relative rounded-2xl border border-border bg-surface transition-colors focus-within:border-border2 focus-within:bg-bg",
            dragging && "border-accent bg-accent-soft/30",
          )}
          onDragEnter={(e) => {
            if (carriesFiles(e)) setDragging(true);
          }}
          onDragOver={(e) => {
            if (!carriesFiles(e) && !carriesALink(e)) return;
            e.preventDefault();
            e.dataTransfer.dropEffect = "copy";
          }}
          onDragLeave={(e) => {
            if (!e.currentTarget.contains(e.relatedTarget as Node | null)) setDragging(false);
          }}
          onDrop={(e) => {
            if (carriesALink(e)) {
              e.preventDefault();
              dropLink(e);
              return;
            }
            if (!carriesFiles(e)) return;
            e.preventDefault();
            setDragging(false);
            attachFrom(e.dataTransfer.files);
          }}
        >
          {dragging && (
            <div className="pointer-events-none absolute inset-0 z-10 grid place-items-center rounded-xl text-label font-medium text-accent">
              Drop to attach
            </div>
          )}
          <PendingAttachments items={attachments.items} onRemove={attachments.remove} />
          {/* Mentions are colored, and a completion's ghost drawn, by a layer
              under the textarea, which then draws its own text transparent;
              with neither, it draws as usual. */}
          <div className="relative">
            {layered && (
              <MentionLayer
                ref={mentionLayer}
                text={content}
                mentions={typedMentions}
                ghost={ghost}
                scrolls={scrolls}
                className={cn(COMPOSER_TEXT, "text-text")}
              />
            )}
            <GrowTextarea
              ref={inputRef}
              value={content}
              onChange={handleChange}
              onScroll={(e) => {
                if (mentionLayer.current) mentionLayer.current.scrollTop = e.currentTarget.scrollTop;
              }}
              onKeyDown={handleKeyDown}
              onKeyUp={(e) => setHeld(heldSigil(e, isMacPlatform()))}
              onBlur={() => setHeld(null)}
              onPaste={(e) => {
                // A pasted screenshot or copied file attaches, and so does a
                // very long text; shorter text stays text.
                if (e.clipboardData.files.length) {
                  e.preventDefault();
                  attachFrom(e.clipboardData.files);
                  return;
                }
                const text = e.clipboardData.getData("text/plain");
                if (longPaste > 0 && text.length > longPaste) {
                  e.preventDefault();
                  attachPaste(text);
                  return;
                }
                // On a quoted line, every line pasted is quoted too, so a
                // paste of several paragraphs stays one quote.
                const box = e.currentTarget;
                const marker = quoteMarkerAt(box.value, box.selectionStart);
                if (marker && text.includes("\n")) {
                  e.preventDefault();
                  const quoted = quotePaste(text, marker);
                  const at = box.selectionStart + quoted.length;
                  applyQuoteEdit(box, { start: box.selectionStart, end: box.selectionEnd, text: quoted, selStart: at, selEnd: at });
                }
              }}
              onSelect={(e) => setCursor(e.currentTarget.selectionStart ?? 0)}
              placeholder={placeholder}
              minRows={2}
              maxRows={COMPOSER_MAX_ROWS}
              onScrollsChange={setScrolls}
              className={cn(
                "relative block w-full resize-none bg-transparent focus:outline-none placeholder:truncate placeholder:text-faint",
                COMPOSER_TEXT,
                // A selection is painted over the mention layer, so it draws the
                // textarea's own text (which lands exactly on the layer's) on a
                // translucent wash, the same with mentions or without.
                "selection:bg-accent/30 selection:text-text",
                layered ? "text-transparent caret-text" : "text-text",
              )}
              disabled={sending}
            />
          </div>
          <div className="flex items-center gap-2 px-2 pb-2">
            {/* Add what a message or a room holds, without knowing which verb
                does it: files to the message, and in the room's own composer a
                task or flow, a memory or a member. */}
            <Popover open={adding} onOpenChange={setAdding}>
              <PopoverTrigger
                aria-label={episode ? "Add to this thread" : "Add to the room"}
                title={episode ? "Add to this thread" : "Add to the room"}
                className="flex size-8 shrink-0 items-center justify-center rounded-md text-muted-foreground transition-colors hover:bg-accent-soft hover:text-accent data-[popup-open]:bg-accent-soft data-[popup-open]:text-accent"
              >
                <Plus className="size-4" />
              </PopoverTrigger>
              <PopoverContent side="top" align="start" className="w-64 p-1">
                {ADD_ITEMS.filter((item) => !episode || item.kind === "files").map((item) => (
                  <button
                    key={item.label}
                    type="button"
                    onClick={() => {
                      setAdding(false);
                      if (item.kind === "files") fileInput.current?.click();
                      else if (item.kind === "task") setStarting(true);
                      else if (item.kind === "memory") {
                        setMemoryFolder("context");
                        setMemoryTitle("");
                      }
                      else if (item.kind === "schedule") setScheduling({});
                      else setAddingMember(true);
                    }}
                    className="flex w-full items-start gap-2.5 rounded-md px-2 py-1.5 text-left transition-colors hover:bg-hairline"
                  >
                    <item.icon className="mt-0.5 size-3.5 shrink-0 text-muted-foreground" />
                    <span className="min-w-0">
                      <span className="block text-label text-text">{item.label}</span>
                      <span className="block text-micro text-faint">{item.about}</span>
                    </span>
                  </button>
                ))}
              </PopoverContent>
            </Popover>
            <input
              ref={fileInput}
              type="file"
              multiple
              accept={acceptAttribute(attachments.accepted)}
              className="hidden"
              tabIndex={-1}
              aria-hidden
              onChange={(e) => {
                attachFrom(e.currentTarget.files);
                e.currentTarget.value = "";
              }}
            />
            {mic.state !== "off" && (
              // While the mic is on, the row says so, whether or not the box has focus.
              <span role="status" className="min-w-0 truncate text-micro text-accent">
                {mic.state === "starting"
                  ? "Starting the mic…"
                  : mic.warming
                    ? "Listening. The hub is getting its speech model ready, so the first words take a moment."
                    : "Listening. What you say is added here; turn the mic off when you're done."}
              </span>
            )}
            <div className="ml-auto flex shrink-0 items-center gap-2">
            {mic.available && <MicToggle state={mic.state} speaking={mic.speaking} onToggle={mic.toggle} />}
            <button
              type="button"
              onClick={send}
              disabled={!armed}
              aria-label="Send message"
              className={`group grid size-8 place-items-center rounded-md transition-colors ${
                armed ? "text-accent hover:bg-accent-soft" : "cursor-not-allowed text-faint"
              }`}
            >
              <SendPlaneIcon
                className={`size-[17px] transition-[transform,opacity] duration-200 ease-out ${
                  sending ? "translate-x-1.5 -translate-y-1.5 opacity-0" : ""
                } ${armed ? "group-hover:-translate-y-px group-hover:translate-x-px group-active:scale-90" : ""}`}
              />
            </button>
            </div>
          </div>
        </div>
        {/* What the composer answers to, under the box and only while you're
            in it, so the box holds just the text and its buttons. It keeps its
            line when hidden, so focusing the box moves nothing. The sigils are
            typed, so they hold at every width; the keycaps name keys a phone
            does not have, so they appear only when the composer is wide enough
            (measured against the composer, not the window: it is this narrow
            on a phone and in a room with both rails open). */}
        <div
          className="mt-1.5 flex items-center gap-3 px-2 text-micro text-faint opacity-0 transition-opacity group-focus-within/composer:opacity-100"
        >
          <span className="min-w-0 truncate">{sigilHints}</span>
          <span className="ml-auto hidden shrink-0 items-center gap-1.5 @[34rem]:flex">{keyHints}</span>
        </div>
      </div>
      {starting && <IntentDialog roomName={roomName} initial="task" onClose={() => setStarting(false)} />}
      <NewMemoryDialog
        open={memoryTitle !== null}
        onOpenChange={(open) => !open && setMemoryTitle(null)}
        roomName={roomName}
        initialTitle={memoryTitle ?? ""}
        initialFolder={memoryFolder}
        onCreated={onOpenMemory}
      />
      {addingMember && <AddMemberDialog open onOpenChange={setAddingMember} roomName={roomName} />}

      {scheduling !== null && (
        <NewScheduleDialog
          roomName={roomName}
          draft={scheduling}
          onClose={() => setScheduling(null)}
          onSaved={() => {
            setScheduling(null);
            setNoticeKey(null);
            setNotice(SCHEDULED);
          }}
        />
      )}

    </div>
  );
}

/** One part of a signature: how it's drawn, and whether something fills it yet. */
/** `/agent <handle> <harness> [folder] [machine]`, with the argument being typed lit and said. */
function CommandSignature({ parsed, completes }: { parsed: ParsedCommand; completes: boolean }) {
  const { command, active, args } = parsed;
  const arg = active !== null ? command.args[active] : null;
  const slots = command.args.map((a, i) => {
    const name = a.rest ? `${a.name}…` : a.name;
    return { label: a.optional ? `[${name}]` : `<${name}>`, filled: Boolean(args[i]?.value) };
  });
  return (
    <Signature
      label={`/${command.name} usage`}
      head={`/${command.name}`}
      slots={slots}
      active={active}
      about={arg ? arg.about : command.about}
      completes={completes}
    />
  );
}

/**
 * `@conductor gated @proposer @guardian <what…>`: once a flow is named, its
 * own roles are the member slots, lit one at a time as each is filled, so the
 * order they bind in is on screen rather than in a doc.
 */
function SummonSignature({
  summon,
  completes,
  inTask,
}: {
  summon: ParsedSummon;
  completes: boolean;
  inTask: boolean;
}) {
  const { protocol, members, active, slot } = summon;
  const roles = protocol?.roles ?? [];
  const memberSlots: Slot[] = roles.length
    ? roles.map((r, i) => ({ label: `@~${r}`, filled: i < members.length }))
    : [{ label: protocol ? "[@~member…]" : "@~member…", filled: members.length > 0 }];
  const slots: Slot[] = [
    { label: summon.flow?.value.replace(/[:,;]+$/, "") || "<flow>", filled: Boolean(protocol) },
    ...memberSlots,
    { label: "<what…>", filled: summon.asked },
  ];
  const at =
    active === "flow" ? 0 : active === "member" ? 1 + Math.min(slot, memberSlots.length - 1) : active === "ask" ? slots.length - 1 : null;

  let about: string;
  if (active === "flow") {
    about = protocol?.description ?? "Which flow to run.";
  } else if (active === "member") {
    const role = roles[slot];
    about = role
      ? `Who plays ${role}. Type @~ to pick them, so they're asked in their turn rather than woken now${roles.length > 1 ? `; members take the roles in order` : ""}.`
      : roles.length
        ? "Every role has someone. Say what it's about next."
        : "Who takes part. Name nobody and everyone in the room does.";
  } else if (active === "ask") {
    about = "What it's about. Every step's prompt carries it.";
  } else {
    about = "Runs a flow in this task, giving each member the floor in turn.";
  }
  const unknown = summon.flow && !protocol && active !== "flow" ? `There's no ${summon.flow.value} flow in this room.` : null;
  const warning = unknown ?? (inTask ? null : "A flow runs inside a task. Open one and summon it there; here the conductor can only list flows.");

  return (
    <Signature
      label={`@${summon.engine} usage`}
      head={`@${summon.engine}`}
      slots={slots}
      active={at}
      about={about}
      completes={completes}
      warning={warning}
    />
  );
}

function StatusLine({
  children,
  tone = "info",
  onDismiss,
}: {
  children: React.ReactNode;
  tone?: "info" | "error";
  onDismiss: () => void;
}) {
  return (
    <div
      role={tone === "error" ? "alert" : "status"}
      className={cn(
        // Centered, so the dismiss sits level with a line that carries a
        // control (an Interrupt, an Undo) as well as with plain text.
        "flex items-center gap-2 rounded-lg border bg-elevated px-2.5 py-1.5 text-micro shadow-lg",
        tone === "error" ? "border-red/40 text-red" : "border-border text-muted-foreground",
      )}
    >
      <span className="min-w-0 flex-1 break-words">{children}</span>
      <button
        type="button"
        aria-label="Dismiss"
        onMouseDown={(e) => e.preventDefault()}
        onClick={onDismiss}
        className="shrink-0 rounded text-muted-foreground hover:text-text"
      >
        <X className="size-3.5" />
      </button>
    </div>
  );
}

/** An `/agent` start, followed on its machine until the agent is in the room. */
function LaunchStatus({ launch, roomName, onDismiss }: { launch: Launch; roomName: string; onDismiss: () => void }) {
  const { job } = useRunnerJob(launch.runner, launch.job);
  const revalidate = useRoomRevalidate(roomName);
  const desktop = useIsDesktop();
  const status = job?.status ?? "queued";
  useEffect(() => {
    if (status !== "done") return;
    revalidate();
    const t = setTimeout(onDismiss, 6000);
    return () => clearTimeout(t);
  }, [status, revalidate, onDismiss]);
  if (status === "failed") {
    const report = startReport(job);
    // The whole account (what happened, what to do, what the terminal shows)
    // is the Add member dialog's; the line names the cause and the way to it.
    const short = report.why ? startHelp(report.why, launch).short : null;
    return (
      <StatusLine tone="error" onDismiss={onDismiss}>
        @{launch.handle} didn&apos;t start:{" "}
        {short
          ? `${short}. It's still in the room, so you can try again from Add member.`
          : (job?.error ?? "the machine said no more")}
        {short && desktop && launch.herdr && report.pane && (
          <>
            {" "}
            <a href={terminalLink(report.pane)} className="underline underline-offset-2 hover:text-text">
              Open its terminal
            </a>
          </>
        )}
      </StatusLine>
    );
  }
  return (
    <StatusLine onDismiss={onDismiss}>
      {status === "done" ? `@${launch.handle} is starting. It joins once it has read its notes.` : `@${launch.handle}: ${JOB_STATUS_LABEL[status]}`}
    </StatusLine>
  );
}
