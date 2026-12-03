// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A memory that renders as a small page: frontmatter `view: html`, a plain
 * description, and the page in a fenced `html` block in the body.
 *
 * The page runs in an `<iframe srcdoc sandbox="allow-scripts">`, never with
 * `allow-same-origin`, so it has an opaque origin: no app storage, no sign-in,
 * no hub calls as the viewer. Its libraries are inlined into the document, so
 * its CSP allows no source at all and the page has no network. Data reaches it
 * one way, over postMessage; it can ask the app to resize its frame and to open
 * a memory, and the app decides.
 */

/** The libraries a page can name in `uses:`. Each is a pinned npm dependency
 *  of the app, inlined into the page so nothing is fetched from inside it. */
export const VIEW_LIBRARIES = {
  mermaid: ["mermaid"],
  plot: ["d3", "plot"],
  d3: ["d3"],
  preact: ["preact"],
  tailwind: ["tailwind"],
} as const;

export type ViewLibrary = keyof typeof VIEW_LIBRARIES;
export type ViewAsset = (typeof VIEW_LIBRARIES)[ViewLibrary][number];

/** What the frame allows. No source is allowed for anything but the inline
 *  scripts and styles the page itself is made of, and images drawn in it. */
export const VIEW_CSP = [
  "default-src 'none'",
  "script-src 'unsafe-inline'",
  "style-src 'unsafe-inline'",
  "img-src data: blob:",
  "font-src data:",
  "connect-src 'none'",
  "frame-src 'none'",
  "child-src 'none'",
  "worker-src 'none'",
  "media-src 'none'",
  "object-src 'none'",
  "manifest-src 'none'",
  "form-action 'none'",
  "base-uri 'none'",
].join("; ");

/** The iframe's sandbox: scripts, and nothing else. Never `allow-same-origin`,
 *  `allow-top-navigation`, `allow-popups`, `allow-forms` or `allow-modals`. */
export const VIEW_SANDBOX = "allow-scripts";

export interface ViewSpec {
  /** The page, from the body's first fenced `html` block. */
  html: string;
  /** The body around the fence: the plain description search embeds. */
  description: string;
  /** The libraries `uses:` named that the app has, in the order named. */
  uses: ViewLibrary[];
  /** Names in `uses:` the app doesn't have. */
  unknown: string[];
}

const FENCE = /(^|\n)(`{3,}|~{3,})[ \t]*html[ \t]*\n([\s\S]*?)\n\2[ \t]*(?=\n|$)/;

function namesOf(uses: unknown): string[] {
  if (Array.isArray(uses)) return uses.map(String);
  if (typeof uses === "string") return uses.split(/[\s,]+/);
  return [];
}

/** The page a memory renders as, or `null` when it isn't a `view: html`
 *  memory or has no fenced `html` block to render. */
export function viewOf(meta: Record<string, unknown> | null | undefined, body: string): ViewSpec | null {
  if (!meta || String(meta.view ?? "").trim().toLowerCase() !== "html") return null;
  const match = FENCE.exec(body);
  if (!match) return null;
  const uses: ViewLibrary[] = [];
  const unknown: string[] = [];
  for (const raw of namesOf(meta.uses)) {
    const name = raw.trim().toLowerCase();
    if (!name) continue;
    if (name in VIEW_LIBRARIES) {
      if (!uses.includes(name as ViewLibrary)) uses.push(name as ViewLibrary);
    } else if (!unknown.includes(name)) {
      unknown.push(name);
    }
  }
  const description = (body.slice(0, match.index) + body.slice(match.index + match[0].length)).trim();
  return { html: match[3], description, uses, unknown };
}

/** The assets a page's libraries need, each once, in load order. */
export function assetsFor(uses: ViewLibrary[]): ViewAsset[] {
  const out: ViewAsset[] = [];
  for (const name of uses) {
    for (const asset of VIEW_LIBRARIES[name]) if (!out.includes(asset)) out.push(asset);
  }
  return out;
}

/** The colors and fonts a page is drawn in: the app's own, as it shows now. */
export interface ViewTheme {
  mode: "light" | "dark";
  colors: Record<string, string>;
  fonts: { sans: string; mono: string };
}

/** The app's tokens a page gets, by the name it reads them under. */
export const THEME_TOKENS = [
  "bg",
  "surface",
  "paper",
  "elevated",
  "text",
  "prose",
  "muted-foreground",
  "faint",
  "border",
  "accent",
  "accent-fg",
  "accent-soft",
  "green",
  "yellow",
  "red",
] as const;

/** Text safe inside a `<script>` element: nothing in it can close the element. */
function scriptText(source: string): string {
  return source.replace(/<\/(script)/gi, "<\\/$1").replace(/<!--/g, "<\\!--");
}

function cssVars(theme: ViewTheme): string {
  const lines = Object.entries(theme.colors).map(([name, value]) => `--color-${name}: ${value};`);
  lines.push(`--font-sans: ${theme.fonts.sans};`, `--font-mono: ${theme.fonts.mono};`);
  return lines.join(" ");
}

/** The `mycelium` helper every page gets, before its libraries and its own code. */
function helperSource(theme: ViewTheme): string {
  return `(() => {
  // WebRTC reaches any STUN or TURN server, and no CSP covers it, so the page
  // goes without it. A child frame can't bring it back: the frame's CSP
  // refuses one.
  for (const name of Object.getOwnPropertyNames(window)) {
    if (/^(webkit)?RTC/.test(name)) {
      try { Object.defineProperty(window, name, { value: undefined, writable: false, configurable: false }); } catch {}
    }
  }
  const host = window.parent;
  const theme = Object.freeze(${JSON.stringify(theme)});
  let resolve;
  const data = new Promise((r) => { resolve = r; });
  let last = 0;
  const size = () => {
    const h = Math.ceil(document.documentElement.getBoundingClientRect().height);
    if (h !== last) { last = h; host.postMessage({ type: "mycelium:size", height: h }, "*"); }
  };
  window.addEventListener("message", (e) => {
    if (e.source !== host || !e.data || e.data.type !== "mycelium:data") return;
    resolve(e.data.data);
  });
  window.mycelium = Object.freeze({
    theme,
    data: () => data,
    size,
    open: (key) => host.postMessage({ type: "mycelium:open", key: String(key) }, "*"),
  });
  new ResizeObserver(size).observe(document.documentElement);
  window.addEventListener("load", size);
  host.postMessage({ type: "mycelium:ready" }, "*");
})();`;
}

/** Mermaid, drawn in the app's colors, rendering every `<pre class="mermaid">`. */
function mermaidSetup(theme: ViewTheme): string {
  const c = theme.colors;
  const vars = {
    darkMode: theme.mode === "dark",
    background: c.bg,
    primaryColor: c.surface,
    primaryTextColor: c.text,
    primaryBorderColor: c.border,
    lineColor: c["muted-foreground"],
    secondaryColor: c["accent-soft"],
    tertiaryColor: c.paper,
    edgeLabelBackground: c.bg,
    textColor: c.text,
    fontFamily: theme.fonts.sans,
  };
  return `mermaid.initialize({ startOnLoad: true, securityLevel: "strict", theme: "base", themeVariables: ${JSON.stringify(vars)} });`;
}

/** Tailwind's utilities named after the app's tokens: `bg-surface`, `text-accent`. */
function tailwindTheme(theme: ViewTheme): string {
  const lines = Object.keys(theme.colors).map((name) => `--color-${name}: var(--color-${name});`);
  return `@theme inline { ${lines.join(" ")} --font-sans: var(--font-sans); --font-mono: var(--font-mono); }`;
}

/** The whole document the frame loads. `assets` holds each library's source. */
export function buildViewDocument(
  spec: Pick<ViewSpec, "html" | "uses">,
  theme: ViewTheme,
  assets: Partial<Record<ViewAsset, string>>,
): string {
  const scripts = assetsFor(spec.uses)
    .map((name) => assets[name])
    .filter((source): source is string => typeof source === "string")
    .map((source) => `<script>${scriptText(source)}</script>`);
  const setup: string[] = [];
  if (spec.uses.includes("mermaid")) setup.push(mermaidSetup(theme));
  if (spec.uses.includes("preact")) {
    // The standalone build is an ES module; give classic scripts its exports.
    setup.push("window.preact = window.htmPreact;");
  }
  return `<!doctype html>
<html class="${theme.mode}" style="color-scheme: ${theme.mode}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${VIEW_CSP}">
<meta http-equiv="x-dns-prefetch-control" content="off">
<meta name="referrer" content="no-referrer">
<style>
:root { ${cssVars(theme)} }
html, body { margin: 0; background: transparent; color: var(--color-text); font-family: var(--font-sans); font-size: 14px; line-height: 1.5; }
body { padding: 1px 0; }
</style>
${spec.uses.includes("tailwind") ? `<style type="text/tailwindcss">${tailwindTheme(theme)}</style>` : ""}
<script>${scriptText(helperSource(theme))}</script>
${scripts.join("\n")}
${setup.length ? `<script>${setup.join("\n")}</script>` : ""}
</head>
<body>
${spec.html}
</body>
</html>`;
}

/** What the app reads a page's message as, or `null` for anything else. */
export type ViewMessage =
  | { type: "mycelium:ready" }
  | { type: "mycelium:size"; height: number }
  | { type: "mycelium:open"; key: string };

const MAX_KEY = 512;

export function readViewMessage(data: unknown): ViewMessage | null {
  if (!data || typeof data !== "object") return null;
  const msg = data as Record<string, unknown>;
  switch (msg.type) {
    case "mycelium:ready":
      return { type: "mycelium:ready" };
    case "mycelium:size":
      return typeof msg.height === "number" && Number.isFinite(msg.height)
        ? { type: "mycelium:size", height: msg.height }
        : null;
    case "mycelium:open":
      return typeof msg.key === "string" && msg.key.trim() && msg.key.length <= MAX_KEY
        ? { type: "mycelium:open", key: msg.key.trim() }
        : null;
    default:
      return null;
  }
}

/** The frame's height for what the page asked: never collapsed, never runaway. */
export function frameHeight(asked: number): number {
  return Math.min(Math.max(Math.round(asked), 48), 2400);
}
