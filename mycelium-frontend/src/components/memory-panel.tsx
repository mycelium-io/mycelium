// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Brain,
  ChevronRight,
  Folder,
  FolderOpen,
  FileText,
  AlertCircle,
  Network,
  X,
  Search,
  Loader2,
  Copy,
  Link2,
  Maximize2,
  Pencil,
  Plus,
  SquareTerminal,
  Trash2,
} from "lucide-react";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { memoryCommand, taskCommand } from "@/lib/agent-command";
import { requestMemoryEdit } from "@/lib/memory-edit-request";
import { kindOf, notEditable } from "@/lib/memory-kinds";
import {
  ContextMenu,
  ContextMenuContent,
  ContextMenuItem,
  ContextMenuSeparator,
  ContextMenuTrigger,
} from "@/components/ui/context-menu";
import { absoluteUrl, copyText } from "@/lib/clipboard";
import {
  MEMORIES_MAX,
  deleteMemory,
  searchMemories,
  type MemorySummary,
  type MemorySearchResult,
} from "@/lib/api";
import { useRoomKnowledge, useRoomMemories, useRoomRevalidate } from "@/lib/room-data";
import { openCount } from "@/lib/knowledge";
import { KnowledgeRows } from "@/components/task/task-memories";
import { memoryGraphHref, memoryHref } from "@/lib/memory-routes";
import { expandedPathsForKey } from "@/lib/memory-panel-nav";
import { MemoryPreviewCard, type PreviewAnchor } from "@/components/memory-preview-card";
import { memoryValueText } from "@/lib/memory-preview";
import { EmptyNote, EmptyState } from "@/components/empty-state";
import { Skeleton } from "@/components/ui/skeleton";
import { FadeScroll } from "@/components/ui/fade-scroll";
import { Tooltip } from "@/components/ui/tooltip";
import { NewMemoryDialog } from "@/components/new-memory-dialog";
import { HubFileItems } from "@/components/hub-file-items";
import { Button } from "@/components/ui/button";

/** The folder a key sits in, so a new memory starts beside the one that's open. */
function folderOf(key: string | null): string {
  const slash = key?.lastIndexOf("/") ?? -1;
  return key && slash > 0 ? key.slice(0, slash) : "context";
}

interface TreeNode {
  name: string;
  path: string;
  memory?: MemorySummary;
  children: TreeNode[];
}

interface Props {
  roomName: string;
  masId?: string | null;
  /** A memory key to open, arrived at from search. */
  focusKey?: string | null;
  onFocusConsumed?: () => void;
  /** Select and reveal a memory by key (e.g. a chat `[[wikilink]]` was clicked).
   *  The nonce lets the same key re-open after the reader has browsed elsewhere. */
  focusMemory?: { key: string; nonce: number } | null;
  /** Open a memory in the room's tabs, where every memory is read
   *  (`MemoryView`). The panel is the list and search; `focusMemory` only
   *  reveals a memory in the tree. */
  onOpenMemory: (key: string) => void;
  /** The memory open in the room's tabs, marked in the tree. */
  activeKey?: string | null;
}

function buildTree(memories: MemorySummary[]): TreeNode[] {
  const root: TreeNode = { name: "", path: "", children: [] };

  for (const mem of memories) {
    const parts = mem.key.split("/");
    let node = root;
    for (let i = 0; i < parts.length; i++) {
      const part = parts[i];
      const path = parts.slice(0, i + 1).join("/");
      let child = node.children.find(c => c.name === part);
      if (!child) {
        child = { name: part, path, children: [] };
        node.children.push(child);
      }
      if (i === parts.length - 1) child.memory = mem;
      node = child;
    }
  }

  const sort = (nodes: TreeNode[]) => {
    nodes.sort((a, b) => {
      const aFolder = a.children.length > 0;
      const bFolder = b.children.length > 0;
      if (aFolder !== bFolder) return aFolder ? -1 : 1;
      return a.name.localeCompare(b.name);
    });
    for (const n of nodes) sort(n.children);
  };
  sort(root.children);

  return root.children;
}

// Every memory-bearing node below this one — the count a collapsed folder shows,
// so its weight is legible without expanding it.
function countMemories(node: TreeNode): number {
  let n = 0;
  for (const child of node.children) {
    if (child.memory) n += 1;
    n += countMemories(child);
  }
  return n;
}

// Every folder path in the tree — used to seed the collapsed set so the panel
// opens folded to its top-level namespaces rather than fully expanded.
function folderPaths(nodes: TreeNode[], into: Set<string> = new Set()): Set<string> {
  for (const node of nodes) {
    if (node.children.length > 0) {
      into.add(node.path);
      folderPaths(node.children, into);
    }
  }
  return into;
}

// Filename for a memory leaf, with its extension. Keys usually omit it (they're
// stored as markdown); a structured value with no `text` field is really JSON.
// A key that already carries an extension is shown as-is.
function fileName(node: TreeNode): string {
  if (node.name.includes(".")) return node.name;
  return `${node.name}.${node.memory?.structured ? "json" : "md"}`;
}

const ROW_H = 22; // px, matches vscode compact density
const INDENT = 12; // px per depth level
const PEEK_DELAY = 350; // ms of hover intent before the preview card opens

/**
 * A memory's right-click menu in the tree: open it to read or edit, open its
 * full page (a right-click replaces the browser's own "open in new tab"), copy
 * it as a key, a `[[link]]`, a page link or the command an agent runs to read
 * it, and delete it, after asking.
 */
function MemoryRowMenu({
  roomName,
  memory,
  onOpen,
  children,
}: {
  roomName: string;
  memory: MemorySummary | null;
  onOpen: (mem: MemorySummary) => void;
  children: React.ReactElement;
}) {
  const router = useRouter();
  const [deleting, setDeleting] = useState(false);
  if (!memory) return children;
  const href = memoryHref(roomName, memory.key);
  // A memory with a thread is a task: an agent reads its conversation too.
  const command = memory.episode ? taskCommand(roomName, memory.key) : memoryCommand(roomName, memory.key);
  return (
    <>
      <ContextMenu>
        <ContextMenuTrigger>{children}</ContextMenuTrigger>
        <ContextMenuContent>
          <ContextMenuItem icon={FileText} onClick={() => onOpen(memory)}>
            Open
          </ContextMenuItem>
          {/* A kind nobody edits here gets no Edit; its view says why. */}
          {notEditable(kindOf(memory.key)) === null && (
            <ContextMenuItem
              icon={Pencil}
              onClick={() => {
                requestMemoryEdit(memory.key);
                onOpen(memory);
              }}
            >
              Edit
            </ContextMenuItem>
          )}
          <ContextMenuItem icon={Maximize2} onClick={() => router.push(href)}>
            Open full page
          </ContextMenuItem>
          <ContextMenuSeparator />
          <ContextMenuItem icon={Copy} onClick={() => void copyText(memory.key)}>
            Copy key
          </ContextMenuItem>
          <ContextMenuItem icon={Link2} onClick={() => void copyText(`[[${memory.key}]]`)}>
            Copy as [[link]]
          </ContextMenuItem>
          <ContextMenuItem icon={Link2} onClick={() => void copyText(absoluteUrl(href))}>
            Copy page link
          </ContextMenuItem>
          <ContextMenuItem icon={SquareTerminal} onClick={() => void copyText(command)}>
            Copy command for an agent
          </ContextMenuItem>
          <ContextMenuSeparator />
          <HubFileItems file={{ kind: "memory", room: roomName, key: memory.key }} />
          <ContextMenuSeparator />
          <ContextMenuItem icon={Trash2} destructive onClick={() => setDeleting(true)}>
            Delete…
          </ContextMenuItem>
        </ContextMenuContent>
      </ContextMenu>
      <DeleteMemoryDialog roomName={roomName} memoryKey={deleting ? memory.key : null} onClose={() => setDeleting(false)} />
    </>
  );
}

/** Asks before a memory is deleted, since a delete can't be undone from here. */
function DeleteMemoryDialog({
  roomName,
  memoryKey,
  onClose,
}: {
  roomName: string;
  memoryKey: string | null;
  onClose: () => void;
}) {
  const revalidate = useRoomRevalidate(roomName);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const remove = async () => {
    if (!memoryKey) return;
    setBusy(true);
    setError(null);
    try {
      await deleteMemory(roomName, memoryKey);
      revalidate();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : "Couldn't delete it");
    } finally {
      setBusy(false);
    }
  };
  return (
    <Dialog open={memoryKey !== null} onOpenChange={(open) => !open && onClose()}>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Delete this memory?</DialogTitle>
          <DialogDescription>
            <span className="font-mono text-text">{memoryKey}</span> is removed for everyone in{" "}
            <span className="font-mono">{roomName}</span>. Links to it stop resolving.
          </DialogDescription>
        </DialogHeader>
        {error && <p role="alert" className="text-label text-red">{error}</p>}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button variant="destructive" onClick={() => void remove()} disabled={busy}>
            {busy && <Loader2 className="size-3 animate-spin" />}
            Delete
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

interface TreeRowsProps {
  roomName: string;
  nodes: TreeNode[];
  depth: number;
  collapsed: Set<string>;
  onToggle: (path: string) => void;
  onSelect: (mem: MemorySummary) => void;
  selectedKey: string | null;
  onPeek: (mem: MemorySummary, row: HTMLElement) => void;
  onPeekEnd: () => void;
  /** Paths on the way to a find-file match. When set, anything not in it is
   *  dimmed (the row stays put and clickable, just faded). Null = no filter. */
  activePaths: Set<string> | null;
}

function TreeRows({
  roomName,
  nodes,
  depth,
  collapsed,
  onToggle,
  onSelect,
  selectedKey,
  onPeek,
  onPeekEnd,
  activePaths,
}: TreeRowsProps) {
  return (
    <>
      {nodes.map(node => {
        const isFolder = node.children.length > 0;
        const isOpen = isFolder && !collapsed.has(node.path);
        const isSelected = selectedKey === node.path;
        const dimmed = activePaths !== null && !activePaths.has(node.path);
        const paddingLeft = 8 + depth * INDENT;

        return (
          <div key={node.path}>
            <MemoryRowMenu roomName={roomName} memory={node.memory ?? null} onOpen={onSelect}>
            <div
              style={{ paddingLeft, height: ROW_H }}
              onMouseEnter={e => node.memory && onPeek(node.memory, e.currentTarget)}
              onMouseLeave={onPeekEnd}
              onFocus={e => node.memory && onPeek(node.memory, e.currentTarget)}
              onBlur={onPeekEnd}
              // A row off screen skips layout and paint, so a room with
              // hundreds of memories open costs only the rows in view. The
              // placeholder is ROW_H, the row's fixed height, so the scrollbar
              // doesn't move as rows come into view.
              className={`flex w-full items-center gap-1.5 pr-3 transition-[color,background,opacity]
                [content-visibility:auto] [contain-intrinsic-block-size:auto_22px]
                ${dimmed ? "opacity-35" : ""}
                ${isSelected ? "bg-accent/15 text-text" : "hover:bg-muted text-muted-foreground hover:text-text"}`}
            >
              {/* chevron — separate click target so it only toggles */}
              <button
                onClick={() => isFolder && onToggle(node.path)}
                className="flex-shrink-0 w-3 flex items-center justify-center"
                tabIndex={isFolder ? 0 : -1}
              >
                {isFolder && (
                  <ChevronRight
                    size={11}
                    className={`text-faint transition-transform ${isOpen ? "rotate-90" : ""}`}
                  />
                )}
              </button>

              {/* icon + name — clicking opens the memory (or toggles folder if no memory) */}
              <button
                onClick={() => node.memory ? onSelect(node.memory) : isFolder && onToggle(node.path)}
                className="flex items-center gap-1.5 min-w-0 flex-1 text-left"
              >
                <span className="flex-shrink-0">
                  {isFolder
                    ? isOpen
                      ? <FolderOpen size={14} className="text-accent" />
                      : <Folder size={14} className="text-accent opacity-70" />
                    : <FileText size={13} className="text-faint" />
                  }
                </span>

                <span className="font-mono text-[11.5px] leading-none truncate min-w-0">
                  {isFolder ? node.name : fileName(node)}
                </span>

                  {isFolder && node.memory && (
                  <span className="flex-shrink-0 w-1 h-1 rounded-full bg-accent opacity-60" />
                )}
              </button>

              {/* skill tag — a skill is just a skills/… memory, flagged here */}
              {node.memory && !isFolder && node.memory.key.startsWith("skills/") && (
                <span className="flex-shrink-0 rounded-sm border border-accent/30 bg-accent/10 px-1 text-[9px] font-medium leading-tight text-accent">
                  skill
                </span>
              )}

              {isFolder && (
                <span className="flex-shrink-0 font-mono text-[10px] tabular text-faint">
                  {countMemories(node)}
                </span>
              )}

              {node.memory && !isFolder && (
                <span className="flex-shrink-0 font-mono text-[10px] tabular text-faint">
                  v{node.memory.version}
                </span>
              )}
            </div>
            </MemoryRowMenu>

            {isOpen && (
              <TreeRows
                roomName={roomName}
                nodes={node.children}
                depth={depth + 1}
                collapsed={collapsed}
                onToggle={onToggle}
                onSelect={onSelect}
                selectedKey={selectedKey}
                onPeek={onPeek}
                onPeekEnd={onPeekEnd}
                activePaths={activePaths}
              />
            )}
          </div>
        );
      })}
    </>
  );
}

export function MemoryPanel({
  roomName,
  focusKey = null,
  onFocusConsumed,
  focusMemory,
  onOpenMemory,
  activeKey = null,
}: Props) {
  const [searchQuery, setSearchQuery] = useState("");
  // Find-file: a live, client-side filter on the key path — the plain "I know the
  // name" complement to the semantic Search below it.
  const [nameFilter, setNameFilter] = useState("");
  const [searchResults, setSearchResults] = useState<MemorySearchResult[] | null>(null);
  const [searching, setSearching] = useState(false);
  const [searchError, setSearchError] = useState<string | null>(null);
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [peek, setPeek] = useState<{ memory: MemorySummary; anchor: PreviewAnchor } | null>(null);
  const [adding, setAdding] = useState(false);
  const paneRef = useRef<HTMLDivElement>(null);
  const peekTimer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Hovering a row opens a preview card after a beat of hover intent. It is
  // anchored to the pane's left edge rather than the row, so it never covers
  // the list the reader is scanning.
  const endPeek = useCallback(() => {
    if (peekTimer.current) {
      clearTimeout(peekTimer.current);
      peekTimer.current = null;
    }
    setPeek(null);
  }, []);

  const startPeek = useCallback((memory: MemorySummary, row: HTMLElement) => {
    if (peekTimer.current) clearTimeout(peekTimer.current);
    peekTimer.current = setTimeout(() => {
      const rect = row.getBoundingClientRect();
      const pane = paneRef.current?.getBoundingClientRect();
      setPeek({
        memory,
        anchor: {
          top: rect.top,
          height: rect.height,
          paneLeft: pane?.left ?? rect.left,
        },
      });
    }, PEEK_DELAY);
  }, []);

  useEffect(() => endPeek, [endPeek]);

  // Picking a memory opens it in the room's tabs; the panel only lists.
  const selectMemory = useCallback(
    (m: { key: string }) => {
      endPeek();
      onOpenMemory(m.key);
    },
    [endPeek, onOpenMemory],
  );

  // The tree revalidates when a memory write reaches the room, so it needs no
  // refresh prop.
  const { memories, loading } = useRoomMemories(roomName);

  // The folders open first. What the team learned on its tasks (facts,
  // findings, dead ends), newest first, is a click away as Findings.
  const knowledge = useRoomKnowledge(roomName);
  const learned = useMemo(
    () => [...knowledge.memories].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt)),
    [knowledge.memories],
  );
  const stillOpen = openCount(knowledge.memories);
  const [view, setView] = useState<"folders" | "findings">("folders");
  const shownView = learned.length > 0 ? view : "folders";

  const revealKeyInTree = useCallback((key: string, clearSearch = false) => {
    if (clearSearch) setSearchResults(null);
    setCollapsed(prev => {
      const next = new Set(prev);
      for (const path of expandedPathsForKey(key)) next.delete(path);
      return next;
    });
  }, []);

  // Open a memory by key and reveal it in the tree. The room's tab says for
  // itself when a key names no memory.
  const openMemoryByKey = useCallback(
    (key: string) => {
      revealKeyInTree(key, true);
      onOpenMemory(key);
    },
    [revealKeyInTree, onOpenMemory],
  );

  // Arriving from search: open the named memory and reveal its folder.
  useEffect(() => {
    if (!focusKey) return;
    // A one-shot request from outside, so acting on it here is the point.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    openMemoryByKey(focusKey);
    onFocusConsumed?.();
  }, [focusKey, onFocusConsumed, openMemoryByKey]);

  const handleSearch = async () => {
    if (!searchQuery.trim()) { setSearchResults(null); setSearchError(null); return; }
    setSearching(true);
    setSearchError(null);
    try {
      setSearchResults(await searchMemories(roomName, searchQuery));
    } catch (err) {
      setSearchError(err instanceof Error ? err.message : "Search failed");
      setSearchResults(null);
    } finally {
      setSearching(false);
    }
  };

  const tree = useMemo(() => buildTree(memories), [memories]);

  // Find-file, dim style: the tree stays whole and in place; matches keep their
  // ink while everything else fades. `activePaths` is every path on the way to a
  // match — the matched keys plus their ancestor folders — so a match is never
  // dimmed and never hidden behind a folded parent. Null when no filter is set.
  const trimmedFilter = nameFilter.trim().toLowerCase();
  const activePaths = useMemo(() => {
    if (!trimmedFilter) return null;
    const paths = new Set<string>();
    for (const m of memories) {
      if (!m.key.toLowerCase().includes(trimmedFilter)) continue;
      const parts = m.key.split("/");
      for (let i = 0; i < parts.length; i++) paths.add(parts.slice(0, i + 1).join("/"));
    }
    return paths;
  }, [memories, trimmedFilter]);
  const matchCount = useMemo(
    () => (trimmedFilter ? memories.filter(m => m.key.toLowerCase().includes(trimmedFilter)).length : 0),
    [memories, trimmedFilter],
  );

  // While filtering, fold every folder that leads to no match and open every one
  // that does, so matches are revealed without disturbing the reader's own
  // expansion when they clear the filter.
  const filterCollapsed = useMemo(() => {
    if (!activePaths) return null;
    const collapsedSet = new Set<string>();
    for (const path of folderPaths(tree)) if (!activePaths.has(path)) collapsedSet.add(path);
    return collapsedSet;
  }, [activePaths, tree]);

  // Open folded: seed every folder into the collapsed set the first time
  // memories arrive, so the panel starts as a scannable list of namespaces
  // rather than a fully-expanded wall. Seeded during render (not in an effect) so
  // the expanded tree never paints for a frame before it folds. Only seeds once —
  // later folder toggles and search reveals own the set from then on.
  const [collapseSeeded, setCollapseSeeded] = useState(false);
  if (!collapseSeeded && memories.length > 0) {
    setCollapseSeeded(true);
    setCollapsed(folderPaths(tree));
  }

  // A chat `[[wikilink]]` (or any external focus request) has already opened
  // the memory in the room's tabs; the tree reveals it. The nonce re-fires the
  // same key on a repeat click.
  useEffect(() => {
    if (!focusMemory?.key) return;
    // A one-shot request from outside (the nonce): revealing is the response.
    // eslint-disable-next-line react-hooks/set-state-in-effect
    revealKeyInTree(focusMemory.key, true);
  }, [focusMemory, revealKeyInTree]);

  const toggleNs = useCallback((path: string) =>
    setCollapsed(prev => {
      const next = new Set(prev);
      if (next.has(path)) next.delete(path); else next.add(path);
      return next;
    }), []);

  return (
    <div ref={paneRef} className="flex flex-col h-full overflow-hidden">
      <div className="flex h-8 flex-shrink-0 items-center gap-1 px-3 text-micro tabular text-muted-foreground">
        {/* A count, not a control: it sits back behind the actions beside it,
            on one line however narrow the rail. */}
        <span className="min-w-0 truncate text-faint">
          {/* At the cap the room may hold more: say these are the newest, and that ↵ search reaches the rest. */}
          {memories.length >= MEMORIES_MAX
            ? `Newest ${MEMORIES_MAX.toLocaleString()} memories (↵ searches them all)`
            : `${memories.length.toLocaleString()} ${memories.length === 1 ? "memory" : "memories"}`}
        </span>
        {stillOpen > 0 && (
          <span className="ml-1.5 flex-shrink-0 whitespace-nowrap text-accent">{stillOpen} open</span>
        )}
        <Tooltip content="What the team learned, by what came from what">
          <Link
            href={memoryGraphHref(roomName)}
            className="ml-auto inline-flex h-6 flex-shrink-0 items-center gap-1 rounded px-1.5 transition-colors hover:bg-hairline hover:text-text"
          >
            <Network className="size-3.5" />
            Graph
          </Link>
        </Tooltip>
        <Tooltip content="Write a new memory">
          <Button variant="ghost" size="xs" onClick={() => setAdding(true)}>
            <Plus className="size-3" /> Add
          </Button>
        </Tooltip>
      </div>
      <NewMemoryDialog
        open={adding}
        onOpenChange={setAdding}
        roomName={roomName}
        initialFolder={folderOf(activeKey)}
        onCreated={openMemoryByKey}
      />

      {/* One field for both ways of finding a memory: typing narrows the tree
          by name as you go, Enter searches by meaning. */}
      <div className="px-2 pb-1">
        <div className="flex h-7 items-center gap-2 rounded px-1.5 transition-colors focus-within:bg-bg hover:bg-hairline">
          {searching ? (
            <Loader2 className="size-3.5 flex-shrink-0 animate-spin text-accent" />
          ) : (
            <Search className="size-3.5 flex-shrink-0 text-faint" />
          )}
          <input
            id="memory-find-file"
            aria-label="Filter memories by name, or press Enter to search by meaning"
            className="min-w-0 flex-1 bg-transparent text-label text-text placeholder:text-faint focus:outline-none"
            placeholder="Filter, or ↵ to search by meaning"
            value={searchQuery}
            onChange={e => {
              setSearchQuery(e.target.value);
              setNameFilter(e.target.value);
            }}
            onKeyDown={e => {
              if (e.key === "Enter") void handleSearch();
              if (e.key === "Escape") {
                setSearchQuery("");
                setNameFilter("");
                setSearchResults(null);
              }
            }}
          />
          {trimmedFilter && !searchResults && (
            <span className="flex-shrink-0 text-micro tabular text-faint">
              {matchCount} {matchCount === 1 ? "match" : "matches"}
            </span>
          )}
          {searchQuery && (
            <button
              onClick={() => {
                setSearchQuery("");
                setNameFilter("");
                setSearchResults(null);
              }}
              aria-label="Clear"
              className="flex-shrink-0 rounded p-0.5 text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
            >
              <X className="size-3" />
            </button>
          )}
        </div>
        {searchError && (
          <p role="alert" className="mt-1 flex items-center gap-1.5 px-1.5 text-micro text-red">
            <AlertCircle className="size-3.5 flex-shrink-0" />
            {searchError}
          </p>
        )}
      </div>

      <FadeScroll className="flex-1 border-t border-border" onScroll={endPeek}>

        {/* Search results — flat list with similarity scores */}
        {searchResults && (
          <div className="border-b border-border bg-accent-soft">
            <div className="flex items-center gap-2 px-4 py-2 border-b border-border">
              <span className="text-label text-muted-foreground">
                <span className="text-text font-semibold tabular">{searchResults.length}</span> results
              </span>
              <button
                onClick={() => setSearchResults(null)}
                className="ml-auto text-label text-muted-foreground hover:text-accent transition-colors"
              >
                Clear
              </button>
            </div>
            {searchResults.length === 0 && (
              <EmptyNote className="px-4 py-2.5">No memories match. Try other words, or fewer of them.</EmptyNote>
            )}
            {searchResults.map((r, i) => (
              <button
                key={i}
                onClick={() => selectMemory(r.memory)}
                className="block w-full text-left px-4 py-2.5 border-b border-border last:border-b-0 transition-colors hover:bg-hairline"
              >
                <div className="flex items-baseline gap-2 mb-1">
                  <span className="font-mono text-label text-accent truncate">{r.memory.key}</span>
                  <span className="text-micro tabular ml-auto text-muted-foreground">
                    {(r.similarity * 100).toFixed(0)}% match
                  </span>
                </div>
                <p className="text-label text-muted-foreground line-clamp-2 leading-snug">
                  {memoryValueText(r.memory.value)}
                </p>
              </button>
            ))}
          </div>
        )}

        {/* The folders, or what the team learned newest first, unless the
            reader is filtering by name, which is the folders' job. */}
        {!searchResults && learned.length > 0 && (
          <div className="flex h-7 items-center gap-1 px-2 text-micro">
            {(["folders", "findings"] as const).map(v => (
              <button
                key={v}
                type="button"
                aria-pressed={shownView === v}
                onClick={() => setView(v)}
                className={`flex h-5 items-center rounded px-1.5 transition-colors hover:bg-hairline ${
                  shownView === v ? "bg-hairline text-text" : "text-muted-foreground"
                }`}
              >
                {v === "findings" ? "Findings" : "Folders"}
              </button>
            ))}
          </div>
        )}
        {!searchResults && !trimmedFilter && shownView === "findings" && (
          <div className="px-1 py-1">
            <KnowledgeRows memories={learned} onOpen={openMemoryByKey} compact />
          </div>
        )}

        {/* File tree */}
        {!searchResults && (trimmedFilter || shownView === "folders") && (
          <div className="py-1">
            {loading ? (
              ["w-24", "w-32", "w-20", "w-28"].map((w, i) => (
                <div key={i} className="flex items-center gap-1.5 pr-3" style={{ height: ROW_H, paddingLeft: 8 }}>
                  <Skeleton className="size-3 rounded-sm" />
                  <Skeleton className={`h-2.5 ${w}`} />
                </div>
              ))
            ) : memories.length === 0 ? (
              <EmptyState
                size="sm"
                icon={Brain}
                title="No memories yet"
                description="Decisions, context, and status land here as the room works."
              />
            ) : (
              <TreeRows
                roomName={roomName}
                nodes={tree}
                depth={0}
                collapsed={filterCollapsed ?? collapsed}
                onToggle={toggleNs}
                onSelect={selectMemory}
                selectedKey={activeKey}
                onPeek={startPeek}
                onPeekEnd={endPeek}
                activePaths={activePaths}
              />
            )}
          </div>
        )}
      </FadeScroll>

      {peek && <MemoryPreviewCard room={roomName} memory={peek.memory} anchor={peek.anchor} />}
    </div>
  );
}
