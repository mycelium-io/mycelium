// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * The row of buttons on a channel message the pointer is on: an emoji
 * reaction, Reply and Quote
 * (into the room's composer), Copy text and Copy link, Make a task, and More,
 * which holds the right-click menu's remaining items. It sits on the message's
 * top edge so it never moves the text, and draws nothing until its row is
 * hovered or has focus, so a long channel carries no open bars.
 *
 * Text selected inside the message swaps it for the selection's own bar, just
 * above the selection: Quote, Ask someone about it, Make a task, Find in the
 * room and Copy, each acting on the selected part only.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import {
  AtSign,
  Braces,
  Check,
  Copy,
  Download,
  Link2,
  ListPlus,
  Loader2,
  MessageSquare,
  MessageSquarePlus,
  MoreHorizontal,
  Quote,
  Search,
  SmilePlus,
} from "lucide-react";
import { findText } from "@/components/findable";
import { clearSelection, useSelectionIn, type MessageSelection } from "@/lib/message-selection";
import { createTask, createThread, type MessageReactions } from "@/lib/api";
import { useRoomRevalidate, useRoomUploads, type MessageThread } from "@/lib/room-data";
import { saveBlob, zipName, zipUploads } from "@/lib/upload-zip";
import { uploadKeysIn } from "@/lib/uploads";
import { absoluteUrl, copyText } from "@/lib/clipboard";
import {
  insertIntoComposer,
  messagePath,
  quoteText,
  replyText,
  taskBody,
  taskTitle,
} from "@/lib/message-actions";
import { useCurrentUser } from "@/components/current-user";
import { useKeyAction } from "@/components/keymap-provider";
import { IconButton, iconButtonClass } from "@/components/ui/icon-button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip } from "@/components/ui/tooltip";
import { RawMessageDialog } from "@/components/raw-message-dialog";
import { ReactionPicker, useReact } from "@/components/messages/reactions";

interface Props {
  roomName: string;
  /** The thread the message is drawn in, whose composer Reply and Quote fill. */
  episode?: string | null;
  messageId?: string | null;
  content: string;
  sender: string;
  wire?: Record<string, unknown>;
  /** The emoji already on it, so picking one you put on takes it off. */
  reactions?: MessageReactions[];
  /** Opens the task a message was just made into, on its thread. */
  onOpenThread?: (episode: string) => void;
  /** The message's clock time, shown at the bar's start. */
  time?: string;
  /** In the channel: the thread started from this message, if there is one.
   *  Inside a thread there's no thread of a thread, so neither is passed. */
  thread?: MessageThread | null;
  /** In the channel: starts a thread from this message. */
  threads?: boolean;
}

/** How long a copy button shows its check. */
const COPIED_MS = 1500;

const menuItem =
  "flex w-full items-center gap-2 rounded-md px-2 py-1.5 text-left text-label text-text transition-colors hover:bg-hairline [&_svg]:size-3.5 [&_svg]:text-muted-foreground";

export function MessageActions(props: Props) {
  // Mounted in every row, but only an anchor until the row is hovered or
  // focused: the row is the anchor's parent, and its events are watched here
  // so hovering one message re-renders that message alone.
  const anchor = useRef<HTMLSpanElement>(null);
  const [hovered, setHovered] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);
  const [picking, setPicking] = useState(false);
  useEffect(() => {
    const row = anchor.current?.parentElement;
    if (!row) return;
    const on = () => setHovered(true);
    const off = (e: Event) => {
      // Focus moving within the row (between the bar's buttons) keeps it open.
      if (e instanceof FocusEvent && e.relatedTarget instanceof Node && row.contains(e.relatedTarget)) return;
      if (e.type === "focusout" && row.matches(":hover")) return;
      if (e.type === "mouseleave" && row.contains(document.activeElement)) return;
      setHovered(false);
    };
    row.addEventListener("mouseenter", on);
    row.addEventListener("mouseleave", off);
    row.addEventListener("focusin", on);
    row.addEventListener("focusout", off);
    return () => {
      row.removeEventListener("mouseenter", on);
      row.removeEventListener("mouseleave", off);
      row.removeEventListener("focusin", on);
      row.removeEventListener("focusout", off);
    };
  }, []);

  // Held here rather than in the bar, which goes when the pointer moves off
  // the row, as it does to reach the dialog.
  const [rawOpen, setRawOpen] = useState(false);

  // Text selected in this message swaps the hover bar for the selection's own.
  const [row, setRow] = useState<Element | null>(null);
  useEffect(() => setRow(anchor.current?.parentElement ?? null), []);
  const selection = useSelectionIn(row);

  return (
    <>
      <span ref={anchor} hidden />
      {selection && row ? (
        <SelectionBar {...props} selection={selection} row={row} />
      ) : (hovered || menuOpen || picking) && (
        <Bar
          {...props}
          menuOpen={menuOpen}
          onMenuOpen={setMenuOpen}
          picking={picking}
          onPicking={setPicking}
          onViewRaw={() => setRawOpen(true)}
        />
      )}
      {rawOpen && props.wire && <RawMessageDialog open onClose={() => setRawOpen(false)} message={props.wire} />}
    </>
  );
}

function Bar({
  roomName,
  episode = null,
  messageId,
  content,
  sender,
  wire,
  onOpenThread,
  time,
  thread = null,
  threads = false,
  reactions = [],
  menuOpen,
  onMenuOpen,
  picking,
  onPicking,
  onViewRaw,
}: Props & {
  menuOpen: boolean;
  onMenuOpen: (open: boolean) => void;
  picking: boolean;
  onPicking: (open: boolean) => void;
  onViewRaw: () => void;
}) {
  const { principal } = useCurrentUser();
  const { me, react, failed: reactFailed } = useReact(roomName, messageId);
  const [copied, setCopied] = useState<"text" | "link" | null>(null);
  const [making, setMaking] = useState(false);
  const [taskError, setTaskError] = useState<string | null>(null);
  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(null), COPIED_MS);
    return () => clearTimeout(t);
  }, [copied]);

  const link = messageId ? absoluteUrl(messagePath(roomName, messageId)) : null;

  // A message with several files saves them all, as one zip, from here: taking
  // a copy of a message lives in this bar, and the files under it stay as they are.
  const keys = useMemo(() => uploadKeysIn(content), [content]);
  const { uploads } = useRoomUploads(keys.length > 1 ? roomName : "");
  const files = useMemo(() => keys.flatMap((k) => uploads.filter((u) => u.key === k)), [keys, uploads]);
  const [zipping, setZipping] = useState(false);
  const [zipFailed, setZipFailed] = useState(false);
  const downloadAll = async () => {
    setZipping(true);
    setZipFailed(false);
    try {
      saveBlob(await zipUploads(files), zipName(roomName));
    } catch {
      setZipFailed(true);
    } finally {
      setZipping(false);
    }
  };
  // The bar sits in its message's row, so it says which pane the click is from.
  const bar = useRef<HTMLDivElement>(null);
  const insert = (text: string) => insertIntoComposer({ room: roomName, episode, text, from: bar.current });
  const reply = () => insert(replyText(sender));
  const quote = () => insert(quoteText(content, sender));
  const copy = () => void copyText(content).then(() => setCopied("text"));
  // Bound only while this bar is drawn, which is while its message is hovered.
  useKeyAction("message.reply", reply);
  useKeyAction("message.quote", quote);
  useKeyAction("message.copy", copy);

  // A thread starts empty, named by the hub after the message, and opens where
  // a task's thread opens; the first reply is typed there. The room's list is
  // read again at once, so the line under the message and the open thread's
  // header don't wait for the write's push.
  const revalidate = useRoomRevalidate(roomName);
  const [starting, setStarting] = useState(false);
  const [threadError, setThreadError] = useState<string | null>(null);
  const startThread = async () => {
    if (!messageId) return;
    setStarting(true);
    setThreadError(null);
    try {
      const made = await createThread(roomName, { from: messageId, handle: principal.trim() || "user" });
      revalidate();
      onOpenThread?.(made.episode);
    } catch (e) {
      setThreadError(e instanceof Error ? e.message : "Couldn't start the thread");
    } finally {
      setStarting(false);
    }
  };

  const makeTask = async () => {
    setMaking(true);
    setTaskError(null);
    try {
      const task = await createTask(roomName, {
        title: taskTitle(content),
        content: taskBody(content, sender, link),
        handle: principal.trim() || "user",
      });
      if (task.episode) onOpenThread?.(task.episode);
    } catch (e) {
      setTaskError(e instanceof Error ? e.message : "Couldn't make the task");
    } finally {
      setMaking(false);
    }
  };

  return (
    <div
      ref={bar}
      role="toolbar"
      aria-label="Message actions"
      className="absolute -top-3.5 right-4 z-10 flex items-center gap-px rounded-lg border border-border2 bg-elevated p-0.5 shadow-md"
    >
      {time && <span className="px-1.5 text-micro tabular text-faint">{time}</span>}
      {messageId && (
        <ReactionPicker
          open={picking}
          onOpenChange={onPicking}
          onPick={(emoji) => {
            const found = reactions.find((r) => r.emoji === emoji);
            void react(emoji, !found?.by.includes(me));
          }}
          trigger={
            <Tooltip content={reactFailed ? `Couldn't react: ${reactFailed}` : "Add a reaction"}>
              <PopoverTrigger
                aria-label="Add a reaction"
                className={iconButtonClass("sm", reactFailed ? "size-7 text-red" : "size-7")}
              >
                <SmilePlus />
              </PopoverTrigger>
            </Tooltip>
          }
        />
      )}
      {/* Reply names the sender in the composer, so it's drawn as the @ it
          types; an arrow read as "reply in a thread", which this isn't. */}
      <IconButton label={`Reply to @${sender}`} action="message.reply" className="size-7" onClick={reply}>
        <AtSign />
      </IconButton>
      <IconButton label="Quote" action="message.quote" className="size-7" onClick={quote}>
        <Quote />
      </IconButton>
      {/* What to do with the message next, then what to take from it. */}
      <IconButton
        label={taskError ? `Couldn't make the task: ${taskError}` : "Make a task"}
        className={taskError ? "size-7 text-red" : "size-7"}
        disabled={making}
        onClick={() => void makeTask()}
      >
        {making ? <Loader2 className="animate-spin" /> : <ListPlus />}
      </IconButton>
      {/* A thread is drawn as the app draws one, a speech bubble; with a plus
          to start one, or as it is to open the one this message has. */}
      {threads && messageId && (
        <IconButton
          label={
            thread ? "Open the thread" : threadError ? `Couldn't start the thread: ${threadError}` : "Start a thread"
          }
          className={threadError && !thread ? "size-7 text-red" : "size-7"}
          disabled={starting}
          onClick={() => (thread ? onOpenThread?.(thread.episode) : void startThread())}
        >
          {starting ? <Loader2 className="animate-spin" /> : thread ? <MessageSquare /> : <MessageSquarePlus />}
        </IconButton>
      )}
      <Divider />
      <IconButton
        label={copied === "text" ? "Copied" : "Copy text"}
        action="message.copy"
        className="size-7"
        onClick={copy}
      >
        {copied === "text" ? <Check /> : <Copy />}
      </IconButton>
      {link && (
        <IconButton
          label={copied === "link" ? "Copied" : "Copy link"}
          className="size-7"
          onClick={() => void copyText(link).then(() => setCopied("link"))}
        >
          {copied === "link" ? <Check /> : <Link2 />}
        </IconButton>
      )}
      {files.length > 1 && (
        <IconButton
          label={zipFailed ? "Couldn't download. Try again." : `Download all ${files.length} files`}
          className={zipFailed ? "size-7 text-red" : "size-7"}
          disabled={zipping}
          onClick={() => void downloadAll()}
        >
          {zipping ? <Loader2 className="animate-spin" /> : <Download />}
        </IconButton>
      )}
      <Divider />
      <Popover open={menuOpen} onOpenChange={onMenuOpen}>
        <Tooltip content="More">
          <PopoverTrigger aria-label="More" className={iconButtonClass("sm", "size-7")}>
            <MoreHorizontal />
          </PopoverTrigger>
        </Tooltip>
        <PopoverContent align="end" sideOffset={4} className="w-52 p-1">
          <button
            type="button"
            className={menuItem}
            onClick={() => {
              void copyText(`@${sender}`);
              onMenuOpen(false);
            }}
          >
            <Copy />
            Copy @{sender}
          </button>
          {wire && (
            <button
              type="button"
              className={menuItem}
              onClick={() => {
                onViewRaw();
                onMenuOpen(false);
              }}
            >
              <Braces />
              View raw message
            </button>
          )}
        </PopoverContent>
      </Popover>
    </div>
  );
}

/** How far above the selection the bar sits, in px. */
const SELECTION_GAP = 6;
/** The bar's width: five 28px buttons, a divider and its padding. */
const SELECTION_BAR_WIDTH = 5 * 28 + 4 + 9 + 6;

/**
 * The bar over text selected inside one message: what to do with that part.
 * It sits just above the selection, so it's beside what it acts on, and it
 * keeps the selection while it's clicked.
 */
function SelectionBar({
  roomName,
  episode = null,
  messageId,
  sender,
  onOpenThread,
  selection,
  row,
}: Props & { selection: MessageSelection; row: Element }) {
  const { principal } = useCurrentUser();
  const bar = useRef<HTMLDivElement>(null);
  const [copied, setCopied] = useState(false);
  const [making, setMaking] = useState(false);
  const [taskError, setTaskError] = useState<string | null>(null);
  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), COPIED_MS);
    return () => clearTimeout(t);
  }, [copied]);

  const { text } = selection;
  const link = messageId ? absoluteUrl(messagePath(roomName, messageId)) : null;
  const insert = (value: string) => insertIntoComposer({ room: roomName, episode, text: value, from: bar.current });
  const quote = () => {
    insert(quoteText(text, sender));
    clearSelection();
  };
  // The quote, then an `@` with the cursor after it, so the member list opens.
  const ask = () => {
    insert(`${quoteText(text, sender)}@`);
    clearSelection();
  };
  const copy = () => void copyText(text).then(() => setCopied(true));
  // As one phrase: find would otherwise look for each word, and a word cut by
  // the selection's edge would mark every place its letters appear.
  const find = () => {
    const words = text.replace(/"/g, "").replace(/\s+/g, " ").trim();
    if (bar.current) findText({ text: /\s/.test(words) ? `"${words}"` : words, from: bar.current });
    clearSelection();
  };
  const makeTask = async () => {
    setMaking(true);
    setTaskError(null);
    try {
      const task = await createTask(roomName, {
        title: taskTitle(text),
        content: taskBody(text, sender, link),
        handle: principal.trim() || "user",
      });
      clearSelection();
      if (task.episode) onOpenThread?.(task.episode);
    } catch (e) {
      setTaskError(e instanceof Error ? e.message : "Couldn't make the task");
    } finally {
      setMaking(false);
    }
  };
  useKeyAction("message.quote", quote);
  useKeyAction("message.copy", copy);

  // Above the selection's first line, centered on it, kept inside the row.
  const box = row.getBoundingClientRect();
  const { rect } = selection;
  const half = SELECTION_BAR_WIDTH / 2;
  const left = Math.min(Math.max(rect.left + rect.width / 2 - box.left, half + 8), box.width - half - 8);
  const top = rect.top - box.top - SELECTION_GAP;

  return (
    <div
      ref={bar}
      role="toolbar"
      aria-label="Selection actions"
      // A click here keeps the selection it acts on.
      onMouseDown={(e) => e.preventDefault()}
      style={{ left, top }}
      className="absolute z-10 flex -translate-x-1/2 -translate-y-full items-center gap-px rounded-lg border border-border2 bg-elevated p-0.5 shadow-md"
    >
      <IconButton label="Quote" action="message.quote" className="size-7" onClick={quote}>
        <Quote />
      </IconButton>
      <IconButton label="Ask someone about it" className="size-7" onClick={ask}>
        <AtSign />
      </IconButton>
      <IconButton
        label={taskError ? `Couldn't make the task: ${taskError}` : "Make a task"}
        className={taskError ? "size-7 text-red" : "size-7"}
        disabled={making}
        onClick={() => void makeTask()}
      >
        {making ? <Loader2 className="animate-spin" /> : <ListPlus />}
      </IconButton>
      <Divider />
      <IconButton label="Find in the room" className="size-7" onClick={find}>
        <Search />
      </IconButton>
      <IconButton label={copied ? "Copied" : "Copy"} action="message.copy" className="size-7" onClick={copy}>
        {copied ? <Check /> : <Copy />}
      </IconButton>
    </div>
  );
}

function Divider() {
  return <span aria-hidden className="mx-0.5 h-4 w-px bg-border" />;
}
