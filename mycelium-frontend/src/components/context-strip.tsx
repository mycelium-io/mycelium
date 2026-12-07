// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * A `mycelium-context` fence drawn as a strip under the message: the tool's
 * reference, which opens where this computer's `[links]` says its scheme
 * goes, then the fields as chips. Long fields wait behind More. The agents'
 * hint sits behind an icon, and Copy gives back the fence as written.
 */

import { useState } from "react";
import { ArrowUpRight, Bot, Check, ChevronDown, Copy } from "lucide-react";
import { Tooltip } from "@/components/ui/tooltip";
import { linkHref, useLinks } from "@/lib/autolinks";
import { CHIP_MAX, CONTEXT_FENCE, parseContext } from "@/lib/context-fence";
import { cn } from "@/lib/utils";

export function ContextStrip({ source }: { source: string }) {
  const context = parseContext(source);
  const links = useLinks();
  const [open, setOpen] = useState(false);
  const [copied, setCopied] = useState(false);
  if (!context) {
    return (
      <pre>
        <code>{source}</code>
      </pre>
    );
  }
  const href = linkHref(links, context.ref);
  const short = context.fields.filter((f) => f.value.length <= CHIP_MAX);
  const long = context.fields.filter((f) => f.value.length > CHIP_MAX);
  const hidden = long.length + (context.agents ? 1 : 0);
  const copy = () => {
    void navigator.clipboard?.writeText(`\`\`\`${CONTEXT_FENCE}\n${source}\n\`\`\``).then(() => {
      setCopied(true);
      setTimeout(() => setCopied(false), 1500);
    });
  };

  const name = (
    <>
      <span className="text-muted-foreground">{context.scheme}</span>
      <span className="truncate font-mono text-text">{context.id}</span>
    </>
  );

  return (
    <div data-testid="context-strip" className="not-prose my-[0.5em] rounded-lg border border-border bg-surface text-micro">
      <div className="flex items-start gap-2 px-2 py-1.5">
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-x-2 gap-y-1.5">
        <span
          aria-hidden
          className="grid size-5 shrink-0 place-items-center rounded border border-border bg-elevated font-medium uppercase text-muted-foreground"
        >
          {context.scheme[0]}
        </span>
        {href ? (
          <a
            href={href}
            target="_blank"
            rel="noreferrer noopener"
            className="group inline-flex min-w-0 max-w-full items-center gap-1.5 hover:underline"
          >
            {name}
            <ArrowUpRight className="size-3 shrink-0 text-faint group-hover:text-text" />
          </a>
        ) : (
          <span className="inline-flex min-w-0 max-w-full items-center gap-1.5">{name}</span>
        )}
        {short.map((f) => (
          <span key={f.key} className="inline-flex items-center gap-1 rounded border border-border bg-bg px-1.5 py-0.5">
            <span className="text-faint">{f.key}</span>
            <span className="text-text">{f.value}</span>
          </span>
        ))}
        {hidden > 0 && (
          <button
            type="button"
            aria-expanded={open}
            onClick={() => setOpen((v) => !v)}
            className="inline-flex items-center gap-0.5 rounded px-1 py-0.5 text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
          >
            {open ? "Less" : `${hidden} more`}
            <ChevronDown className={cn("size-3 transition-transform", open && "rotate-180")} />
          </button>
        )}
      </div>
        {/* Its own column, so the chips wrap beside it and never under it. */}
        <span className="flex shrink-0 items-center gap-0.5">
          <Tooltip content={copied ? "Copied" : "Copy context"} side="left">
            <button
              type="button"
              aria-label="Copy context"
              onClick={copy}
              className="grid size-6 place-items-center rounded text-faint transition-colors hover:bg-hairline hover:text-text"
            >
              {copied ? <Check className="size-3.5 text-accent" /> : <Copy className="size-3.5" />}
            </button>
          </Tooltip>
        </span>
      </div>
      {open && hidden > 0 && (
        <dl className="grid grid-cols-[max-content_1fr] items-baseline gap-x-3 gap-y-1 border-t border-border px-2.5 py-2">
          {long.map((f) => (
            <div key={f.key} className="contents">
              <dt className="text-faint">{f.key}</dt>
              <dd className="m-0 break-words font-mono text-text">{f.value}</dd>
            </div>
          ))}
          {/* What the tool asks of agents: kept, but out of a person's way. */}
          {context.agents && (
            <div className="contents">
              <dt className="flex items-center text-faint" aria-label="For agents">
                <Bot className="size-3.5" />
              </dt>
              <dd className="m-0 break-words text-muted-foreground">{context.agents}</dd>
            </div>
          )}
        </dl>
      )}
    </div>
  );
}
