// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * MOCK: a message's `mycelium-context` fence, kept out of the way. The fence
 * is for agents, so the message reads without it. What people get:
 *
 * - `ContextMark`, a `{ }` beside the time that opens the fence as sent, with
 *   Copy (take B), or `ContextRow`, a disclosure row under the message (take A);
 * - `ContextOpen`, one quiet link under the message when the fence's `ref`
 *   has an address under `[links]`.
 */

import { useEffect, useState } from "react";
import { ArrowUpRight, Braces, Check, ChevronRight, Copy } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip } from "@/components/ui/tooltip";
import { linkHref, useLinks, type Links } from "@/lib/autolinks";
import type { MessageContext } from "@/lib/context-fence";
import { cn } from "@/lib/utils";

// MOCK: the browser has no `[links]`, so the mock stands in for this
// computer's: geumul is set, and "Use this address" saves to browser storage
// where the desktop app would write config.toml.
const MOCK_LINKS: Links = { geumul: "https://geumul.example/open/{id}" };
const SAVED_KEY = "mock.context-links";

function savedLinks(): Record<string, string> {
  try {
    return JSON.parse(localStorage.getItem(SAVED_KEY) ?? "{}") as Record<string, string>;
  } catch {
    return {};
  }
}

function useAddresses(): [Links, (scheme: string, address: string) => void] {
  const [saved, setSaved] = useState<Record<string, string>>(() =>
    typeof window === "undefined" ? {} : savedLinks(),
  );
  useEffect(() => {
    const reread = () => setSaved(savedLinks());
    window.addEventListener(SAVED_KEY, reread);
    return () => window.removeEventListener(SAVED_KEY, reread);
  }, []);
  const links = { ...(useLinks() ?? MOCK_LINKS), ...saved };
  const save = (scheme: string, address: string) => {
    const next = { ...savedLinks(), [scheme]: address };
    try {
      localStorage.setItem(SAVED_KEY, JSON.stringify(next));
    } catch {
      /* a private window keeps it for this page only */
    }
    setSaved(next);
    // Every link and popover on the page reads the saved addresses again.
    window.dispatchEvent(new Event(SAVED_KEY));
  };
  return [links, save];
}

/** The fence's address as a `[links]` entry: `{id}` where the ref's id sits
 *  in it. Null when the id isn't in the address, so it can't be one. */
function asTemplate(open: string, id: string): string | null {
  for (const form of [id, encodeURIComponent(id)]) {
    const at = open.indexOf(form);
    if (at >= 0) return open.slice(0, at) + "{id}" + open.slice(at + form.length);
  }
  return null;
}

function hostOf(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

/** The fence as sent, in mono, with Copy. */
function RawFence({ raw }: { raw: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-col">
      <div className="flex items-center gap-2 border-b border-border px-3 py-1.5">
        <span className="text-micro font-medium text-text">Sent with this message</span>
        <button
          type="button"
          onClick={() =>
            void navigator.clipboard?.writeText(raw).then(() => {
              setCopied(true);
              setTimeout(() => setCopied(false), 1500);
            })
          }
          className="ml-auto inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-micro text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
        >
          {copied ? <Check className="size-3 text-accent" /> : <Copy className="size-3" />}
          {copied ? "Copied" : "Copy"}
        </button>
      </div>
      <pre className="m-0 max-h-72 overflow-auto bg-transparent px-3 py-2 font-mono text-micro leading-relaxed text-muted-foreground">
        {raw}
      </pre>
    </div>
  );
}

/** When the fence brings an address and this computer has none for its
 *  scheme: one click makes it yours, and from then on it's the trusted link. */
function UseAddress({ context }: { context: MessageContext }) {
  const [links, save] = useAddresses();
  const template = context.open ? asTemplate(context.open, context.id) : null;
  if (!template || linkHref(links, context.ref)) return null;
  return (
    <div className="flex items-center gap-2 border-t border-border px-3 py-2 text-micro">
      <span className="min-w-0 flex-1 truncate text-muted-foreground" title={template}>
        {hostOf(template)}
      </span>
      <button
        type="button"
        onClick={() => save(context.scheme, template)}
        className="shrink-0 rounded-md border border-border bg-elevated px-2 py-0.5 text-text transition-colors hover:border-border2"
      >
        Use this address for {context.scheme} links
      </button>
    </div>
  );
}

/** Take B: a mark beside the time. */
export function ContextMark({ raw, context }: { raw: string; context: MessageContext | null }) {
  return (
    <Popover>
      <Tooltip content="Sent with context">
        <PopoverTrigger
          aria-label="Show the context sent with this message"
          className="grid size-4 shrink-0 place-items-center rounded text-faint transition-colors hover:text-text data-[popup-open]:text-accent"
        >
          <Braces className="size-3" />
        </PopoverTrigger>
      </Tooltip>
      <PopoverContent side="bottom" align="start" className="w-[28rem] max-w-[calc(100vw-2rem)] p-0">
        <RawFence raw={raw} />
        {context && <UseAddress context={context} />}
      </PopoverContent>
    </Popover>
  );
}

/** Take A: a disclosure row under the message. */
export function ContextRow({ raw }: { raw: string }) {
  const [open, setOpen] = useState(false);
  return (
    <div className="mt-1">
      <button
        type="button"
        aria-expanded={open}
        onClick={() => setOpen((v) => !v)}
        className="inline-flex items-center gap-1 text-micro text-faint transition-colors hover:text-text"
      >
        <ChevronRight className={cn("size-3 transition-transform", open && "rotate-90")} />
        Context
      </button>
      {open && (
        <div className="mt-1 max-w-xl rounded-lg border border-border bg-surface">
          <RawFence raw={raw} />
        </div>
      )}
    </div>
  );
}

/**
 * The one thing a person can use: back to that place. Your own `[links]`
 * address gets the tool's tile and name, the trusted look. An address the
 * fence brought gets a plain link that says where it goes, since anyone in
 * the room could have written it.
 */
export function ContextOpen({ context }: { context: MessageContext }) {
  const [links] = useAddresses();
  const href = linkHref(links, context.ref);
  if (!href) {
    if (!context.open) return null;
    return (
      <a
        href={context.open}
        target="_blank"
        rel="noreferrer noopener"
        title={context.open}
        className="mt-1 inline-flex items-center gap-1 text-micro text-muted-foreground hover:text-text hover:underline"
      >
        Open {hostOf(context.open)}
        <ArrowUpRight className="size-3" />
      </a>
    );
  }
  return (
    <a
      href={href}
      target="_blank"
      rel="noreferrer noopener"
      className="mt-1 inline-flex items-center gap-1.5 rounded-md text-micro text-accent hover:underline"
    >
      <span
        aria-hidden
        className="grid size-4 place-items-center rounded border border-border bg-elevated text-[9px] font-medium uppercase text-muted-foreground"
      >
        {context.scheme[0]}
      </span>
      {context.label ?? `Open in ${context.scheme}`}
      <ArrowUpRight className="size-3" />
    </a>
  );
}
