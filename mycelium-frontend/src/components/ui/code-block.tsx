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

import { useEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import { useNear } from "@/lib/use-near";
import { Check, ChevronDown, Copy, WrapText } from "lucide-react";
import { IconButton } from "@/components/ui/icon-button";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip } from "@/components/ui/tooltip";
import { useClientSetting } from "@/lib/client-settings";
import { highlight, usePrism } from "@/lib/code-highlight";
import { LANGUAGES, PLAIN, blockKey, blockLanguage, tooLongToColor, type BlockLanguage } from "@/lib/code-language";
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

function readPick(key: string): string | null {
  try {
    return window.localStorage.getItem(key);
  } catch {
    return null;
  }
}

/**
 * A block's language and the reader's way to change it. A pick is for this
 * reader only, kept in the browser under the block's text, so a reload (or
 * the same block shown elsewhere) keeps it. It never changes the message or
 * memory the block is in.
 */
export function useBlockLanguage(
  text: string,
  fence: string | null | undefined,
  file: string | null | undefined,
  box: RefObject<HTMLElement | null>,
) {
  const key = useMemo(() => blockKey(text), [text]);
  const [picked, setPicked] = useState<{ key: string; id: string | null }>(() => ({ key, id: null }));
  // Read after mount: the server has no browser storage to draw the first frame from.
  // eslint-disable-next-line react-hooks/set-state-in-effect -- browser storage, read once it exists
  useEffect(() => setPicked({ key, id: readPick(key) }), [key]);
  const pickedId = picked.key === key ? picked.id : null;
  // The guess reads the text once, not on every redraw of the message around it.
  const language = useMemo(() => blockLanguage({ text, fence, file, picked: pickedId }), [text, fence, file, pickedId]);
  // A long channel stays as fast as it was: a block is colored only once it
  // comes near the view, and stays colored after.
  const near = useNear(box, true, { once: true });
  // A long paste (a log) stays plain whatever its language; the picker still shows it.
  const tooLong = useMemo(() => tooLongToColor(text), [text]);
  const prism = usePrism(near && !tooLong && language.id !== null);
  const pick = (id: string) => {
    try {
      window.localStorage.setItem(key, id);
    } catch {
      // A browser that keeps nothing still shows the pick until the page goes.
    }
    setPicked({ key, id });
  };
  return { language, prism: tooLong ? null : prism, pick, tooLong };
}

const pickItem =
  "flex w-full items-center gap-2 rounded px-2 py-1 text-left text-label text-text transition-colors hover:bg-hairline";

/** The block's language, and a short list to draw it as another. */
export function LanguagePicker({
  language,
  onPick,
  tooLong = false,
}: {
  language: BlockLanguage;
  onPick: (id: string) => void;
  /** The block is past the length that's colored, so it stays plain. */
  tooLong?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const choose = (id: string) => {
    onPick(id);
    setOpen(false);
  };
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <Tooltip content={tooLong ? "Too long to color" : language.guessed ? "Guessed language" : "Language"}>
        <PopoverTrigger
          aria-label={`Language: ${language.label}`}
          className={cn(
            "flex h-5 items-center gap-0.5 rounded px-1.5 font-mono text-micro text-muted-foreground transition-colors hover:bg-hairline hover:text-text",
            language.guessed && "italic",
          )}
        >
          {language.label}
          <ChevronDown aria-hidden className="size-3" />
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent align="end" sideOffset={4} className="max-h-72 w-40 overflow-y-auto p-1">
        {[{ id: "", label: PLAIN }, ...LANGUAGES].map((l) => {
          const current = (language.id ?? "") === l.id && (l.id !== "" || language.label === PLAIN);
          return (
            <button key={l.id || "plain"} type="button" className={pickItem} onClick={() => choose(l.id)}>
              <Check aria-hidden className={cn("size-3", !current && "invisible")} />
              {l.label}
            </button>
          );
        })}
      </PopoverContent>
    </Popover>
  );
}

/** The wrap and copy buttons for a block's top corner. Its parent is a
 *  `group/code` with `position: relative`, so they show on its hover. */
export function CodeTools({
  text,
  wrap,
  onWrap,
  copy = true,
  language,
  className,
}: {
  text: string;
  wrap: boolean;
  onWrap: () => void;
  /** False where the block's frame already has a Copy of its own. */
  copy?: boolean;
  /** The block's language and how to change it, for a block of code. */
  language?: { current: BlockLanguage; onPick: (id: string) => void; tooLong?: boolean };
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
      {language && <LanguagePicker language={language.current} onPick={language.onPick} tooLong={language.tooLong} />}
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
  code = false,
  fence,
}: {
  /** What Copy copies, and what the block shows when it has no children. */
  text: string;
  /** The block's content when it's drawn (highlighted JSON, say), not plain text. */
  children?: ReactNode;
  /** The `<pre>`'s own look: border, padding, background, height. */
  className?: string;
  /** False where the block's frame already has a Copy of its own. */
  copy?: boolean;
  /** A block of code in prose (a fence): it's highlighted and has the language picker. */
  code?: boolean;
  /** The language its fence names, if any. */
  fence?: string | null;
}) {
  const [wrap, flip] = useCodeWrap();
  if (code) return <HighlightedBlock text={text} fence={fence} className={className} copy={copy} wrap={wrap} onWrap={flip} />;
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

function HighlightedBlock({
  text,
  fence,
  className,
  copy,
  wrap,
  onWrap,
}: {
  text: string;
  fence?: string | null;
  className?: string;
  copy: boolean;
  wrap: boolean;
  onWrap: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const { language, prism, pick, tooLong } = useBlockLanguage(text, fence, null, box);
  // Tokenized once per text and language, so a redraw doesn't do it again.
  const drawn = useMemo(() => (prism && language.id ? highlight(prism, text, language.id) : text), [prism, text, language.id]);
  return (
    <div ref={box} className="code-block group/code relative">
      <pre className={cn(className, wrapClass(wrap))} data-wrap={wrap || undefined}>
        <code>{drawn}</code>
      </pre>
      <CodeTools text={text} wrap={wrap} onWrap={onWrap} copy={copy} language={{ current: language, onPick: pick, tooLong }} />
    </div>
  );
}
