// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useEffect, useMemo, useRef, useState } from "react";
import { fetchMemory, fetchMemoryLinks, type Memory } from "@/lib/api";
import { loadViewAsset } from "@/lib/view-assets";
import {
  THEME_TOKENS,
  VIEW_SANDBOX,
  assetsFor,
  buildViewDocument,
  frameHeight,
  readViewMessage,
  type ViewAsset,
  type ViewSpec,
  type ViewTheme,
} from "@/lib/view-page";

/** How many linked memories a page is given. */
const MAX_LINKED = 25;

/** Whether a color reads as dark, from its luminance. */
function isDark(color: string): boolean {
  const m = /rgba?\(\s*([\d.]+)[,\s]+([\d.]+)[,\s]+([\d.]+)/.exec(color);
  if (!m) return false;
  const [r, g, b] = m.slice(1, 4).map(Number);
  return 0.2126 * r + 0.7152 * g + 0.0722 * b < 128;
}

/** The app's colors and fonts as it shows them now, whatever the theme. */
function readTheme(): ViewTheme {
  const root = getComputedStyle(document.documentElement);
  const colors: Record<string, string> = {};
  for (const token of THEME_TOKENS) {
    const value = root.getPropertyValue(`--${token}`).trim();
    if (value) colors[token] = value;
  }
  return {
    mode: isDark(getComputedStyle(document.body).backgroundColor) ? "dark" : "light",
    colors,
    fonts: {
      sans: root.getPropertyValue("--font-sans").trim() || "system-ui, sans-serif",
      mono: root.getPropertyValue("--font-mono").trim() || "ui-monospace, monospace",
    },
  };
}

/** The app's theme, read again whenever it changes. */
function useViewTheme(): ViewTheme | null {
  const [theme, setTheme] = useState<ViewTheme | null>(null);
  useEffect(() => {
    let last = "";
    const update = () => {
      const next = readTheme();
      const key = JSON.stringify(next);
      if (key !== last) {
        last = key;
        setTheme(next);
      }
    };
    update();
    const watch = new MutationObserver(update);
    watch.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "style", "data-theme"] });
    return () => watch.disconnect();
  }, []);
  return theme;
}

/** A memory as the detail view has it. */
export type PageMemory = Pick<Memory, "key" | "value" | "content_text" | "version" | "created_by" | "tags" | "meta"> & {
  updated_by?: string | null;
  updated_at?: string;
};

/** What a page reads from `mycelium.data()`: the fields of a memory a viewer
 *  can already read, never anything that would act as them. */
function fieldsOf(memory: PageMemory, description?: string) {
  return {
    key: memory.key,
    version: memory.version,
    created_by: memory.created_by,
    updated_by: memory.updated_by ?? null,
    updated_at: memory.updated_at ?? null,
    tags: memory.tags ?? [],
    meta: memory.meta ?? {},
    ...(description !== undefined
      ? { description }
      : { text: memory.content_text ?? (typeof memory.value === "string" ? memory.value : JSON.stringify(memory.value)) }),
  };
}

/** The memory and the memories it links to, as a page is given them. */
function usePageData(memory: PageMemory, description: string, roomName: string | undefined) {
  const [linked, setLinked] = useState<unknown[] | null>(roomName ? null : []);
  useEffect(() => {
    if (!roomName) return;
    let live = true;
    (async () => {
      const { outbound } = await fetchMemoryLinks(roomName, memory.key);
      const targets = [...new Map(outbound.filter((l) => l.resolved && !l.error).map((l) => [l.target, l])).values()];
      const found = await Promise.all(
        targets.slice(0, MAX_LINKED).map(async (link) => {
          const target = await fetchMemory(roomName, link.target);
          return target ? { relation: link.relation ?? link.kind, ...fieldsOf(target) } : null;
        }),
      );
      if (live) setLinked(found.filter(Boolean));
    })().catch(() => live && setLinked([]));
    return () => {
      live = false;
    };
  }, [roomName, memory.key, memory.version]);
  return useMemo(
    () => (linked === null ? null : { memory: fieldsOf(memory, description), links: linked }),
    [linked, memory, description],
  );
}

/** The libraries a page uses, read; `null` while they load. */
function useAssets(spec: ViewSpec): { assets: Partial<Record<ViewAsset, string>> | null; failed: string | null } {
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

/**
 * A `view: html` memory's page, in its sandboxed frame. The frame has scripts
 * and nothing else: an opaque origin, no network, no way to move the app. It
 * gets the memory and what it links to over postMessage, and may ask for its
 * height and to open a memory; nothing else it sends is read.
 */
export function MemoryPageView({
  memory,
  spec,
  roomName,
  onNavigate,
}: {
  memory: PageMemory;
  spec: ViewSpec;
  roomName?: string;
  onNavigate?: (key: string) => void;
}) {
  const frame = useRef<HTMLIFrameElement>(null);
  const theme = useViewTheme();
  const { assets, failed } = useAssets(spec);
  const data = usePageData(memory, spec.description, roomName);
  const [height, setHeight] = useState(160);
  const ready = useRef(false);

  const doc = useMemo(
    () => (theme && assets ? buildViewDocument(spec, theme, assets) : null),
    [spec, theme, assets],
  );

  // A new document is a new page: it says it's ready again.
  const loads = useRef(0);
  const [leftDoc, setLeftDoc] = useState<string | null>(null);
  const left = doc !== null && leftDoc === doc;
  useEffect(() => {
    ready.current = false;
    loads.current = 0;
  }, [doc]);
  // The frame loads its document once. A second load is the page navigating
  // itself, which the app's CSP refuses, leaving an error page: say so instead.
  const onLoad = () => {
    loads.current += 1;
    if (loads.current > 1) setLeftDoc(doc);
  };

  const latest = useRef({ data, onNavigate });
  const send = () => {
    const { data: current } = latest.current;
    if (ready.current && current) frame.current?.contentWindow?.postMessage({ type: "mycelium:data", data: current }, "*");
  };
  useEffect(() => {
    latest.current = { data, onNavigate };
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
        send();
      } else if (msg.type === "mycelium:size") {
        setHeight(frameHeight(msg.height));
      } else if (msg.type === "mycelium:open") {
        latest.current.onNavigate?.(msg.key);
      }
    };
    window.addEventListener("message", onMessage);
    return () => window.removeEventListener("message", onMessage);
  }, []);

  return (
    <div className="min-w-0">
      {spec.unknown.length > 0 && (
        <p className="mb-2 text-micro text-faint">
          This page names {spec.unknown.length === 1 ? "a library" : "libraries"} the app doesn&apos;t have:{" "}
          {spec.unknown.join(", ")}.
        </p>
      )}
      {failed ? (
        <p className="text-label text-muted-foreground">This page couldn&apos;t load: {failed}.</p>
      ) : left ? (
        <p className="text-label text-muted-foreground">
          This page tried to load something outside the app and was stopped. Raw shows its source.
        </p>
      ) : doc ? (
        <iframe
          ref={frame}
          onLoad={onLoad}
          title={`${memory.key}, a page`}
          sandbox={VIEW_SANDBOX}
          srcDoc={doc}
          referrerPolicy="no-referrer"
          className="block w-full border-0"
          style={{ height }}
        />
      ) : (
        <div style={{ height }} aria-busy="true" />
      )}
    </div>
  );
}
