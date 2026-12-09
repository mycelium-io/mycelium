// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * A room's Links view: what its messages pointed at outside Mycelium, in two
 * lists behind a switch. Web links are each address a message posted, newest
 * first by day. References are each `scheme:id` the room named, grouped by
 * scheme, one row each as the room last wrote it.
 *
 * It reads message search (`useRoomLinks`), so nothing is stored for it. A
 * reference opens where this computer's `[links]` says its scheme goes
 * (`lib/autolinks`); one with no address is still listed.
 */

import { useMemo, useState } from "react";
import { ArrowUpRight, Link2, MessageSquare, Search } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { Monogram } from "@/components/ui/monogram";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { linkHref, useLinks } from "@/lib/autolinks";
import { useRoomAgents, useRoomLinks } from "@/lib/room-data";
import {
  NO_LINK_FILTER,
  bySchemes,
  filterLinks,
  postersOf,
  tasksOf,
  type LinkFilter,
  type LinkOrigin,
  type Reference,
  type WebLink,
  type Where,
} from "@/lib/room-links";
import { dayLabel, localDay } from "@/lib/room-files";
import { relativeTime, useNow } from "@/lib/relative-time";
import { cn } from "@/lib/utils";

type Kind = "web" | "refs";

interface Props {
  roomName: string;
  onOpenThread: (episode: string) => void;
  onOpenMessage: (messageId: string) => void;
}

const whereValue = (w: Where) => (typeof w === "string" ? w : `task:${w.task}`);
const whereFrom = (v: string): Where => (v.startsWith("task:") ? { task: v.slice(5) } : (v as "any" | "channel"));

function pathOf(url: string): string {
  try {
    const u = new URL(url);
    return `${u.pathname}${u.search}`.replace(/\/$/, "");
  } catch {
    return "";
  }
}

export function RoomLinks({ roomName, onOpenThread, onOpenMessage }: Props) {
  const { web, refs, loading, error } = useRoomLinks(roomName);
  const { agents } = useRoomAgents(roomName);
  const agentHandles = useMemo(() => new Set(agents.map((a) => a.handle.toLowerCase())), [agents]);
  const addresses = useLinks();

  const [kind, setKind] = useState<Kind>("web");
  const [filter, setFilter] = useState<LinkFilter>(NO_LINK_FILTER);

  const all: LinkOrigin[] = kind === "web" ? web : refs;
  const posters = useMemo(() => postersOf(all), [all]);
  const tasks = useMemo(() => tasksOf(all), [all]);
  const shownWeb = useMemo(
    () => filterLinks(web, filter, (l) => `${l.title ?? ""} ${l.url}`),
    [web, filter],
  );
  const shownRefs = useMemo(() => filterLinks(refs, filter, (r) => r.latest), [refs, filter]);
  const days = useMemo(() => {
    const out: { label: string; links: WebLink[] }[] = [];
    for (const l of shownWeb) {
      const label = dayLabel(localDay(new Date(l.at)));
      const last = out.at(-1);
      if (last?.label === label) last.links.push(l);
      else out.push({ label, links: [l] });
    }
    return out;
  }, [shownWeb]);
  const schemes = useMemo(() => bySchemes(shownRefs), [shownRefs]);

  const open = (o: LinkOrigin) => (o.thread ? onOpenThread(o.thread) : onOpenMessage(o.messageId));
  const byAgent = (handle: string) => agentHandles.has(handle.toLowerCase());

  if (!loading && !error && web.length === 0 && refs.length === 0) {
    return (
      <EmptyState
        icon={Link2}
        className="h-full bg-bg"
        title="No links in this room yet"
        description={
          <>
            Web links and references like <span className="font-mono">tracker:1234</span> show here once a message
            posts one.
          </>
        }
      />
    );
  }

  const total = all.length;
  const shown = kind === "web" ? shownWeb.length : shownRefs.length;
  const noun = kind === "web" ? (total === 1 ? "link" : "links") : total === 1 ? "reference" : "references";

  return (
    <div className="@container flex h-full min-h-0 flex-col bg-bg">
      <div className="flex flex-wrap items-center gap-2 border-b border-border px-3 py-2">
        <div role="tablist" aria-label="Kind of link" className="flex h-7 items-center rounded-md border border-border p-0.5">
          {(
            [
              ["web", "Web links", web.length],
              ["refs", "References", refs.length],
            ] as const
          ).map(([k, label, n]) => (
            <button
              key={k}
              type="button"
              role="tab"
              aria-selected={kind === k}
              onClick={() => {
                setKind(k);
                setFilter(NO_LINK_FILTER);
              }}
              className={cn(
                "flex h-full items-center gap-1.5 rounded px-2 text-label transition-colors",
                kind === k ? "bg-hairline text-text" : "text-muted-foreground hover:text-text",
              )}
            >
              {label}
              <span className="tabular text-micro text-faint">{n}</span>
            </button>
          ))}
        </div>
        <label className="flex h-7 min-w-40 flex-1 items-center gap-1.5 rounded-md border border-border px-2 text-label focus-within:border-accent">
          <Search className="size-3.5 shrink-0 text-faint" />
          <input
            type="search"
            aria-label={kind === "web" ? "Search links" : "Search references"}
            placeholder={kind === "web" ? "Search titles and addresses" : "Search references"}
            value={filter.query}
            onChange={(e) => setFilter({ ...filter, query: e.target.value })}
            className="min-w-0 flex-1 bg-transparent text-text outline-none placeholder:text-faint"
          />
        </label>
        <Select
          aria-label="Posted by"
          value={filter.by ?? ""}
          onChange={(e) => setFilter({ ...filter, by: e.target.value || null })}
          size="xs"
        >
          <option value="">Anyone</option>
          {posters.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </Select>
        <Select
          aria-label="Posted in"
          value={whereValue(filter.where)}
          onChange={(e) => setFilter({ ...filter, where: whereFrom(e.target.value) })}
          size="xs"
          className="max-w-56"
        >
          <option value="any">Anywhere</option>
          <option value="channel">The channel</option>
          {tasks.map((t) => (
            <option key={t.key} value={`task:${t.key}`}>
              {t.title}
            </option>
          ))}
        </Select>
        <span className="ml-auto tabular text-micro text-muted-foreground">
          {shown === total ? `${total} ${noun}` : `${shown} of ${total}`}
        </span>
      </div>

      <ScrollArea className="min-h-0 flex-1">
        {error && web.length === 0 && refs.length === 0 ? (
          <p className="px-5 py-4 text-label text-muted-foreground">The hub didn&apos;t answer. The links show once it does.</p>
        ) : loading ? (
          <LinksSkeleton />
        ) : shown === 0 ? (
          <p className="px-5 py-4 text-label text-muted-foreground">
            {total === 0 ? `No ${noun} yet.` : `No ${noun} match.`}
          </p>
        ) : kind === "web" ? (
          <div className="flex flex-col gap-4 px-3 py-3">
            {days.map((d) => (
              <section key={d.label} aria-label={d.label}>
                <h3 className="mb-1 px-2 text-micro font-medium text-muted-foreground">{d.label}</h3>
                <ul className="flex flex-col">
                  {d.links.map((l) => (
                    <WebRow key={`${l.messageId}-${l.url}`} link={l} agent={byAgent(l.by)} onOrigin={() => open(l)} />
                  ))}
                </ul>
              </section>
            ))}
          </div>
        ) : (
          <div className="flex flex-col gap-4 px-3 py-3">
            {schemes.map(([scheme, rows]) => {
              const sample = linkHref(addresses, `${scheme}:x`);
              return (
                <section key={scheme} aria-label={scheme}>
                  <h3 className="mb-1 flex items-baseline gap-2 px-2 text-micro">
                    <span className="font-mono font-medium text-text">{scheme}</span>
                    <span className="tabular text-faint">{rows.length}</span>
                    <span className="ml-auto truncate text-faint">
                      {sample ? `Opens in ${new URL(sample).hostname.replace(/^www\./, "")}` : "No address set"}
                    </span>
                  </h3>
                  <ul className="flex flex-col">
                    {rows.map((r) => (
                      <RefRow
                        key={r.base}
                        r={r}
                        href={linkHref(addresses, r.latest)}
                        agent={byAgent(r.by)}
                        onOrigin={() => open(r)}
                      />
                    ))}
                  </ul>
                </section>
              );
            })}
          </div>
        )}
      </ScrollArea>
    </div>
  );
}

function Poster({ handle, agent }: { handle: string; agent: boolean }) {
  return (
    <span className="flex min-w-0 items-center gap-1.5">
      <Monogram
        handle={handle}
        color={agent ? undefined : "var(--avatar-neutral)"}
        kind={agent ? "agent" : "person"}
        className="size-4 text-[8px]"
      />
      <span className="truncate">{handle}</span>
    </span>
  );
}

/** Where it was posted, which opens the message or its thread. */
function Origin({ o, onOpen }: { o: LinkOrigin; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onOpen();
      }}
      title={o.thread ? "Open the thread" : "Open the message"}
      className="inline-flex min-w-0 max-w-48 items-center gap-1 rounded px-1 text-accent hover:bg-accent-soft hover:underline"
    >
      <MessageSquare className="size-3 shrink-0" strokeWidth={1.9} />
      <span className="truncate">{o.thread ? o.taskTitle || "A thread" : "Channel"}</span>
    </button>
  );
}

function WebRow({ link, agent, onOrigin }: { link: WebLink; agent: boolean; onOrigin: () => void }) {
  const time = new Date(link.at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
  return (
    <li className="flex items-center gap-3 rounded-md px-2 py-1.5 transition-colors hover:bg-hairline">
      <a
        href={link.url}
        target="_blank"
        rel="noreferrer noopener"
        className="group flex min-w-0 flex-1 items-center gap-3"
      >
        {/* The site's first letter, so a run of links from one site reads as one. */}
        <span
          aria-hidden
          className="grid size-7 shrink-0 place-items-center rounded-md border border-border bg-surface text-label font-medium uppercase text-muted-foreground"
        >
          {link.host[0]}
        </span>
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="flex min-w-0 items-center gap-1 text-label text-text">
            <span className="truncate">{link.title ?? `${link.host}${pathOf(link.url)}`}</span>
            <ArrowUpRight className="size-3 shrink-0 text-faint opacity-0 transition-opacity group-hover:opacity-100" />
          </span>
          {link.title && (
            <span className="truncate text-micro text-faint">
              <span className="text-muted-foreground">{link.host}</span>
              {pathOf(link.url)}
            </span>
          )}
        </span>
      </a>
      <span className="hidden w-28 shrink-0 text-micro text-muted-foreground @2xl:flex">
        <Poster handle={link.by} agent={agent} />
      </span>
      <span className="hidden w-48 shrink-0 text-micro @3xl:flex">
        <Origin o={link} onOpen={onOrigin} />
      </span>
      <span className="w-16 shrink-0 text-right tabular text-micro text-faint">{time}</span>
    </li>
  );
}

function RefRow({
  r,
  href,
  agent,
  onOrigin,
}: {
  r: Reference;
  href: string | null;
  agent: boolean;
  onOrigin: () => void;
}) {
  const now = useNow();
  const [id, version] = r.latest.slice(r.scheme.length + 1).split("@");
  const name = (
    <span className="truncate font-mono text-label text-text">
      {id}
      {version && <span className="text-muted-foreground">@{version}</span>}
    </span>
  );
  return (
    <li className="flex items-center gap-3 rounded-md px-2 py-1.5 transition-colors hover:bg-hairline">
      {href ? (
        <a href={href} target="_blank" rel="noreferrer noopener" className="group flex min-w-0 flex-1 items-center gap-2">
          {name}
          <ArrowUpRight className="size-3 shrink-0 text-faint opacity-0 transition-opacity group-hover:opacity-100" />
        </a>
      ) : (
        <span className="flex min-w-0 flex-1 items-center">{name}</span>
      )}
      <span className="w-24 shrink-0 tabular text-micro text-muted-foreground">
        {r.messages} {r.messages === 1 ? "message" : "messages"}
      </span>
      <span className="hidden w-28 shrink-0 text-micro text-muted-foreground @2xl:flex">
        <Poster handle={r.by} agent={agent} />
      </span>
      <span className="hidden w-48 shrink-0 text-micro @3xl:flex">
        <Origin o={r} onOpen={onOrigin} />
      </span>
      <span className="w-16 shrink-0 text-right tabular text-micro text-faint">
        {relativeTime(Date.parse(r.at) || 0, now)}
      </span>
    </li>
  );
}

function LinksSkeleton() {
  return (
    <div className="flex flex-col gap-3 px-5 py-4">
      {["w-3/5", "w-2/5", "w-1/2", "w-2/3"].map((w, i) => (
        <div key={i} className="flex items-center gap-3">
          <Skeleton className="size-7 rounded-md" />
          <Skeleton className={`h-3 ${w}`} />
        </div>
      ))}
    </div>
  );
}
