// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The page's one Mermaid: a hidden, sandboxed renderer frame that turns every
 * diagram's source into SVG, so ten diagrams load Mermaid once rather than ten
 * times.
 *
 * The frame is made on the first diagram and lives as long as the page. A new
 * theme makes a new frame, since Mermaid draws its colors into the SVG, and
 * every diagram asks again. A request names its answer by id, and an answer is
 * read only from that frame. Drawn diagrams are kept by theme and source, so the
 * same diagram drawn twice (a message and its expanded view, two messages
 * quoting it) is rendered once.
 *
 * The SVG that comes back is untrusted. Callers only ever draw it inside a
 * diagram's own sandboxed frame (`buildMermaidDocument`), never in the app.
 */

import { loadViewAsset } from "@/lib/view-assets";
import {
  VIEW_SANDBOX,
  buildMermaidRendererDocument,
  readRendererMessage,
  type ViewTheme,
} from "@/lib/view-page";

/** A diagram that didn't parse, or that the renderer couldn't draw. */
export class DiagramError extends Error {}

interface Renderer {
  theme: string;
  frame: HTMLIFrameElement;
  ready: Promise<void>;
  pending: Map<string, { resolve: (svg: string) => void; reject: (err: Error) => void }>;
}

let renderer: Renderer | null = null;
let listening = false;
let requests = 0;
/** Drawn diagrams, by theme and source. */
const drawn = new Map<string, Promise<string>>();

function onMessage(event: MessageEvent) {
  const current = renderer;
  if (!current || event.source !== current.frame.contentWindow) return;
  const msg = readRendererMessage(event.data);
  if (!msg) return;
  if (msg.type === "mycelium:renderer-ready") return readyFor.get(current)?.();
  const waiting = current.pending.get(msg.id);
  if (!waiting) return;
  current.pending.delete(msg.id);
  if (msg.type === "mycelium:rendered") waiting.resolve(msg.svg);
  else waiting.reject(new DiagramError("couldn't draw this diagram"));
}

/** How each renderer is told it's ready, kept apart from the renderer itself. */
const readyFor = new WeakMap<Renderer, () => void>();

/** The renderer for `theme`, made (and the last one dropped) when it's new. */
function rendererFor(theme: ViewTheme): Renderer {
  const key = JSON.stringify(theme);
  if (renderer && renderer.theme === key) return renderer;
  if (renderer) {
    // Diagrams drawn in the old colors are asked for again in the new ones.
    renderer.frame.remove();
    for (const k of drawn.keys()) if (k.startsWith(`${renderer.theme}\n`)) drawn.delete(k);
  }
  if (!listening) {
    window.addEventListener("message", onMessage);
    listening = true;
  }
  const frame = document.createElement("iframe");
  frame.title = "Diagram renderer";
  frame.setAttribute("sandbox", VIEW_SANDBOX);
  frame.setAttribute("aria-hidden", "true");
  frame.setAttribute("referrerpolicy", "no-referrer");
  frame.tabIndex = -1;
  // Laid out, so Mermaid can measure its words, but never seen or reached.
  frame.style.cssText =
    "position:fixed;left:-10000px;top:0;width:1200px;height:900px;border:0;visibility:hidden;pointer-events:none;";
  let markReady: () => void = () => {};
  const ready = new Promise<void>((resolve) => {
    markReady = resolve;
  });
  const next: Renderer = { theme: key, frame, ready, pending: new Map() };
  readyFor.set(next, markReady);
  renderer = next;
  document.body.appendChild(frame);
  loadViewAsset("mermaid")
    .then((mermaid) => {
      if (renderer === next) frame.srcdoc = buildMermaidRendererDocument(theme, mermaid);
    })
    .catch(() => {
      for (const waiting of next.pending.values()) waiting.reject(new DiagramError("couldn't load Mermaid"));
      next.pending.clear();
    });
  return next;
}

/** The SVG for `source` in `theme`, drawn `width` pixels wide (the frame it
 *  will be shown in: a gantt lays itself out to its width), or a
 *  {@link DiagramError}. */
export function renderMermaid(source: string, theme: ViewTheme, width: number): Promise<string> {
  const current = rendererFor(theme);
  const key = `${current.theme}\n${Math.round(width)}\n${source}`;
  const known = drawn.get(key);
  if (known) return known;
  requests += 1;
  const id = `d${requests}`;
  const answer = new Promise<string>((resolve, reject) => {
    current.pending.set(id, { resolve, reject });
  });
  void current.ready.then(() => {
    current.frame.contentWindow?.postMessage({ type: "mycelium:render", id, source, width }, "*");
  });
  drawn.set(key, answer);
  // A diagram that failed is asked again next time, in case Mermaid didn't load.
  answer.catch(() => drawn.delete(key));
  return answer;
}

/** For tests: forget the renderer and everything it drew. */
export function resetMermaidRenderer() {
  renderer?.frame.remove();
  renderer = null;
  drawn.clear();
  if (listening) {
    window.removeEventListener("message", onMessage);
    listening = false;
  }
}

/** For tests: the renderer frame, if one has been made. */
export function mermaidRendererFrame(): HTMLIFrameElement | null {
  return renderer?.frame ?? null;
}
