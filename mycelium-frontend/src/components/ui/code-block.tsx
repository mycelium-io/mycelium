// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * The one code block. Every place the app shows code, a command or raw text
 * draws it through this, so a long line behaves the same everywhere: it wraps,
 * or it stays whole and the block scrolls sideways, as the reader's `code.wrap`
 * setting says. Two buttons sit in the block's top corner, shown on hover and
 * on focus: one flips wrapping for this block, one copies its text.
 *
 *   <CodeBlock text={command} className="rounded-lg border p-3" />
 *   <CodeBlock text={raw} className="…">{highlightJson(raw)}</CodeBlock>
 *
 * `className` styles the `<pre>` itself (its border, padding, height); wrapping
 * is decided here. A block whose rows draw themselves (a diff, an excerpt with
 * its line numbers) uses `useCodeWrap` and `CodeTools` instead.
 */

import { useEffect, useState, type ReactNode } from "react";
import { Check, Copy, WrapText } from "lucide-react";
import { IconButton } from "@/components/ui/icon-button";
import { useClientSetting } from "@/lib/client-settings";
import { cn } from "@/lib/utils";

/** The classes that wrap a `<pre>`'s lines, or keep them whole and scroll. */
export function wrapClass(wrap: boolean): string {
  return wrap ? "whitespace-pre-wrap break-words" : "whitespace-pre overflow-x-auto";
}

/** Whether a block wraps: the reader's `code.wrap` until they flip this one. */
export function useCodeWrap(): [boolean, () => void] {
  const [byDefault] = useClientSetting("code.wrap");
  const [mine, setMine] = useState<boolean | null>(null);
  const wrap = mine ?? byDefault;
  return [wrap, () => setMine(!wrap)];
}

/** The wrap and copy buttons for a block's top corner. Its parent is a
 *  `group/code` with `position: relative`, so they show on its hover. */
export function CodeTools({
  text,
  wrap,
  onWrap,
  copy = true,
  className,
}: {
  text: string;
  wrap: boolean;
  onWrap: () => void;
  /** False where the block's frame already has a Copy of its own. */
  copy?: boolean;
  className?: string;
}) {
  const [copied, setCopied] = useState(false);
  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), 1500);
    return () => clearTimeout(t);
  }, [copied]);
  return (
    <div
      className={cn(
        "absolute top-1 right-1 z-10 flex gap-0.5 rounded-md border border-border bg-surface p-0.5 opacity-0 transition-opacity",
        "group-hover/code:opacity-100 group-focus-within/code:opacity-100",
        className,
      )}
    >
      <IconButton size="xs" label="Wrap long lines" pressed={wrap} onClick={onWrap}>
        <WrapText />
      </IconButton>
      {copy && (
        <IconButton
          size="xs"
          label={copied ? "Copied" : "Copy"}
          onClick={() => void navigator.clipboard?.writeText(text).then(() => setCopied(true))}
        >
          {copied ? <Check /> : <Copy />}
        </IconButton>
      )}
    </div>
  );
}

export function CodeBlock({
  text,
  children,
  className,
  copy = true,
}: {
  /** What Copy copies, and what the block shows when it has no children. */
  text: string;
  /** The block's content when it's drawn (highlighted JSON, say), not plain text. */
  children?: ReactNode;
  /** The `<pre>`'s own look: border, padding, background, height. */
  className?: string;
  /** False where the block's frame already has a Copy of its own. */
  copy?: boolean;
}) {
  const [wrap, flip] = useCodeWrap();
  return (
    // `code-block` lets a Markdown body keep its spacing around the whole
    // block, so the buttons sit inside the `<pre>`'s corner.
    <div className="code-block group/code relative">
      <pre className={cn(className, wrapClass(wrap))} data-wrap={wrap || undefined}>
        {children ?? text}
      </pre>
      <CodeTools text={text} wrap={wrap} onWrap={flip} copy={copy} />
    </div>
  );
}
