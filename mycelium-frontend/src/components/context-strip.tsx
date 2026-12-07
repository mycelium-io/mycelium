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

import { useState } from "react";
import { ArrowUpRight, Braces, Check, ChevronRight, Copy } from "lucide-react";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip } from "@/components/ui/tooltip";
import { linkHref, useLinks, type Links } from "@/lib/autolinks";
import type { MessageContext } from "@/lib/context-fence";
import { cn } from "@/lib/utils";

// MOCK: the browser has no `[links]`, so the mock opens geumul somewhere.
const MOCK_LINKS: Links = { geumul: "https://geumul.example/open/{id}" };

function useAddresses(): Links {
  return useLinks() ?? MOCK_LINKS;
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

/** Take B: a mark beside the time. */
export function ContextMark({ raw }: { raw: string }) {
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

/** The one thing a person can use: back to that place, when the tool can be opened. */
export function ContextOpen({ context }: { context: MessageContext }) {
  const href = linkHref(useAddresses(), context.ref);
  if (!href) return null;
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
