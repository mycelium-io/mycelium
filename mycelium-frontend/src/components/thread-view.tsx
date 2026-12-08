// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Eye, ListPlus, ListTodo, Loader2, Maximize2, MessageSquare, Network, Pencil, X } from "lucide-react";
import { KnowledgeGraph } from "@/components/knowledge-graph";
import { TaskMemories } from "@/components/task/task-memories";
import { createThreadTask } from "@/lib/api";
import { memoryHref } from "@/lib/memory-routes";
import {
  useRoomEpisodes,
  useRoomKnowledge,
  useRoomMembers,
  useRoomMemories,
  useRoomMemory,
  useRoomRevalidate,
  useMessageThreadsByEpisode,
} from "@/lib/room-data";
import { threadShortId } from "@/lib/threads";
import { ThreadOrigin } from "@/components/task/thread-origin";
import { Findable } from "@/components/findable";
import { FlowPanel } from "@/components/flow-panel";
import { RunResult } from "@/components/task/run-result";
import { MemoryDetail } from "@/components/memory-detail";
import { MemoryEditor } from "@/components/memory-editor";
import { RoomChatBox } from "@/components/room-chat-box";
import { TaskConversation } from "@/components/task/task-conversation";
import { JumpToLatest } from "@/components/jump-to-latest";
import { useConversationFollow } from "@/components/messages/use-follow-latest";
import { useCurrentUser } from "@/components/current-user";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Tooltip } from "@/components/ui/tooltip";

/** How tall a task body gets in the pane before it clamps. The pane is narrow,
 *  so this is roughly a screenful of prose — enough to read the task, not enough
 *  to bury the conversation under it. */
const BODY_CLAMP_PX = 320;

/** What a thread is a thread *of*, as far as anything can tell. */
export interface ThreadTarget {
  /** The episode URN the conversation is tagged with. */
  episode: string;
  /**
   * The task this thread belongs to, when the room knows. A coordination phase
   * opens its own episode and records no back-link to the task that summoned
   * it, so this is absent for one — the pane says which thread rather than
   * inventing which task.
   */
  title?: string | null;
}

interface Props {
  roomName: string;
  target: ThreadTarget;
  onClose: () => void;
  /** Whether the pane draws its own close button and closes on Esc. Off where
   *  something else closes it, like a tab with its ×. */
  showClose?: boolean;
  /** A `[[wikilink]]` in a thread message opens the memory, same as in chat. */
  onOpenMemory?: (key: string) => void;
  /** Bumped by the room's ⌘F while this thread is in front. */
  findRequest?: number;
}

/**
 * One task's conversation, on its own.
 *
 * A **transient pane**, not a rail: it is here because you opened a row and
 * gone when you close it, and the room keeps no chrome for it in between —
 * the same restraint that keeps skills out of a rail of their own. There is
 * deliberately no "all threads" view either: a thread is reached through the
 * task it belongs to, which is the only place it means anything.
 *
 * The pane composes the shared parts a task has everywhere it is shown: the
 * task itself as {@link MemoryDetail} (or {@link MemoryEditor} when editing),
 * the {@link TaskConversation} below it, and the room's composer pointed at
 * this episode. The read is the conversation's own SWR entry, so opening this
 * never replaces the room's feed with a filtered slice of itself.
 */
export function ThreadView({ roomName, target, onClose, showClose = true, onOpenMemory, findRequest = 0 }: Props) {
  // The task this thread is of, resolved by its episode — the row is the thread,
  // so the pane opens with the task itself (its body and fields) above the
  // conversation about it, the way an issue shows its description over its
  // comments. Absent for a negotiation thread bound to no row.
  // The list names the row; its body is read for this one task alone. A
  // thread started from a message shows that message instead, so it reads no
  // memory of its own.
  const { memories, loading: memoriesLoading } = useRoomMemories(roomName);
  const listed = memories.find(m => m.episode === target.episode) ?? null;
  const messageThread = useMessageThreadsByEpisode(roomName).get(target.episode) ?? null;
  const { memory: task } = useRoomMemory(
    roomName,
    listed && !messageThread ? listed.key : null,
    listed?.version,
  );
  const [makingTask, setMakingTask] = useState(false);
  const [taskError, setTaskError] = useState<string | null>(null);
  const title = target.title || messageThread?.title || null;
  // A run the conductor walked in this thread left a record carrying its
  // flow: the latest one is drawn at the top of the pane, the earlier ones are
  // reachable from it. The floor held on the thread is a live fact off the
  // roster. Nothing extra is drawn for a thread nobody has coordinated in.
  const { episodes } = useRoomEpisodes(roomName);
  const runs = episodes
    .filter(e => e.flow && (e.within === target.episode || e.episode === target.episode))
    .sort((a, b) => (b.updated_at ?? "").localeCompare(a.updated_at ?? ""));
  const run = runs[0] ?? null;
  const { floors } = useRoomMembers(roomName);
  const floor = floors.find(f => f.episode === target.episode) ?? null;
  const { principal } = useCurrentUser();
  const makeTask = async (key: string) => {
    setMakingTask(true);
    setTaskError(null);
    try {
      await createThreadTask(roomName, key, principal.trim() || "user");
      revalidate();
    } catch (e) {
      setTaskError(e instanceof Error ? e.message : "Couldn't make the task");
    } finally {
      setMakingTask(false);
    }
  };
  const revalidate = useRoomRevalidate(roomName);
  const shortId = threadShortId(target.episode) ?? "thread";
  const [isEditing, setIsEditing] = useState(false);
  // What the team learned while working this task: the room's knowledge
  // through its lens, drawn in place of the thread when asked for.
  const knowledge = useRoomKnowledge(roomName);
  const learnedHere =
    listed && !messageThread ? knowledge.memories.filter(m => m.task === listed.key) : [];
  const graph = learnedHere.length > 0 ? knowledge : null;
  const [showGraph, setShowGraph] = useState(false);

  // The conversation owns the read; it hands us its refresh so a send through
  // the composer below can re-read the episode.
  const refreshRef = useRef<(() => void) | null>(null);
  const onReady = useCallback((refresh: () => void) => {
    refreshRef.current = refresh;
  }, []);
  const refresh = useCallback(() => refreshRef.current?.(), []);

  // The pane's one scroll scrolls the conversation the way every message list
  // scrolls. It opens on the task, with its thread below; a thread that is no
  // task's is all conversation, so it opens on the newest reply. Until the
  // room's memories have said which, it is taken to be a task's.
  const [scroller, setScroller] = useState<HTMLDivElement | null>(null);
  const latest = useConversationFollow(scroller, {
    startAt: listed || memoriesLoading ? "start" : "end",
    resetKey: target.episode,
    // Opened again after switching rooms and back, it's where the reader left it.
    remember: `thread\n${roomName}\n${target.episode}`,
  });

  // Esc closes: the pane is transient, so leaving it must be as cheap as
  // opening it was.
  useEffect(() => {
    if (!showClose) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      const el = e.target as HTMLElement | null;
      if (el && /^(INPUT|TEXTAREA|SELECT)$/.test(el.tagName)) return;
      onClose();
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [onClose, showClose]);

  // A thread started from a message is about that message, not a memory to
  // edit: its header files a task from it, or opens the one filed.
  const threadActions = messageThread && (
    <Tooltip
      content={
        messageThread.task
          ? `Open the task: ${messageThread.task.title}`
          : taskError
            ? `Couldn't make the task: ${taskError}`
            : "Make a task"
      }
    >
      <button
        type="button"
        disabled={makingTask}
        onClick={() =>
          messageThread.task ? onOpenMemory?.(messageThread.task.key) : void makeTask(messageThread.key)
        }
        aria-label={messageThread.task ? "Open the task" : "Make a task"}
        className={`grid size-6 place-items-center rounded transition-colors hover:bg-hairline hover:text-text ${taskError ? "text-red" : "text-muted-foreground"}`}
      >
        {makingTask ? (
          <Loader2 className="size-3.5 animate-spin" strokeWidth={1.9} />
        ) : messageThread.task ? (
          <ListTodo className="size-3.5" strokeWidth={1.9} />
        ) : (
          <ListPlus className="size-3.5" strokeWidth={1.9} />
        )}
      </button>
    </Tooltip>
  );

  // Edit the task in place, and open it as a tab of its own, only where the
  // pane is a task (a negotiation thread is no memory to edit or open).
  const taskActions = messageThread ? threadActions : listed && (
    <>
      {graph && (
        <Tooltip content={showGraph ? "Show the thread" : "Show the graph"}>
          <button
            type="button"
            aria-pressed={showGraph}
            onClick={() => setShowGraph(v => !v)}
            aria-label={showGraph ? "Show the thread" : "Show the graph"}
            className={`grid size-6 place-items-center rounded transition-colors hover:bg-hairline hover:text-text ${showGraph ? "bg-hairline text-text" : "text-muted-foreground"}`}
          >
            <Network className="size-3.5" strokeWidth={1.9} />
          </button>
        </Tooltip>
      )}
      {/* A plain toggle with a revalidate on save: the pane is narrow and
          transient, so it keeps less chrome than the full page does. */}
      <Tooltip content={isEditing ? "View task" : "Edit task"}>
        <button
          type="button"
          onClick={() => setIsEditing(v => !v)}
          aria-label={isEditing ? "View task" : "Edit task"}
          className="grid size-6 place-items-center rounded text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
        >
          {isEditing ? <Eye className="size-3.5" strokeWidth={1.9} /> : <Pencil className="size-3.5" strokeWidth={1.9} />}
        </button>
      </Tooltip>
      {/* Room to work: open the task as a tab of the room, where the rest of
          its memories open. */}
      <Tooltip content="Open the task">
        {onOpenMemory ? (
          <button
            type="button"
            onClick={() => {
              onOpenMemory(listed.key);
              onClose();
            }}
            aria-label="Open the task"
            className="grid size-6 place-items-center rounded text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
          >
            <Maximize2 className="size-3.5" strokeWidth={1.9} />
          </button>
        ) : (
          <Link
            href={memoryHref(roomName, listed.key)}
            aria-label="Open task full screen"
            className="grid size-6 place-items-center rounded text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
          >
            <Maximize2 className="size-3.5" strokeWidth={1.9} />
          </Link>
        )}
      </Tooltip>
    </>
  );

  return (
    <section
      aria-label={`Thread ${shortId}`}
      data-thread={target.episode}
      // min-w-0 + overflow-hidden so the pane shrinks to its panel track rather
      // than letting content set a floor and spill under the inspector rail —
      // the same bounding the room surface has. Without it a wide message or a
      // long metadata value pushes the whole section past its right edge.
      className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden bg-bg"
    >
      {/* A pane on its own names itself. In a tab, the tab already does, and a
          second icon and title under it read as the same element twice: the
          task's actions join its version line instead. */}
      {showClose && (
        <header className="flex h-8 shrink-0 items-center gap-2 border-b border-border bg-surface px-3">
          <MessageSquare className="size-3.5 shrink-0 text-accent" strokeWidth={1.9} />
          {/* The title gets the width; the thread's id is its tooltip, for the
              rare reader who needs it. */}
          <span className="min-w-0 truncate text-label text-text" title={title ? `${title} · ${shortId}` : undefined}>
            {title || `Thread ${shortId}`}
          </span>
          <span className="ml-auto flex items-center gap-2">
            {taskActions}
            <Tooltip content="Close (Esc)">
              <button
                type="button"
                onClick={onClose}
                aria-label="Close thread"
                className="grid size-6 place-items-center rounded text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
              >
                <X className="size-3.5" strokeWidth={1.9} />
              </button>
            </Tooltip>
          </span>
        </header>
      )}

      {task && isEditing ? (
        // The editor owns its own scroll; it replaces the body and stands in
        // for the conversation while a save is in flight.
        <div className="min-h-0 flex-1 overflow-y-auto">
          <MemoryEditor
            key={task.key}
            memory={task}
            roomName={roomName}
            actor={principal}
            named
            onSaved={() => {
              revalidate();
              setIsEditing(false);
            }}
            onCancel={() => setIsEditing(false)}
          />
        </div>
      ) : graph && showGraph ? (
        <>
          {!showClose && (
            <div className="flex h-8 shrink-0 items-center justify-end gap-2 border-b border-border px-3">{taskActions}</div>
          )}
          <KnowledgeGraph tasks={graph.tasks} memories={graph.memories} lens={listed!.key} onOpen={onOpenMemory} />
        </>
      ) : (
        // The task's body over its conversation, in one scroll. The body is
        // clamped rather than boxed: a long task fades under an Expand button
        // instead of taking a scrollbar of its own, so the wheel does one thing
        // everywhere in the pane. A negotiation thread bound to no row is all
        // conversation.
        // ⌘F finds in the task and its conversation as drawn; History searches
        // every message said in this thread, and a hit scrolls to its reply.
        <Findable
          request={findRequest}
          label="Find in this thread"
          history={{
            kind: "messages",
            room: roomName,
            scope: `thread:${target.episode}`,
            about: "Every match in this thread",
            onOpenHit: hit =>
              scroller
                ?.querySelector(`[data-event-id="${CSS.escape(hit.message.id)}"]`)
                ?.scrollIntoView({ block: "center", behavior: "smooth" }),
          }}
          className="min-h-0 flex-1"
          contentClassName="relative flex flex-col"
        >
          <ScrollArea className="min-h-0 flex-1" viewportRef={setScroller}>
            <RunResult roomName={roomName} episode={target.episode} />
            {run && (
              <div className="border-b border-border">
                <FlowPanel episode={run} floor={floor} earlier={runs.slice(1)} onOpenMemory={onOpenMemory} />
              </div>
            )}
            {messageThread && (
              <div className="flex items-start border-b border-border">
                <div className="min-w-0 flex-1">
                  <ThreadOrigin roomName={roomName} from={messageThread.from} onOpenMemory={onOpenMemory} />
                </div>
                {!showClose && <span className="flex items-center gap-2 px-3 py-2">{taskActions}</span>}
              </div>
            )}
            {task && (
              <div className="border-b border-border">
                <MemoryDetail
                  memory={task}
                  roomName={roomName}
                  variant="rail"
                  onNavigate={onOpenMemory}
                  collapseBodyAt={BODY_CLAMP_PX}
                  actions={showClose ? undefined : taskActions}
                />
              </div>
            )}
            {graph && listed && (
              <TaskMemories
                memories={learnedHere}
                onOpen={onOpenMemory}
                onGraph={() => setShowGraph(true)}
              />
            )}
            <TaskConversation
              roomName={roomName}
              episode={target.episode}
              onOpenMemory={onOpenMemory}
              onReady={onReady}
              onRows={latest.onRows}
            />
          </ScrollArea>
          {!latest.atBottom && latest.hasRows && <JumpToLatest unread={latest.unread} onClick={latest.jump} />}
        </Findable>
      )}

      <RoomChatBox
        roomName={roomName}
        episode={target.episode}
        threadLabel={title || shortId}
        onSent={refresh}
      />
    </section>
  );
}
