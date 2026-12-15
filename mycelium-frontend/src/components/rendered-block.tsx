// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * A memory's `mycelium-render` blocks, drawn where their fences were.
 *
 * A frozen block (`git-tree`, `git-diff`, `git-show`, `git-log`, `test-run`)
 * shows only what the run found, a faint age, and "exit 1" in red when it
 * failed. A plain label from the content goes on top where the block needs
 * one (an excerpt's path, a log's range). The command, the type and where,
 * when and by whom it ran are in the details behind the age, on hover or
 * focus, as the TUI keeps them under Details in a block's menu. The app runs
 * nothing, and a fence the CLI hasn't frozen yet shows its source.
 *
 * A `check` or `follow-up` has no command: the agent writes it and a reader
 * acts on it. Ticking a check, or filing a follow-up's task, saves a new
 * version of the memory at the version the reader saw, so what they did is
 * attributed and kept in its history.
 *
 * Drawn like the memory view's code blocks, at the same density, with
 * columns fixed so rows line up whatever a name's or a bar's length.
 */

import { createContext, useContext, useState, type ReactNode } from "react";
import { ArrowUpRight, ChevronDown, ChevronRight } from "lucide-react";
import { usePrincipal } from "@/components/current-user";
import { ApiError, createTask, writeFields } from "@/lib/api";
import {
  STATE_KEY,
  argumentOf,
  blockStatesOf,
  captionOf,
  countOf,
  detailsOf,
  failedExit,
  findFrozen,
  foldWord,
  gitDiffData,
  gitLogData,
  gitShowData,
  gitTreeData,
  githubLinks,
  interactiveOf,
  stateFor,
  statusWord,
  testRunData,
  totalsWord,
  treeRows,
  weightOf,
  withState,
  type BlockState,
  type DiffFile,
  type FrozenBlock,
  type GitLogData,
  type GitShowData,
  type GitTreeData,
  type InteractiveBlock,
  type TestRunData,
} from "@/lib/rendered-blocks";
import { relativeTime, useNow } from "@/lib/relative-time";
import { useRoomRevalidate } from "@/lib/room-data";
import { cn } from "@/lib/utils";
import { Tooltip } from "@/components/ui/tooltip";
import { AgentTag } from "@/components/agent-opener";
import { CodeTools, useCodeWrap } from "@/components/ui/code-block";

/** The memory a check is ticked in or a follow-up filed from. */
export interface BlocksMemory {
  key: string;
  value: unknown;
  content_text?: string;
  version: number;
  meta?: Record<string, unknown> | null;
}

interface BlocksContext {
  blocks: readonly FrozenBlock[];
  states: readonly BlockState[];
  room?: string;
  memory?: BlocksMemory;
  onOpen?: (key: string) => void;
}

const FrozenBlocksContext = createContext<BlocksContext>({ blocks: [], states: [] });

/** The memory's blocks, for the fences inside to find theirs. With `room`
 *  and `memory`, its checks can be ticked and its follow-ups filed. */
export function FrozenBlocks({
  blocks,
  room,
  memory,
  onOpen,
  children,
}: {
  blocks: readonly FrozenBlock[];
  room?: string;
  memory?: BlocksMemory;
  onOpen?: (key: string) => void;
  children: ReactNode;
}) {
  return (
    <FrozenBlocksContext.Provider value={{ blocks, states: blockStatesOf(memory?.meta), room, memory, onOpen }}>
      {children}
    </FrozenBlocksContext.Provider>
  );
}

/** Rows a block shows before the rest folds. */
export const FOLD_AT = { tree: 14, tail: 6, excerpt: 24, log: 10 } as const;

/** The widest a size bar draws, in px. */
const BAR_MAX = 96;

function when(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
}

/** A frozen block's box. It shows only what the run found; the command and
 *  everything about the run are in its details, behind the age. */
function Frame({ block, children }: { block: FrozenBlock; children: ReactNode }) {
  return (
    <figure className="not-prose my-2 overflow-hidden rounded-lg border border-border bg-surface" aria-label={`${block.type}: ${captionOf(block)}`}>
      {children}
    </figure>
  );
}

/** A plain label from the content, for a block that needs one to make sense:
 *  an excerpt's path, a log's range. Never the command. The age sits at its
 *  right, so a block with a label needs no last row just for that. */
function Label({ block, children }: { block: FrozenBlock; children: ReactNode }) {
  return (
    <div className="flex items-baseline gap-3 border-b border-border px-3 py-1 font-mono text-micro text-muted-foreground">
      <span className="min-w-0 flex-1 break-all">{children}</span>
      <span className="shrink-0 text-faint">
        <Details block={block} />
      </span>
    </div>
  );
}

/** The block's last row: what ends its content (totals, a test's summary) on
 *  the left, and on the right a red exit code when the run failed, then the
 *  faint age. Hovering or focusing the age shows the block's details. */
function Foot({ block, children, age = true }: { block: FrozenBlock; children?: ReactNode; age?: boolean }) {
  const exit = failedExit(block);
  // A labeled block shows its age on the label, so it needs this row only for
  // something of its own to say.
  if (!age && !children && exit === null) return null;
  // Not a <p>: the memory view gives those margins of their own.
  return (
    <div className="flex flex-wrap items-baseline gap-x-4 border-t border-border px-3 py-1.5 font-mono text-micro leading-snug text-faint">
      {children}
      <span className="ml-auto flex items-baseline gap-3">
        {exit !== null && <span className="text-red">exit {exit}</span>}
        {age && <Details block={block} />}
      </span>
    </div>
  );
}

/** A part of a block that opens on GitHub: the accent, since it's a link, with
 *  its own text kept. Without an address (no repository recorded) it's that
 *  text alone, in whatever `className` gives it. */
function GitHubLink({ href, className, title, children }: { href: string | null; className?: string; title?: string; children: ReactNode }) {
  if (!href) {
    return (
      <span className={className} title={title}>
        {children}
      </span>
    );
  }
  return (
    <a
      href={href}
      target="_blank"
      rel="noopener noreferrer"
      title={title ? `${title} on GitHub` : "Open on GitHub"}
      // A block's rows of SHAs and names stay calm: underlined on hover only,
      // over the memory body's underline for its links.
      className={cn(className, "text-accent! no-underline! hover:underline!")}
    >
      {children}
    </a>
  );
}

function Details({ block }: { block: FrozenBlock }) {
  const now = useNow();
  const ms = block.facts.at ? Date.parse(block.facts.at) || 0 : 0;
  const rows = detailsOf(block, when);
  const gh = githubLinks(block.facts);
  const hrefFor = (label: string) =>
    label === "Commit" && block.facts.head ? gh.commit(block.facts.head) : label === "Branch" ? gh.branch() : null;
  return (
    <Tooltip
      side="top"
      align="end"
      className="max-w-96 whitespace-normal p-2"
      content={
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-3 gap-y-0.5 font-mono text-micro">
          {rows.map(([label, value]) => (
            <div key={label} className="contents">
              <dt className="text-muted-foreground">{label}</dt>
              <dd className="break-words text-text">
                <GitHubLink href={hrefFor(label)}>{value}</GitHubLink>
              </dd>
            </div>
          ))}
        </dl>
      }
    >
      {/* It shows the details and goes nowhere, so it doesn't change on hover or
          take a pointer; it's a button only so the keyboard can reach it. */}
      <button type="button" className="cursor-default rounded-sm text-faint">
        {ms ? relativeTime(ms, now) : "Details"}
      </button>
    </Tooltip>
  );
}

function More({ hidden, open, onToggle }: { hidden: number; open: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      aria-expanded={open}
      onClick={onToggle}
      className="flex w-full items-center gap-1 px-3 py-1 text-left font-mono text-micro text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
    >
      <ChevronDown aria-hidden className={cn("size-3 transition-transform", open && "rotate-180")} />
      {open ? "Fewer lines" : `${hidden} more ${hidden === 1 ? "line" : "lines"}`}
    </button>
  );
}

function GitTree({ data, block }: { data: GitTreeData; block: FrozenBlock }) {
  const [open, setOpen] = useState(false);
  const rows = treeRows(data.files);
  const heaviest = Math.max(1, ...data.files.map(weightOf));
  const shown = open ? rows : rows.slice(0, FOLD_AT.tree);
  const hidden = rows.length - FOLD_AT.tree;
  const gh = githubLinks(block.facts);
  return (
    <>
      {/* One grid for every row, so the columns line up whatever a name's or
          a bar's length. The names' column is as wide as the longest, and a
          narrow pane scrolls the tree sideways rather than overlapping it. */}
      <div className="overflow-x-auto py-1.5">
        <div
          className="grid items-center gap-x-2.5 whitespace-nowrap pr-3 font-mono text-micro leading-5"
          // The bars' column gives way first in a narrow pane, before the tree scrolls.
          style={{ gridTemplateColumns: `minmax(max-content, 1fr) auto auto minmax(28px, ${BAR_MAX}px)` }}
        >
          {shown.map((r, i) =>
            r.kind === "dir" ? (
              <div key={`d${i}`} className="col-span-full pl-3 text-muted-foreground">
                {r.path}
              </div>
            ) : (
              <div key={`f${i}`} className="contents">
                <span style={{ paddingLeft: 12 + r.depth * 18 }}>
                  {/* A deleted file isn't there at the block's commit, so it has no page. */}
                  <GitHubLink
                    href={r.file.status === "deleted" ? null : gh.file(r.file.path)}
                    className={r.test ? "text-faint" : "text-text"}
                    title={r.file.from ? `Renamed from ${r.file.from}` : r.file.path}
                  >
                    {r.name}
                  </GitHubLink>
                </span>
                <span
                  className={cn(
                    "text-right text-micro",
                    r.file.status === "added" ? "text-green" : r.file.status === "deleted" ? "text-red" : "text-faint",
                  )}
                >
                  {statusWord(r.file.status)}
                </span>
                <span className="text-right tabular text-muted-foreground">{countOf(r.file)}</span>
                <span className="flex" aria-hidden>
                  <span
                    className="h-1.5 rounded-full bg-accent/70"
                    style={{ width: `${Math.max(3, Math.round((weightOf(r.file) / heaviest) * 100))}%` }}
                  />
                </span>
              </div>
            ),
          )}
        </div>
      </div>
      {hidden > 0 && <More hidden={hidden} open={open} onToggle={() => setOpen((v) => !v)} />}
      <Foot block={block}>
        {data.totals && <span>{totalsWord(data.totals)}</span>}
        {data.folded && data.folded.length > 0 && (
          <span title={data.folded.flatMap((g) => g.files).join("\n")}>Folded {data.folded.map(foldWord).join(", ")}</span>
        )}
      </Foot>
    </>
  );
}

function TestRun({ data, block }: { data: TestRunData; block: FrozenBlock }) {
  const [open, setOpen] = useState(false);
  const tail = data.tail ?? [];
  const shown = open ? tail : tail.slice(-FOLD_AT.tail);
  const hidden = tail.length - FOLD_AT.tail;
  const failed = failedExit(block) !== null;
  const [wrap, flip] = useCodeWrap();
  return (
    <>
      {hidden > 0 && <More hidden={hidden} open={open} onToggle={() => setOpen((v) => !v)} />}
      {shown.length > 0 && (
        <div className={cn(codeArea(wrap), "py-1.5 font-mono text-micro leading-5 text-muted-foreground")}>
          {shown.map((line, i) => (
            <div key={i} className={cn("px-3", wrap ? "whitespace-pre-wrap break-words" : "whitespace-pre")}>
              {line}
            </div>
          ))}
          <CodeTools text={tail.join("\n")} wrap={wrap} onWrap={flip} />
        </div>
      )}
      <Foot block={block}>
        <span className={failed ? "text-red" : "text-green"}>{data.summary}</span>
      </Foot>
    </>
  );
}

/** Line numbers' column: old and new for a diff, one for an excerpt. */
const NUM = "w-9 shrink-0 select-none pr-2 text-right text-faint";

/** A line of code beside its numbers. Whole, the row is as wide as its line
 *  and the block scrolls sideways. Wrapped, the text wraps beside the gutter,
 *  so a wrapped line's continuation has no number of its own. */
const codeRow = (wrap: boolean) => (wrap ? "flex" : "flex min-w-max whitespace-pre");
const codeText = (wrap: boolean) => (wrap ? "min-w-0 flex-1 whitespace-pre-wrap break-words pr-3" : "pr-3");
/** The code area of a block: scrolls sideways only when its lines are whole. */
const codeArea = (wrap: boolean) => cn("group/code relative", !wrap && "overflow-x-auto");

function DiffFileRows({ file, startOpen, href }: { file: DiffFile; startOpen: boolean; href: string | null }) {
  const [open, setOpen] = useState(startOpen);
  const [wrap, flip] = useCodeWrap();
  const sign = (kind: string) => (kind === "add" ? "+" : kind === "del" ? "-" : " ");
  return (
    <div className="border-b border-border last:border-b-0">
      {/* The row opens the file's lines, so its page on GitHub is a link of its own beside it. */}
      <div className="flex items-center">
        <button
          type="button"
          aria-expanded={open}
          onClick={() => setOpen((v) => !v)}
          disabled={file.hunks.length === 0}
          className="flex min-w-0 flex-1 items-center gap-2.5 px-3 py-1 text-left font-mono text-micro leading-5 transition-colors enabled:hover:bg-hairline"
          title={file.from ? `Renamed from ${file.from}` : file.path}
        >
          <ChevronRight
            aria-hidden
            className={cn("size-3 shrink-0 text-faint transition-transform", open && "rotate-90", file.hunks.length === 0 && "invisible")}
          />
          <span className="min-w-0 flex-1 truncate text-text">{file.path}</span>
          <span
            className={cn(
              "shrink-0 text-micro",
              file.status === "added" ? "text-green" : file.status === "deleted" ? "text-red" : "text-faint",
            )}
          >
            {statusWord(file.status)}
          </span>
          <span className="w-16 shrink-0 text-right tabular text-muted-foreground">{countOf(file)}</span>
        </button>
        {href && (
          <Tooltip content="Open on GitHub">
            <a
              href={href}
              target="_blank"
              rel="noopener noreferrer"
              aria-label={`${file.path} on GitHub`}
              className="mr-1.5 flex size-5 shrink-0 items-center justify-center rounded-sm text-faint transition-colors hover:bg-hairline hover:text-accent"
            >
              <ArrowUpRight aria-hidden className="size-3" />
            </a>
          </Tooltip>
        )}
      </div>
      {open && (
        <div className={cn(codeArea(wrap), "pb-1 font-mono text-micro leading-5")}>
          {file.hunks.map((h, i) => (
            <div key={i}>
              <div className={cn("px-3 text-faint", wrap ? "whitespace-pre-wrap break-words" : "whitespace-pre")}>{h.header}</div>
              {h.lines.map((l, j) => (
                <div
                  key={j}
                  className={cn(
                    codeRow(wrap),
                    l.kind === "add" && "bg-green/10 text-green",
                    l.kind === "del" && "bg-red/10 text-red",
                    l.kind === "ctx" && "text-muted-foreground",
                  )}
                >
                  <span className={NUM}>{l.old ?? ""}</span>
                  <span className={NUM}>{l.new ?? ""}</span>
                  <span className="w-3 shrink-0 select-none">{l.kind === "add" ? "+" : l.kind === "del" ? "−" : " "}</span>
                  <span className={codeText(wrap)}>{l.text}</span>
                </div>
              ))}
            </div>
          ))}
          {/* Copy gives the file's hunks as a unified diff. */}
          <CodeTools
            text={file.hunks.map((h) => [h.header, ...h.lines.map((l) => sign(l.kind) + l.text)].join("\n")).join("\n")}
            wrap={wrap}
            onWrap={flip}
          />
        </div>
      )}
    </div>
  );
}

/** A diff, folded to a row per file. A one-file diff starts open. */
function GitDiff({ data, block }: { data: NonNullable<ReturnType<typeof gitDiffData>>; block: FrozenBlock }) {
  const gh = githubLinks(block.facts);
  return (
    <>
      <div>
        {data.files.map((f) => (
          <DiffFileRows
            key={f.path}
            file={f}
            startOpen={data.files.length === 1}
            href={f.status === "deleted" ? null : gh.file(f.path)}
          />
        ))}
      </div>
      <Foot block={block}>{data.totals && <span>{totalsWord(data.totals)}</span>}</Foot>
    </>
  );
}

/** A file's lines at a commit, with their real line numbers. */
function GitShow({ data, block }: { data: GitShowData; block: FrozenBlock }) {
  const [open, setOpen] = useState(false);
  const shown = open ? data.lines : data.lines.slice(0, FOLD_AT.excerpt);
  const hidden = data.lines.length - FOLD_AT.excerpt;
  const [wrap, flip] = useCodeWrap();
  return (
    <>
      {/* The commit and the lines are in the details; the numbers down the side say which lines. */}
      <Label block={block}>
        <GitHubLink href={githubLinks(block.facts).file(data.path, data.lines[0]?.n)}>{data.path}</GitHubLink>
      </Label>
      <div className={cn(codeArea(wrap), "py-1 font-mono text-micro leading-5 text-muted-foreground")}>
        {shown.map((l) => (
          <div key={l.n} className={codeRow(wrap)}>
            <span className={NUM}>{l.n}</span>
            <span className={codeText(wrap)}>{l.text}</span>
          </div>
        ))}
        <CodeTools text={data.lines.map((l) => l.text).join("\n")} wrap={wrap} onWrap={flip} />
      </div>
      {hidden > 0 && <More hidden={hidden} open={open} onToggle={() => setOpen((v) => !v)} />}
      <Foot block={block} age={false} />
    </>
  );
}

/** Commits, one a line: short SHA, subject, and who made it. */
function GitLog({ data, block }: { data: GitLogData; block: FrozenBlock }) {
  const [open, setOpen] = useState(false);
  const shown = open ? data.commits : data.commits.slice(0, FOLD_AT.log);
  const hidden = data.commits.length - FOLD_AT.log;
  const range = argumentOf(block.source, "range");
  const left = data.total && data.total > data.commits.length ? data.total - data.commits.length : 0;
  const gh = githubLinks(block.facts);
  return (
    <>
      {range && (
        <Label block={block}>
          <GitHubLink href={gh.range(range)}>{range}</GitHubLink>
        </Label>
      )}
      <div className="overflow-x-auto py-1">
        <div className="grid items-baseline gap-x-3 whitespace-nowrap px-3 font-mono text-micro leading-5" style={{ gridTemplateColumns: "auto minmax(0, 1fr) auto" }}>
          {shown.map((c) => (
            <div key={c.sha} className="contents">
              {/* The commit on GitHub, or plain when the block has no repository:
                  nothing on a block looks like a link unless it is one. */}
              <GitHubLink href={gh.commit(c.sha)} className="text-muted-foreground" title={c.sha}>
                {c.sha.slice(0, 7)}
              </GitHubLink>
              <span className="truncate text-text" title={c.subject}>
                {c.subject}
              </span>
              <span className="text-right text-muted-foreground" title={c.handle ? c.author : undefined}>
                {c.handle ? <AgentTag handle={c.handle} /> : c.author}
              </span>
            </div>
          ))}
        </div>
      </div>
      {hidden > 0 && <More hidden={hidden} open={open} onToggle={() => setOpen((v) => !v)} />}
      <Foot block={block} age={!range}>
        {/* The CLI keeps the first commits of a long range; say how many it left out. */}
        {left > 0 && <span>{left} more {left === 1 ? "commit" : "commits"} in the range</span>}
      </Foot>
    </>
  );
}

/** A block the CLI froze, or its source until it does. */
export function RenderedBlock({ block }: { block: FrozenBlock }) {
  const frame = (body: ReactNode) => <Frame block={block}>{body}</Frame>;
  if (block.type === "git-tree") {
    const data = gitTreeData(block.data);
    if (data) return frame(<GitTree data={data} block={block} />);
  }
  if (block.type === "git-diff") {
    const data = gitDiffData(block.data);
    if (data) return frame(<GitDiff data={data} block={block} />);
  }
  if (block.type === "git-show") {
    const data = gitShowData(block.data);
    if (data) return frame(<GitShow data={data} block={block} />);
  }
  if (block.type === "git-log") {
    const data = gitLogData(block.data);
    if (data) return frame(<GitLog data={data} block={block} />);
  }
  if (block.type === "test-run") {
    const data = testRunData(block.data);
    if (data) return frame(<TestRun data={data} block={block} />);
  }
  // A type the app doesn't draw yet, or a run that failed with no data: its
  // plain-text form, as the TUI shows it.
  return frame(
    <>
      <PlainText text={block.text ?? ""} />
      <Foot block={block} />
    </>,
  );
}

/** A block's plain-text form, wrapping as the reader's code does. Not a
 *  `<pre>`: the memory view styles those as boxes of their own. */
function PlainText({ text }: { text: string }) {
  const [wrap, flip] = useCodeWrap();
  return (
    <div className={codeArea(wrap)}>
      <div className={cn("px-3 py-1.5 font-mono text-micro text-muted-foreground", wrap ? "whitespace-pre-wrap break-words" : "whitespace-pre")}>
        {text}
      </div>
      <CodeTools text={text} wrap={wrap} onWrap={flip} />
    </div>
  );
}

/** Records what a reader did to one block, as a new version of the memory at
 *  the version they saw. It writes only the readers' state, so the text and
 *  the frozen blocks stay as they are. `next` works out the change; it may
 *  do something first, like filing the task. */
function useRecordState(source: string) {
  const { room, memory, states } = useContext(FrozenBlocksContext);
  const me = usePrincipal() || "user";
  const revalidate = useRoomRevalidate(room ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const canSave = !!room && !!memory;
  /** `onConflict` says what to do once the memory has moved on: the block
   *  fetches the new version itself, so the reader acts again right here. */
  const record = async (
    next: () => Promise<Partial<Omit<BlockState, "source">>> | Partial<Omit<BlockState, "source">>,
    onConflict: string,
  ) => {
    if (!room || !memory || busy) return;
    setBusy(true);
    setError(null);
    try {
      const change = await next();
      await writeFields(room, {
        key: memory.key,
        handle: me,
        fields: { [STATE_KEY]: withState(states, source, change) },
        base_version: memory.version,
      });
      revalidate();
    } catch (err) {
      if (err instanceof ApiError && err.status === 409) {
        // Fetch the version it moved on to, so the next try is made against it.
        revalidate();
        setError(`This memory changed while you read it. ${onConflict}`);
      } else {
        setError(err instanceof Error ? err.message : String(err));
      }
    } finally {
      setBusy(false);
    }
  };
  return { record, error, busy, canSave, me };
}

function Interactive({ label, children, foot }: { label: string; children: ReactNode; foot?: ReactNode }) {
  return (
    <figure className="not-prose my-2 overflow-hidden rounded-lg border border-border bg-surface" aria-label={label}>
      {children}
      {foot}
    </figure>
  );
}

/** A box for a named reader. Only they can tick it, or untick their own tick. */
function Check({ block, source }: { block: InteractiveBlock; source: string }) {
  const { states, memory } = useContext(FrozenBlocksContext);
  const { record, error, busy, canSave, me } = useRecordState(source);
  const checked = stateFor(states, source)?.checked ?? null;
  // Whoever can tick it can untick it, and the memory's history keeps both.
  const theirs = !block.for || block.for === me;
  const disabled = !canSave || busy || !theirs;
  return (
    <Interactive label={`Check for ${block.for || "anyone"}`}>
      <label className={cn("flex items-start gap-2.5 px-3 py-2", !disabled && "cursor-pointer")}>
        <input
          type="checkbox"
          checked={checked !== null}
          disabled={disabled}
          onChange={(e) => {
            const tick = e.target.checked;
            // A tick records the version the reader was looking at; unticking takes it away.
            void record(
              () => ({
                checked: tick ? { by: me, at: new Date().toISOString(), version: memory?.version ?? 0 } : null,
              }),
              "Read it again, then tick it.",
            );
          }}
          title={theirs ? undefined : `For @${block.for}`}
          className="mt-1 size-3.5 shrink-0 accent-[var(--accent)]"
        />
        <span className="min-w-0 flex-1">
          <span className={cn("text-label", checked ? "text-muted-foreground line-through" : "text-text")}>{block.text}</span>
          <span className="block font-mono text-micro text-faint">
            {checked ? (
              <>
                Checked by <AgentTag handle={checked.by} /> on {when(checked.at)}
              </>
            ) : block.for ? (
              <>
                For <AgentTag handle={block.for} />
              </>
            ) : (
              "For anyone"
            )}
          </span>
          {error && <span className="block text-micro text-red">{error}</span>}
        </span>
      </label>
    </Interactive>
  );
}

/** Work for someone to pick up. Filing it makes the task once, and the block
 *  then links to it. */
function FollowUp({ block, source }: { block: InteractiveBlock; source: string }) {
  const { states, room, onOpen } = useContext(FrozenBlocksContext);
  const { record, error, busy, canSave, me } = useRecordState(source);
  const filed = stateFor(states, source)?.filed ?? null;
  // The task this reader just made, kept so a mark the hub refused can be tried
  // again without filing a second task.
  const [made, setMade] = useState<string | null>(null);
  const file = () =>
    void record(
      async () => {
        // The task first, then its key on the block, so it can't be filed twice.
        let key = made;
        if (!key) {
          const task = await createTask(room!, {
            title: block.text,
            handle: me,
            ...(block.detail ? { content: block.detail } : {}),
            ...(block.for ? { assignee: block.for } : {}),
          });
          key = task.key;
          setMade(key);
        }
        return { filed: { key, by: me, at: new Date().toISOString() } };
      },
      // By the time this shows, the task exists: marking it is all that's left.
      "Press Mark as filed to mark it now.",
    );
  const taskLink = (key: string) => (
    <button type="button" onClick={() => onOpen?.(key)} className="break-all text-accent hover:underline">
      {key}
    </button>
  );
  return (
    <Interactive label={`Follow-up for ${block.for || "anyone"}`}>
      <div className="flex items-center gap-3 px-3 py-2">
        <span className="min-w-0 flex-1">
          <span className="text-label text-text">{block.text}</span>
          {block.detail && <span className="block text-label text-muted-foreground">{block.detail}</span>}
          <span className="block font-mono text-micro text-faint">
            {filed ? (
              <>
                Filed as {taskLink(filed.key)} by <AgentTag handle={filed.by} /> on {when(filed.at)}
              </>
            ) : made ? (
              // The task exists but the block doesn't say so yet: say where it
              // is, so nobody files it again.
              <>Filed as {taskLink(made)}. It isn&apos;t marked on this block yet.</>
            ) : block.for ? (
              <>
                For <AgentTag handle={block.for} />
              </>
            ) : (
              "For anyone"
            )}
          </span>
          {error && <span className="block text-micro text-red">{error}</span>}
        </span>
        {!filed && (
          <button
            type="button"
            onClick={file}
            disabled={!canSave || busy}
            className="shrink-0 rounded-md border border-border px-2.5 py-0.5 text-label text-text transition-colors enabled:hover:bg-hairline disabled:opacity-50"
          >
            {made ? "Mark as filed" : "File"}
          </button>
        )}
      </div>
    </Interactive>
  );
}

/** A `mycelium-render` fence: its frozen block when there is one, a check or
 *  follow-up (which never has one), else its source with a quiet note that it
 *  hasn't been rendered. */
export function RenderFence({ source }: { source: string }) {
  const { blocks } = useContext(FrozenBlocksContext);
  const frozen = findFrozen(blocks, source);
  if (frozen) return <RenderedBlock block={frozen} />;
  const interactive = interactiveOf(source);
  if (interactive?.type === "check") return <Check block={interactive} source={source} />;
  if (interactive?.type === "follow-up") return <FollowUp block={interactive} source={source} />;
  return (
    <figure className="not-prose my-2 overflow-hidden rounded-lg border border-border bg-surface" aria-label="A block not rendered yet">
      <div className="overflow-x-auto whitespace-pre px-3 py-2 font-mono text-micro text-text">{source}</div>
      <figcaption className="border-t border-border px-3 py-1.5 font-mono text-micro text-faint">Not rendered yet</figcaption>
    </figure>
  );
}
