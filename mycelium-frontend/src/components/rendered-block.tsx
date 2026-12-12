// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * A frozen `mycelium-render` block, drawn where its fence was: the command
 * and its type, what it printed, and a byline saying where and when it ran.
 * The app runs nothing. A fence the CLI hasn't frozen yet shows its source.
 *
 * Drawn like the memory view's code blocks, at the same density, with the
 * tree's columns fixed so its rows line up whatever a bar's length.
 */

import { createContext, useContext, useState, type ReactNode } from "react";
import { ChevronDown } from "lucide-react";
import {
  bylineOf,
  countOf,
  findFrozen,
  foldWord,
  gitTreeData,
  statusWord,
  testRunData,
  totalsWord,
  treeRows,
  weightOf,
  type FrozenBlock,
  type GitTreeData,
  type TestRunData,
} from "@/lib/rendered-blocks";
import { cn } from "@/lib/utils";

const FrozenBlocksContext = createContext<readonly FrozenBlock[]>([]);

/** The memory's frozen blocks, for the fences inside to find theirs. */
export function FrozenBlocks({ blocks, children }: { blocks: readonly FrozenBlock[]; children: ReactNode }) {
  return <FrozenBlocksContext.Provider value={blocks}>{children}</FrozenBlocksContext.Provider>;
}

/** Rows a block shows before the rest folds. */
export const FOLD_AT = { tree: 14, tail: 6 } as const;

/** The widest a size bar draws, in px. */
const BAR_MAX = 96;

function when(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime())
    ? iso
    : d.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23" });
}

function Frame({ command, type, children, foot }: { command: string; type: string; children: ReactNode; foot?: ReactNode }) {
  return (
    <figure className="not-prose my-2 overflow-hidden rounded-lg border border-border bg-surface" aria-label={`${type}: ${command}`}>
      <figcaption className="flex items-baseline justify-between gap-3 border-b border-border px-3 py-1.5 font-mono text-micro text-faint">
        <span className="min-w-0 break-words">$ {command}</span>
        <span className="shrink-0 text-accent">{type}</span>
      </figcaption>
      {children}
      {foot}
    </figure>
  );
}

function Byline({ children }: { children: ReactNode }) {
  // Not a <p>: the memory view gives those margins of their own.
  return <div className="border-t border-border px-3 py-1.5 font-mono text-[11px] leading-snug text-faint">{children}</div>;
}

function More({ hidden, open, onToggle }: { hidden: number; open: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      aria-expanded={open}
      onClick={onToggle}
      className="flex w-full items-center gap-1 px-3 py-1 text-left font-mono text-[11px] text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
    >
      <ChevronDown aria-hidden className={cn("size-3 transition-transform", open && "rotate-180")} />
      {open ? "Fewer lines" : `${hidden} more ${hidden === 1 ? "line" : "lines"}`}
    </button>
  );
}

function GitTree({ data }: { data: GitTreeData }) {
  const [open, setOpen] = useState(false);
  const rows = treeRows(data.files);
  const heaviest = Math.max(1, ...data.files.map(weightOf));
  const shown = open ? rows : rows.slice(0, FOLD_AT.tree);
  const hidden = rows.length - FOLD_AT.tree;
  return (
    <>
      {/* One grid for every row, so the columns line up whatever a name's or
          a bar's length. The names' column is as wide as the longest, and a
          narrow pane scrolls the tree sideways rather than overlapping it. */}
      <div className="overflow-x-auto py-1.5">
        <div
          className="grid items-center gap-x-2.5 whitespace-nowrap pr-3 font-mono text-[12px] leading-[22px]"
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
                <span
                  className={r.test ? "text-faint" : "text-text"}
                  style={{ paddingLeft: 12 + r.depth * 18 }}
                  title={r.file.from ? `Renamed from ${r.file.from}` : r.file.path}
                >
                  {r.name}
                </span>
                <span
                  className={cn(
                    "text-right text-[11px]",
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
      {(data.folded?.length || data.totals) && (
        <div className="flex flex-wrap items-baseline justify-between gap-x-4 border-t border-border px-3 py-1.5 font-mono text-[11px] leading-snug text-faint">
          {data.folded && data.folded.length > 0 && (
            <span title={data.folded.flatMap((g) => g.files).join("\n")}>
              Folded {data.folded.map(foldWord).join(", ")}
            </span>
          )}
          {data.totals && <span className="ml-auto">{totalsWord(data.totals)}</span>}
        </div>
      )}
    </>
  );
}

function TestRun({ data, exit }: { data: TestRunData; exit?: number | null }) {
  const [open, setOpen] = useState(false);
  const tail = data.tail ?? [];
  const shown = open ? tail : tail.slice(-FOLD_AT.tail);
  const hidden = tail.length - FOLD_AT.tail;
  const failed = typeof exit === "number" && exit !== 0;
  return (
    <>
      {hidden > 0 && <More hidden={hidden} open={open} onToggle={() => setOpen((v) => !v)} />}
      {shown.length > 0 && (
        <div className="overflow-x-auto py-1.5 font-mono text-[12px] leading-[20px] text-muted-foreground">
          {shown.map((line, i) => (
            <div key={i} className="whitespace-pre px-3">
              {line}
            </div>
          ))}
        </div>
      )}
      <div
        className={cn(
          "px-3 py-1.5 font-mono text-[12px]",
          shown.length > 0 && "border-t border-border",
          failed ? "text-red" : "text-green",
        )}
      >
        {data.summary}
      </div>
    </>
  );
}

/** A block the CLI froze, or its source until it does. */
export function RenderedBlock({ block }: { block: FrozenBlock }) {
  const byline = <Byline>{bylineOf(block, when)}</Byline>;
  if (block.type === "git-tree") {
    const data = gitTreeData(block.data);
    if (data) {
      return (
        <Frame command={block.command} type={block.type} foot={byline}>
          <GitTree data={data} />
        </Frame>
      );
    }
  }
  if (block.type === "test-run") {
    const data = testRunData(block.data);
    if (data) {
      return (
        <Frame command={block.command} type={block.type} foot={byline}>
          <TestRun data={data} exit={block.facts.exit_code} />
        </Frame>
      );
    }
  }
  // A type the app doesn't draw yet: its plain-text form, as the TUI shows it.
  return (
    <Frame command={block.command} type={block.type} foot={byline}>
      {/* Not a <pre>: the memory view styles those as boxes of their own. */}
      <div className="overflow-x-auto whitespace-pre px-3 py-1.5 font-mono text-[12px] text-muted-foreground">
        {block.text ?? ""}
      </div>
    </Frame>
  );
}

/** A `mycelium-render` fence: its frozen block when there is one, else its
 *  source with a quiet note that it hasn't been rendered. */
export function RenderFence({ source }: { source: string }) {
  const blocks = useContext(FrozenBlocksContext);
  const frozen = findFrozen(blocks, source);
  if (frozen) return <RenderedBlock block={frozen} />;
  return (
    <figure className="not-prose my-2 overflow-hidden rounded-lg border border-border bg-surface" aria-label="A block not rendered yet">
      <div className="overflow-x-auto whitespace-pre px-3 py-2 font-mono text-micro text-text">{source}</div>
      <figcaption className="border-t border-border px-3 py-1.5 font-mono text-[11px] text-faint">Not rendered yet</figcaption>
    </figure>
  );
}
