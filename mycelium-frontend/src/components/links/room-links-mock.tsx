// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * MOCK: a room's Links view, for Julia to look at before anything is built.
 * Everything here is invented fixture data; nothing is read from the hub.
 * `?links=empty` shows the empty state.
 *
 * Two lists: the web links the room's messages posted, newest first by day,
 * and the `scheme:id` references they named, grouped by scheme.
 */

import { useMemo, useState } from "react";
import { ArrowUpRight, Link2, MessageSquare, Search } from "lucide-react";
import { EmptyState } from "@/components/empty-state";
import { Monogram } from "@/components/ui/monogram";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Select } from "@/components/ui/select";
import { cn } from "@/lib/utils";

// ── Fixture data ────────────────────────────────────────────────────────────

const AGENTS = new Set(["builder", "reviewer", "planner", "research"]);
const THREADS = ["Fix refund retries", "Add Apple Pay to checkout", "Split the ledger import"];

interface WebLink {
  url: string;
  title: string | null;
  by: string;
  at: number;
  /** A task's title, or null for the channel. */
  thread: string | null;
}

interface Reference {
  scheme: string;
  id: string;
  /** Newest first. */
  versions: string[];
  messages: number;
  by: string;
  at: number;
  thread: string | null;
}

const H = 3_600_000;
const NOW = Date.now();

const WEB_SEED: Omit<WebLink, "at">[] = [
  { url: "https://github.com/acme/payments/pull/412", title: "Retry captures with the same idempotency key", by: "builder", thread: THREADS[0] },
  { url: "https://docs.stripe.com/api/idempotent_requests", title: "Idempotent requests", by: "reviewer", thread: THREADS[0] },
  { url: "https://developer.apple.com/apple-pay/planning/", title: "Planning for Apple Pay", by: "ada", thread: THREADS[1] },
  { url: "https://www.figma.com/design/k2Lx/checkout-v4", title: "Checkout v4", by: "morgan", thread: null },
  { url: "https://en.wikipedia.org/wiki/Two-phase_commit_protocol", title: "Two-phase commit protocol", by: "research", thread: THREADS[2] },
  { url: "https://arxiv.org/abs/2403.01234", title: "Exactly-once payments at scale", by: "research", thread: THREADS[0] },
  { url: "https://status.example-bank.com/incidents/8812", title: null, by: "ada", thread: null },
  { url: "https://github.com/acme/payments/issues/398", title: "Double charge when the webhook arrives twice", by: "planner", thread: THREADS[0] },
  { url: "https://news.ycombinator.com/item?id=41022113", title: "How we stopped double charges", by: "morgan", thread: null },
  { url: "https://docs.stripe.com/payments/apple-pay", title: "Apple Pay", by: "builder", thread: THREADS[1] },
  { url: "https://grafana.internal.example/d/checkout", title: null, by: "reviewer", thread: THREADS[0] },
  { url: "https://github.com/acme/ledger/pull/77", title: "Import ledger rows in batches of 500", by: "builder", thread: THREADS[2] },
];

/** The many-links room: the seed repeated back over two weeks. */
const WEB_LINKS: WebLink[] = Array.from({ length: 36 }, (_, i) => ({
  ...WEB_SEED[i % WEB_SEED.length],
  at: NOW - (i < 5 ? i * 0.7 * H : i < 11 ? 24 * H + i * H : (i - 8) * 9 * H),
}));

const REFERENCES: Reference[] = [
  { scheme: "geumul", id: "chair", versions: ["v3", "v2", "v1"], messages: 9, by: "builder", at: NOW - 0.5 * H, thread: null },
  { scheme: "geumul", id: "lamp", versions: ["v2", "v1"], messages: 4, by: "ada", at: NOW - 5 * H, thread: THREADS[1] },
  { scheme: "geumul", id: "desk", versions: ["v1"], messages: 1, by: "morgan", at: NOW - 30 * H, thread: null },
  { scheme: "tracker", id: "1234", versions: [], messages: 6, by: "planner", at: NOW - 2 * H, thread: THREADS[0] },
  { scheme: "tracker", id: "1229", versions: [], messages: 3, by: "reviewer", at: NOW - 20 * H, thread: THREADS[0] },
  { scheme: "tracker", id: "1187", versions: [], messages: 1, by: "ada", at: NOW - 70 * H, thread: THREADS[2] },
  { scheme: "figma", id: "k2Lx", versions: ["v4", "v3"], messages: 5, by: "morgan", at: NOW - 3 * H, thread: THREADS[1] },
  { scheme: "doi", id: "10.1145/3299869", versions: [], messages: 2, by: "research", at: NOW - 48 * H, thread: THREADS[2] },
];

/** Schemes with an address under `[links]` in config.toml. */
const ADDRESSES: Record<string, string> = {
  geumul: "geumul.studio",
  tracker: "tracker.acme.dev",
  figma: "figma.com",
};

// ── Helpers ─────────────────────────────────────────────────────────────────

function hostOf(url: string): string {
  return new URL(url).hostname.replace(/^www\./, "");
}

function pathOf(url: string): string {
  const u = new URL(url);
  return `${u.pathname}${u.search}`.replace(/\/$/, "");
}

function dayLabel(at: number): string {
  const d = new Date(at);
  const today = new Date(NOW);
  const days = Math.round((new Date(today.toDateString()).getTime() - new Date(d.toDateString()).getTime()) / (24 * H));
  if (days === 0) return "Today";
  if (days === 1) return "Yesterday";
  return d.toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });
}

function timeOf(at: number): string {
  return new Date(at).toLocaleTimeString(undefined, { hour: "numeric", minute: "2-digit" });
}

function ago(at: number): string {
  const h = (NOW - at) / H;
  if (h < 1) return `${Math.max(1, Math.round(h * 60))}m`;
  if (h < 24) return `${Math.round(h)}h`;
  return `${Math.round(h / 24)}d`;
}

// ── Pieces ──────────────────────────────────────────────────────────────────

function Poster({ handle }: { handle: string }) {
  const agent = AGENTS.has(handle);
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

function Where({ thread, onOpen }: { thread: string | null; onOpen: () => void }) {
  return (
    <button
      type="button"
      onClick={(e) => {
        e.preventDefault();
        e.stopPropagation();
        onOpen();
      }}
      title="Open the message"
      className="inline-flex min-w-0 max-w-48 items-center gap-1 rounded px-1 text-accent hover:bg-accent-soft hover:underline"
    >
      <MessageSquare className="size-3 shrink-0" strokeWidth={1.9} />
      <span className="truncate">{thread ?? "Channel"}</span>
    </button>
  );
}

/** A domain's first letter on a tile, so rows from one site read as a run. */
function DomainTile({ host }: { host: string }) {
  return (
    <span
      aria-hidden
      className="grid size-7 shrink-0 place-items-center rounded-md border border-border bg-surface text-label font-medium uppercase text-muted-foreground"
    >
      {host[0]}
    </span>
  );
}

function WebRow({ link, onOpen }: { link: WebLink; onOpen: () => void }) {
  const host = hostOf(link.url);
  return (
    <li>
      <a
        href={link.url}
        target="_blank"
        rel="noreferrer"
        onClick={(e) => e.preventDefault()}
        className="group flex items-center gap-3 rounded-md px-2 py-1.5 transition-colors hover:bg-hairline"
      >
        <DomainTile host={host} />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="flex min-w-0 items-center gap-1 text-label text-text">
            <span className="truncate">{link.title ?? `${host}${pathOf(link.url)}`}</span>
            <ArrowUpRight className="size-3 shrink-0 text-faint opacity-0 transition-opacity group-hover:opacity-100" />
          </span>
          {link.title && (
            <span className="truncate text-micro text-faint">
              <span className="text-muted-foreground">{host}</span>
              {pathOf(link.url)}
            </span>
          )}
        </span>
        <span className="hidden w-28 shrink-0 text-micro text-muted-foreground @2xl:flex">
          <Poster handle={link.by} />
        </span>
        <span className="hidden w-48 shrink-0 justify-start text-micro @3xl:flex">
          <Where thread={link.thread} onOpen={onOpen} />
        </span>
        <span className="w-16 shrink-0 text-right tabular text-micro text-faint">{timeOf(link.at)}</span>
      </a>
    </li>
  );
}

function RefRow({ r, onOpen }: { r: Reference; onOpen: () => void }) {
  const address = ADDRESSES[r.scheme];
  const Tag = address ? "a" : "div";
  return (
    <li>
      <Tag
        {...(address ? { href: "#", onClick: (e: React.MouseEvent) => e.preventDefault() } : {})}
        title={address ? `Open in ${address}` : undefined}
        className={cn(
          "group flex items-center gap-3 rounded-md px-2 py-1.5",
          address && "transition-colors hover:bg-hairline",
        )}
      >
        <span className="flex min-w-0 flex-1 items-center gap-2">
          <span className="truncate font-mono text-label text-text">{r.id}</span>
          {r.versions.map((v, i) => (
            <span
              key={v}
              className={cn(
                "shrink-0 rounded px-1 font-mono text-micro",
                i === 0 ? "bg-accent-soft text-accent" : "text-faint",
              )}
            >
              {v}
            </span>
          ))}
          {address && (
            <ArrowUpRight className="size-3 shrink-0 text-faint opacity-0 transition-opacity group-hover:opacity-100" />
          )}
        </span>
        <span className="w-24 shrink-0 tabular text-micro text-muted-foreground">
          {r.messages} {r.messages === 1 ? "message" : "messages"}
        </span>
        <span className="hidden w-28 shrink-0 text-micro text-muted-foreground @2xl:flex">
          <Poster handle={r.by} />
        </span>
        <span className="hidden w-48 shrink-0 text-micro @3xl:flex">
          <Where thread={r.thread} onOpen={onOpen} />
        </span>
        <span className="w-16 shrink-0 text-right tabular text-micro text-faint">{ago(r.at)}</span>
      </Tag>
    </li>
  );
}

// ── The view ────────────────────────────────────────────────────────────────

type Kind = "web" | "refs";

export function RoomLinksMock() {
  const empty = typeof window !== "undefined" && new URLSearchParams(window.location.search).get("links") === "empty";
  const web = empty ? [] : WEB_LINKS;
  const refs = empty ? [] : REFERENCES;

  const [kind, setKind] = useState<Kind>("web");
  const [query, setQuery] = useState("");
  const [by, setBy] = useState("");
  const [where, setWhere] = useState("any");
  // The mock's messages aren't in the room, so the thread link goes nowhere.
  const open = () => {};

  const posters = useMemo(
    () => [...new Set([...web.map((l) => l.by), ...refs.map((r) => r.by)])].sort(),
    [web, refs],
  );
  const matches = (x: { by: string; thread: string | null }, text: string) =>
    (!by || x.by === by) &&
    (where === "any" || (where === "channel" ? x.thread === null : x.thread === where)) &&
    (!query || text.toLowerCase().includes(query.toLowerCase()));

  const shownWeb = web.filter((l) => matches(l, `${l.title ?? ""} ${l.url}`)).sort((a, b) => b.at - a.at);
  const shownRefs = refs.filter((r) => matches(r, `${r.scheme}:${r.id}`));

  const days = useMemo(() => {
    const out: { label: string; links: WebLink[] }[] = [];
    for (const l of shownWeb) {
      const label = dayLabel(l.at);
      const last = out.at(-1);
      if (last?.label === label) last.links.push(l);
      else out.push({ label, links: [l] });
    }
    return out;
  }, [shownWeb]);

  const schemes = useMemo(() => {
    const out = new Map<string, Reference[]>();
    for (const r of [...shownRefs].sort((a, b) => b.at - a.at)) out.set(r.scheme, [...(out.get(r.scheme) ?? []), r]);
    return [...out.entries()];
  }, [shownRefs]);

  if (web.length === 0 && refs.length === 0) {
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

  const total = kind === "web" ? web.length : refs.length;
  const shown = kind === "web" ? shownWeb.length : shownRefs.length;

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
              onClick={() => setKind(k)}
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
            aria-label="Search links"
            placeholder={kind === "web" ? "Search titles and addresses" : "Search references"}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            className="min-w-0 flex-1 bg-transparent text-text outline-none placeholder:text-faint"
          />
        </label>
        <Select aria-label="Posted by" value={by} onChange={(e) => setBy(e.target.value)} size="xs">
          <option value="">Anyone</option>
          {posters.map((p) => (
            <option key={p} value={p}>
              {p}
            </option>
          ))}
        </Select>
        <Select aria-label="Posted in" value={where} onChange={(e) => setWhere(e.target.value)} size="xs" className="max-w-56">
          <option value="any">Anywhere</option>
          <option value="channel">The channel</option>
          {THREADS.map((t) => (
            <option key={t} value={t}>
              {t}
            </option>
          ))}
        </Select>
        <span className="ml-auto tabular text-micro text-muted-foreground">
          {shown === total ? `${total} ${kind === "web" ? "links" : "references"}` : `${shown} of ${total}`}
        </span>
      </div>

      <ScrollArea className="min-h-0 flex-1">
        {kind === "web" ? (
          <div className="flex flex-col gap-4 px-3 py-3">
            {days.map((d) => (
              <section key={d.label} aria-label={d.label}>
                <h3 className="mb-1 px-2 text-micro font-medium text-muted-foreground">{d.label}</h3>
                <ul className="flex flex-col">
                  {d.links.map((l, i) => (
                    <WebRow key={`${l.url}-${i}`} link={l} onOpen={open} />
                  ))}
                </ul>
              </section>
            ))}
          </div>
        ) : (
          <div className="flex flex-col gap-4 px-3 py-3">
            {schemes.map(([scheme, rows]) => (
              <section key={scheme} aria-label={scheme}>
                <h3 className="mb-1 flex items-baseline gap-2 px-2 text-micro">
                  <span className="font-mono font-medium text-text">{scheme}</span>
                  <span className="tabular text-faint">{rows.length}</span>
                  <span className="ml-auto text-faint">
                    {ADDRESSES[scheme] ? `Opens in ${ADDRESSES[scheme]}` : "No address set"}
                  </span>
                </h3>
                <ul className="flex flex-col">
                  {rows.map((r) => (
                    <RefRow key={r.id} r={r} onOpen={open} />
                  ))}
                </ul>
              </section>
            ))}
          </div>
        )}
      </ScrollArea>
    </div>
  );
}
