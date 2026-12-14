// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * A message's context (`lib/message-context`), as one chip under the message
 * that's plainly not part of what was written: `{ }`, the tool, the place.
 *
 * - The chip opens the block as it was sent, with Copy.
 * - A ↗ at its end goes to the place. The person's own `[links]` address wins
 *   and draws it in the accent; an address the block brought draws it quiet,
 *   since anyone in the room could have written it. No address, no ↗.
 * - In the desktop app, an address the block brought for a scheme the person
 *   has no link for can be saved to their `[links]`, after a yes on the
 *   machine (`save_link`).
 */

import { useState } from "react";
import { useSWRConfig } from "swr";
import { ArrowUpRight, Braces, Check, ChevronRight, Copy } from "lucide-react";
import { CodeBlock } from "@/components/ui/code-block";
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover";
import { Tooltip } from "@/components/ui/tooltip";
import { linkHref, useLinks } from "@/lib/autolinks";
import { appCall, useHasAppSettings } from "@/lib/desktop-app";
import { linkTemplate, type MessageContext } from "@/lib/message-context";
import { cn } from "@/lib/utils";

function hostOf(url: string): string {
  try {
    return new URL(url).host;
  } catch {
    return url;
  }
}

/** The block as sent, in mono, with Copy. */
function RawBlock({ block }: { block: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <div className="flex flex-col">
      <div className="flex items-center gap-2 border-b border-border px-3 py-1.5">
        <span className="text-micro font-medium text-text">Sent with this message</span>
        <button
          type="button"
          onClick={() =>
            void navigator.clipboard?.writeText(block).then(() => {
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
      {/* Copy is in the header above. */}
      <CodeBlock
        text={block}
        copy={false}
        className="m-0 max-h-72 overflow-y-auto bg-transparent px-3 py-2 font-mono text-micro leading-relaxed text-muted-foreground"
      />
    </div>
  );
}

/** Make the block's address the person's own link for its scheme. */
function SaveAddress({ context, template }: { context: MessageContext; template: string }) {
  const { mutate } = useSWRConfig();
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const save = async () => {
    setSaving(true);
    setError(null);
    try {
      await appCall("save_link", { scheme: context.scheme, address: template });
      await mutate(["app", "links"]);
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  };
  return (
    <div className="flex flex-col gap-1 border-t border-border px-3 py-2 text-micro">
      <div className="flex items-center gap-2">
        <span className="min-w-0 flex-1 truncate text-muted-foreground" title={template}>
          {hostOf(template)}
        </span>
        <button
          type="button"
          disabled={saving}
          onClick={() => void save()}
          className="shrink-0 rounded-md border border-border bg-elevated px-2 py-0.5 text-text transition-colors hover:border-border2 disabled:opacity-50"
        >
          Use this address for {context.scheme} links
        </button>
      </div>
      {error && <p className="m-0 text-red">{error}</p>}
    </div>
  );
}

export function MessageContextChip({ block, context }: { block: string; context: MessageContext }) {
  const links = useLinks();
  const app = useHasAppSettings();
  const trusted = linkHref(links, context.ref);
  const href = trusted ?? context.url;
  const template = app && !trusted ? linkTemplate(context) : null;
  return (
    <span
      data-testid="message-context"
      className="mt-1.5 inline-flex max-w-full items-center rounded-full border border-border bg-surface text-micro"
    >
      <Popover>
        <PopoverTrigger
          aria-label="Show the context sent with this message"
          className="inline-flex min-w-0 items-center gap-1.5 rounded-full px-2 py-0.5 transition-colors hover:bg-hairline data-[popup-open]:bg-hairline"
        >
          <Braces className="size-3 shrink-0 text-faint" aria-hidden />
          <span className="shrink-0 text-muted-foreground">{context.scheme}</span>
          <ChevronRight className="size-3 shrink-0 text-faint" aria-hidden />
          <span className="truncate text-text">{context.label}</span>
        </PopoverTrigger>
        <PopoverContent side="bottom" align="start" className="w-[28rem] max-w-[calc(100vw-2rem)] p-0">
          <RawBlock block={block} />
          {template && <SaveAddress context={context} template={template} />}
        </PopoverContent>
      </Popover>
      {href && (
        <Tooltip content={trusted ? `Go there in ${context.scheme}` : hostOf(href)}>
          <a
            href={href}
            target="_blank"
            rel="noreferrer noopener"
            aria-label={`Go to ${context.label}`}
            className={cn(
              "grid size-5 shrink-0 place-items-center rounded-full border-l border-border transition-colors hover:bg-hairline",
              trusted ? "text-accent" : "text-faint hover:text-text",
            )}
          >
            <ArrowUpRight className="size-3" />
          </a>
        </Tooltip>
      )}
    </span>
  );
}
