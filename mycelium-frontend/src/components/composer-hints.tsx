// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * The hints drawn over a text input that has a grammar: what the word being
 * typed can be, and the shape of what is being written with the part under the
 * cursor lit. The chat composer draws them for `@`, `[[`, `/` and commands; the
 * channel's find bar draws the same two for its `field:value` search, so a
 * person who has learned one has learned both.
 */

import { Kbd, KbdChord } from "@/components/ui/kbd";
import type { MentionMode } from "@/lib/mentions";
import { cn } from "@/lib/utils";

/** A normalized popover row, so rendering is uniform across every source. */
export interface Candidate {
  /** Stable React key. */
  id: string;
  /** The full token written into the input on select, e.g. `@bob`, `[[decisions/db]]`, `from:avery`. */
  insert: string;
  /** Part of a word (a folder, a field name): inserted without the trailing space, so completing goes on. */
  open?: boolean;
  /** Monospace accent label (the token itself), or a person's name. */
  primary: string;
  /** The label is a person's name, set as text rather than as a token. */
  named?: boolean;
  /** Dim qualifier (adapter, "memory", "skill"). */
  secondary: string;
  /** Optional trailing description. */
  tertiary?: string;
  /** A member mid-turn, which a plain `@` reaches only when its turn ends. */
  working?: boolean;
  /** What to insert instead to interrupt it (`@!name`), offered beside the row. */
  interrupt?: string;
}

/**
 * One grid for every row, so the names share a column and what each does
 * starts at the same place whatever the name's length; the kind (command,
 * skill, the argument) sits quietly at the right edge, and only when the rows
 * differ in it — five rows all saying "command" is noise.
 */
export function CandidateList({
  candidates,
  highlight,
  onPick,
  onHover,
  label,
  dense = false,
  mode = null,
  pickKeys = false,
}: {
  candidates: Candidate[];
  highlight: number;
  onPick: (candidate: Candidate) => void;
  onHover: (index: number) => void;
  label?: string;
  /** Tighter rows, for a list scanned at a glance (emoji). */
  dense?: boolean;
  /** What the mention being typed does, when it isn't a plain `@`. */
  mode?: MentionMode | null;
  /** The `@` list: a footer names the keys that pick a mention's form. */
  pickKeys?: boolean;
}) {
  const mixedKinds = new Set(candidates.map((c) => c.secondary)).size > 1;
  return (
    <div
      aria-label={label}
      className="grid grid-cols-[auto_minmax(0,1fr)_auto] overflow-hidden rounded-xl border border-border bg-elevated p-1 shadow-xl"
    >
      {/* The composer says the mode aloud from a live region of its own,
          which exists before the mode turns on, as a live region must. */}
      {mode && (
        <div
          data-testid="mention-mode"
          className="col-span-full flex items-baseline gap-2 px-2.5 pt-1 pb-1.5 text-micro"
        >
          <span
            className={cn(
              "font-semibold uppercase tracking-wide",
              mode.tone === "warn" ? "text-yellow" : "text-muted-foreground",
            )}
          >
            {mode.label}
          </span>
          <span className="text-muted-foreground">{mode.about}</span>
        </div>
      )}
      {candidates.map((c, i) => (
        <button
          key={c.id}
          type="button"
          onMouseDown={(e) => {
            // mouseDown so the input keeps focus through the click
            e.preventDefault();
            onPick(c);
          }}
          onMouseEnter={() => onHover(i)}
          className={cn(
            "col-span-full grid grid-cols-subgrid items-baseline gap-x-3 rounded-lg px-2.5 text-left transition-colors",
            dense ? "py-0.5 leading-tight" : "py-1.5",
            i === highlight ? "bg-surface" : "hover:bg-surface/60",
          )}
        >
          <span
            className={cn(
              "max-w-56 truncate",
              dense ? "text-micro" : "text-label",
              c.named ? "text-text" : "font-mono text-accent",
            )}
          >
            {c.working && <WorkingDot />}
            {c.primary}
          </span>
          <span className={cn("min-w-0 truncate text-muted-foreground", dense ? "text-micro" : "text-micro")}>
            {c.working ? "Working" : c.tertiary}
          </span>
          <span className="flex max-w-40 items-baseline justify-end gap-2 text-right text-micro text-muted-foreground/70">
            {/* Its own box, so a long one ends in an ellipsis rather than
                losing its start past the column's right-aligned edge. */}
            {mixedKinds && <span className="min-w-0 truncate">{c.secondary}</span>}
            {c.interrupt && (
              <span
                role="button"
                tabIndex={-1}
                title={`Interrupt ${c.interrupt.replace("@!", "@")}`}
                onMouseDown={(e) => {
                  e.preventDefault();
                  e.stopPropagation();
                  onPick({ ...c, insert: c.interrupt as string });
                }}
                className="shrink-0 rounded px-1 font-mono text-accent hover:bg-accent-soft"
              >
                @!
              </span>
            )}
          </span>
        </button>
      ))}
      {pickKeys && (
        <div
          data-testid="mention-keys"
          className="col-span-full mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-border px-2.5 pt-1.5 pb-0.5 text-micro text-muted-foreground"
        >
          {PICK_KEYS.map(([chord, says]) => (
            <span key={chord} className="flex items-center gap-1">
              <KbdChord size="xs" tone="muted" chord={chord} />
              {says}
            </span>
          ))}
        </div>
      )}
    </div>
  );
}

/** The keys that accept an `@` row, and the form each writes it in
 *  (contracts/mentions.json `pick_keys`). */
const PICK_KEYS: [chord: string, says: string][] = [
  ["Enter", "Mention"],
  ["shift+Enter", "Interrupt"],
  ["mod+Enter", "Silent"],
];

/** The members panel's working dot, beside a name. */
export function WorkingDot() {
  return (
    <span className="relative mr-1.5 inline-flex size-2 translate-y-[-1px] items-center justify-center align-middle" aria-label="working">
      <span className="absolute size-2 rounded-full bg-yellow/40 motion-safe:animate-ping" />
      <span className="size-1.5 rounded-full bg-yellow" />
    </span>
  );
}

export interface Slot {
  label: string;
  filled: boolean;
}

/**
 * What's being written, drawn over the box: its head (`/agent`, `@conductor`,
 * `from:`), then each part, the one the cursor is in lit, and a line saying
 * what that part is. A warning says what will happen that the writer may not
 * expect.
 */
export function Signature({
  label,
  head,
  slots,
  active,
  about,
  completes,
  warning,
}: {
  label: string;
  head: string;
  slots: Slot[];
  active: number | null;
  about: string;
  completes: boolean;
  warning?: string | null;
}) {
  return (
    <div aria-label={label} className="rounded-lg border border-border bg-elevated px-2.5 py-1.5 shadow-lg">
      <div className="flex flex-wrap items-baseline gap-x-1 font-mono text-label">
        <span className="text-accent">{head}</span>
        {slots.map((s, i) => (
          <span
            key={`${s.label}-${i}`}
            aria-current={i === active || undefined}
            className={cn(
              "rounded px-1 transition-colors",
              i === active ? "bg-accent-soft text-accent" : s.filled ? "text-text" : "text-muted-foreground",
            )}
          >
            {s.label}
          </span>
        ))}
      </div>
      <p className="mt-0.5 flex items-center gap-1.5 text-micro text-muted-foreground">
        <span className="min-w-0">{about}</span>
        {completes && (
          <span className="ml-auto flex shrink-0 items-center gap-1">
            <Kbd size="xs" tone="muted">tab</Kbd> completes
          </span>
        )}
      </p>
      {warning && <p className="mt-1 text-micro text-yellow">{warning}</p>}
    </div>
  );
}
