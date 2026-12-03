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
  "vega-lite": ["vega", "vega-lite", "vega-embed", "vega-interpreter"],
  cytoscape: ["cytoscape"],
  lucide: ["lucide"],
  katex: ["katex"],
  marked: ["marked"],
  prism: ["prism", "prism-python", "prism-bash", "prism-json", "prism-typescript", "prism-yaml", "prism-diff", "prism-sql"],
  papaparse: ["papaparse"],
  "date-fns": ["date-fns"],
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

/** Vega-Lite drawn in the app's colors, with Vega's expression interpreter in
 *  place of the code it would otherwise compile with `new Function`, which the
 *  page's CSP refuses. No actions menu: it only links out. */
function vegaSetup(theme: ViewTheme): string {
  const c = theme.colors;
  const muted = c["muted-foreground"];
  const config = {
    background: "transparent",
    font: theme.fonts.sans,
    view: { stroke: null },
    axis: { labelColor: muted, titleColor: c.text, domainColor: c.border, gridColor: c.border, tickColor: c.border },
    legend: { labelColor: muted, titleColor: c.text },
    title: { color: c.text },
    mark: { color: c.accent },
    range: { category: [c.accent, c.yellow, c.green, c.red, muted].filter(Boolean) },
  };
  return `(() => {
  const embed = window.vegaEmbed;
  const config = ${JSON.stringify(config)};
  window.vegaEmbed = (el, spec, opts = {}) => embed(el, spec, {
    actions: false, renderer: "svg", ...opts, ast: true, expr: vega.expressionInterpreter,
    config: { ...config, ...(opts.config || {}) },
  });
})();`;
}

/** KaTeX writes MathML, which the browser draws with its own fonts: its HTML
 *  output needs font files the page can't load. */
const KATEX_SETUP = `(() => {
  const render = katex.render, toString = katex.renderToString;
  const defaults = { output: "mathml", throwOnError: false };
  katex.render = (tex, el, opts) => render(tex, el, { ...defaults, ...opts });
  katex.renderToString = (tex, opts) => toString(tex, { ...defaults, ...opts });
})();`;

/** Lucide's icons, all of them, with no need to pass them in. */
const LUCIDE_SETUP = `(() => {
  const create = lucide.createIcons;
  lucide.createIcons = (opts = {}) => create({ icons: lucide.icons, ...opts });
})();`;

/** Prism's code colors, from the app's tokens. */
const PRISM_STYLE = `
pre[class*="language-"] { background: var(--color-surface); padding: .75em 1em; border-radius: 6px; overflow: auto; }
code[class*="language-"], pre[class*="language-"] { font-family: var(--font-mono); font-size: 12.5px; color: var(--color-text); }
.token.comment, .token.prolog, .token.doctype { color: var(--color-faint); }
.token.keyword, .token.boolean, .token.atrule, .token.important { color: var(--color-accent); }
.token.string, .token.char, .token.inserted, .token.attr-value { color: var(--color-green); }
.token.number, .token.constant, .token.symbol { color: var(--color-yellow); }
.token.function, .token.class-name { color: var(--color-text); font-weight: 600; }
.token.operator, .token.punctuation { color: var(--color-muted-foreground); }
.token.deleted, .token.regex { color: var(--color-red); }
.token.tag, .token.property, .token.selector { color: var(--color-accent); }`;

/**
 * Vega's expression interpreter ships only as an ES module that imports three
 * helpers from `vega-util`, which Vega's own bundle exposes. This makes it a
 * classic script that reads them from `window.vega` and adds the interpreter
 * there. It throws when either line has changed, so an upgrade fails here
 * rather than quietly leaving Vega compiling code the CSP refuses.
 */
export function classicVegaInterpreter(source: string): string {
  const imports = /^import \{ ([\w, ]+) \} from 'vega-util';$/m;
  const exported = /^export \{ expression as expressionInterpreter \};$/m;
  const names = imports.exec(source)?.[1];
  if (!names || !exported.test(source)) {
    throw new Error("vega-interpreter's module lines changed; update classicVegaInterpreter");
  }
  const body = source
    .replace(imports, `const { ${names} } = window.vega;`)
    .replace(exported, "window.vega.expressionInterpreter = expression;");
  return `(() => {\n${body}\n})();`;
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
    .map((name) => {
      const source = assets[name];
      if (typeof source !== "string") return null;
      return name === "vega-interpreter" ? classicVegaInterpreter(source) : source;
    })
    .filter((source): source is string => source !== null)
    .map((source) => `<script>${scriptText(source)}</script>`);
  const setup: string[] = [];
  if (spec.uses.includes("mermaid")) setup.push(mermaidSetup(theme));
  if (spec.uses.includes("preact")) {
    // The standalone build is an ES module; give classic scripts its exports.
    setup.push("window.preact = window.htmPreact;");
  }
  if (spec.uses.includes("vega-lite")) setup.push(vegaSetup(theme));
  if (spec.uses.includes("katex")) setup.push(KATEX_SETUP);
  if (spec.uses.includes("lucide")) setup.push(LUCIDE_SETUP);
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
${spec.uses.includes("prism") ? `<style>${PRISM_STYLE}</style>` : ""}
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
