// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

/**
 * A page, in its sandboxed frame: the one frame a `view: html` memory draws in,
 * in the memory view and in a message. The frame has scripts and nothing else:
 * an opaque origin, no network, no way to move the app. It's sent `data` over
 * postMessage once it says it's ready, and may ask for its height and to open
 * a memory; nothing else it sends is read.
 *
 * In a message (`inMessage`), three more things hold, since a message draws the
 * moment it arrives and a channel may hold many:
 * - it's capped at `PAGE_CAP` tall, with Show all;
 * - a page asking to open a memory gets a button for it, never a jump;
 * - it starts only near the viewport, and unloads far out of it, keeping its
 *   height so the channel doesn't move.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { ChevronDown, Play } from "lucide-react";
import { cn } from "@/lib/utils";
import { loadViewAsset } from "@/lib/view-assets";
import {
  VIEW_SANDBOX,
  assetsFor,
  buildViewDocument,
  frameHeight,
  readViewMessage,
  type ViewAsset,
  type ViewSpec,
} from "@/lib/view-page";
import { useViewTheme } from "@/lib/view-theme";
import { useClientSetting } from "@/lib/client-settings";
import { PAGE_CAP } from "@/lib/page-blocks";

/** How long after a load the page has to say `mycelium:ready` before the
 *  frame is taken to have left it. Its helper says so as the document parses,
 *  so this is slack for a slow machine, not a wait anyone sees. */
export const READY_WITHIN_MS = 1500;

/** How far outside the viewport a message's page starts, and past which it
 *  unloads. */
const NEAR = "1200px 0px";

/** The libraries a page uses, read; `null` while they load. */
function useAssets(spec: Pick<ViewSpec, "uses">): { assets: Partial<Record<ViewAsset, string>> | null; failed: string | null } {
  const names = assetsFor(spec.uses).join(",");
  const [state, setState] = useState<{ names: string; assets: Partial<Record<ViewAsset, string>> | null; failed: string | null }>({
    names: "",
    assets: null,
    failed: null,
  });
  useEffect(() => {
    let live = true;
    const wanted = names ? (names.split(",") as ViewAsset[]) : [];
    Promise.all(wanted.map(async (name) => [name, await loadViewAsset(name)] as const))
      .then((pairs) => live && setState({ names, assets: Object.fromEntries(pairs), failed: null }))
      .catch((err: unknown) => live && setState({ names, assets: null, failed: String(err instanceof Error ? err.message : err) }));
    return () => {
      live = false;
    };
  }, [names]);
  return state.names === names ? state : { assets: null, failed: null };
}

/** The nearest ancestor that scrolls, or null for the page itself. */
function scrollParent(el: HTMLElement): HTMLElement | null {
  for (let p = el.parentElement; p; p = p.parentElement) {
    const { overflowY } = getComputedStyle(p);
    if (overflowY === "auto" || overflowY === "scroll") return p;
  }
  return null;
}

/** Whether `el` is near the part of its list that's in view: always true
 *  outside a message. Measured against the list that scrolls it (a channel's
 *  own scroller), not the window, since the window's margin can't reach past
 *  a scroller's edge, and a page clipped there would unload and load again as
 *  the channel shifts. */
function useNear(el: React.RefObject<HTMLElement | null>, watch: boolean): boolean {
  // With nothing to watch with, a page is always near.
  const [near, setNear] = useState(() => !watch || typeof IntersectionObserver === "undefined");
  useEffect(() => {
    if (!watch || !el.current || typeof IntersectionObserver === "undefined") return;
    const observer = new IntersectionObserver((entries) => setNear(entries.some((e) => e.isIntersecting)), {
      root: scrollParent(el.current),
      rootMargin: NEAR,
    });
    observer.observe(el.current);
    return () => observer.disconnect();
  }, [el, watch]);
  return near;
}

export function PageFrame({
  title,
  spec,
  data,
  onOpen,
  inMessage = false,
  onShowAll,
  alt,
}: {
  /** The frame's accessible name. */
  title: string;
  /** In a message, the line shown in the page's place until Run starts it. */
  alt?: string;
  spec: Pick<ViewSpec, "html" | "uses">;
  /** What `mycelium.data()` gives the page; null while it's gathered. */
  data: unknown;
  /** Opens a memory the page asks for. */
  onOpen?: (key: string) => void;
  /** Drawn in a message: capped, opened by a click, started near the viewport. */
  inMessage?: boolean;
  /** Show all, for a page that has somewhere fuller to go (its memory's tab).
   *  Without it, Show all lifts the cap in place. */
  onShowAll?: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);
  const frame = useRef<HTMLIFrameElement>(null);
  const theme = useViewTheme();
  const { assets, failed } = useAssets(spec);
  const near = useNear(box, inMessage);
  const [height, setHeight] = useState(160);
  const [uncapped, setUncapped] = useState(false);
  const [asked, setAsked] = useState<string | null>(null);
  // A page in a message waits for a click before its script runs: any
  // member's page would otherwise run for every reader the moment it scrolls
  // near, and a page busy in a loop costs each of them their machine.
  const [running, setRunning] = useState(!inMessage);
  const ready = useRef(false);

  // A page's code blocks start wrapped or not as the reader's code blocks do.
  const [codeWrap] = useClientSetting("code.wrap");
  const doc = useMemo(
    () => (theme && assets ? buildViewDocument(spec, theme, assets, { codeWrap, inMessage }) : null),
    [spec, theme, assets, codeWrap, inMessage],
  );

  // A new document is a new page: it says it's ready again.
  const [leftDoc, setLeftDoc] = useState<string | null>(null);
  const left = doc !== null && leftDoc === doc;
  // Every load of the page's own document says `mycelium:ready` once (its
  // helper does, while the document is still parsing, so the message can come
  // before or after the frame's `load`). A load with no `ready` to match it is
  // the page having navigated itself, which the app's CSP refuses, leaving an
  // error page: say so instead. Counting loads alone would flag the same
  // document loading again, which a frame does whenever it's remounted, moved
  // in the page, or (in a message) unloaded and started again.
  const loads = useRef(0);
  const readies = useRef(0);
  const awaitingReady = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => {
    ready.current = false;
    loads.current = 0;
    readies.current = 0;
  }, [doc, near]);
  const onLoad = () => {
    loads.current += 1;
    const loadedDoc = doc;
    if (awaitingReady.current) clearTimeout(awaitingReady.current);
    awaitingReady.current = setTimeout(() => {
      awaitingReady.current = null;
      if (readies.current < loads.current) setLeftDoc(loadedDoc);
    }, READY_WITHIN_MS);
  };
  useEffect(
    () => () => {
      if (awaitingReady.current) clearTimeout(awaitingReady.current);
    },
    [],
  );

  const latest = useRef({ data, onOpen, inMessage });
  const send = () => {
    const { data: current } = latest.current;
    if (ready.current && current) frame.current?.contentWindow?.postMessage({ type: "mycelium:data", data: current }, "*");
  };
  useEffect(() => {
    latest.current = { data, onOpen, inMessage };
  });
  useEffect(() => {
    latest.current.data = data;
    send();
  }, [data]);

  useEffect(() => {
    const onMessage = (event: MessageEvent) => {
      if (!frame.current || event.source !== frame.current.contentWindow) return;
      const msg = readViewMessage(event.data);
      if (!msg) return;
      if (msg.type === "mycelium:ready") {
        ready.current = true;
        readies.current += 1;
        send();
      } else if (msg.type === "mycelium:size") {
        setHeight(frameHeight(msg.height));
      } else if (msg.type === "mycelium:open") {
        // In a message, a page can only offer to open something: a click comes first.
        if (latest.current.inMessage) setAsked(msg.key);
        else latest.current.onOpen?.(msg.key);
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  const capped = inMessage && !uncapped && height > PAGE_CAP;
  const shown = capped ? PAGE_CAP : height;

  if (failed) return <p className="text-label text-muted-foreground">This page couldn&apos;t load: {failed}.</p>;
  if (left) {
    return (
      <p className="text-label text-muted-foreground">
        This page tried to load something outside the app and was stopped. Raw shows its source.
      </p>
    );
  }
  // In a message, a page sits in a quiet card, so it reads as one thing set in
  // the prose rather than a second app pasted into it.
  const card = inMessage ? "rounded-lg border border-border bg-surface/40 p-2.5" : "";
  if (!running) {
    return (
      <div ref={box} className={cn("flex min-w-0 items-center gap-3", card)}>
        <span className="min-w-0 flex-1 text-label text-muted-foreground">{alt ?? "A page"}</span>
        <button
          type="button"
          onClick={() => setRunning(true)}
          className="inline-flex shrink-0 items-center gap-1 rounded-md border border-border bg-surface px-2.5 py-1 text-micro font-medium text-text transition-colors hover:bg-hairline"
        >
          <Play className="size-3" />
          Run
        </button>
      </div>
    );
  }
  return (
    // `data-page-frame`: a message's fold leaves a page whole (`message-body.tsx`).
    <div ref={box} className={cn("min-w-0", card)} data-page-frame={inMessage || undefined}>
      <div className="relative">
        {doc && near ? (
          <iframe
            ref={frame}
            onLoad={onLoad}
            title={title}
            sandbox={VIEW_SANDBOX}
            srcDoc={doc}
            referrerPolicy="no-referrer"
            className="block w-full border-0"
            style={{ height: shown }}
          />
        ) : (
          // Out of view, or still loading: the page's last height, so nothing moves.
          <div style={{ height: shown }} aria-busy={!doc || undefined} />
        )}
        {capped && near && (
          <div aria-hidden className="pointer-events-none absolute inset-x-0 bottom-0 h-16 bg-gradient-to-t from-bg to-transparent" />
        )}
      </div>
      {(capped || asked) && (
        <div className="mt-1 flex flex-wrap items-center gap-2">
          {capped && (
            <button
              type="button"
              onClick={() => (onShowAll ? onShowAll() : setUncapped(true))}
              className="inline-flex items-center gap-1 rounded-md border border-border bg-surface px-2.5 py-1 text-micro font-medium text-muted-foreground transition-colors hover:bg-hairline hover:text-text"
            >
              <ChevronDown className="size-3.5" />
              Show all
            </button>
          )}
          {asked && (
            <button
              type="button"
              onClick={() => {
                onOpen?.(asked);
                setAsked(null);
              }}
              className="rounded-md border border-border bg-surface px-2.5 py-1 font-mono text-micro text-accent transition-colors hover:bg-hairline"
            >
              Open {asked}
            </button>
          )}
        </div>
      )}
    </div>
  );
}
