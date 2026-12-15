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
  const description = (body.slice(0, match.index) + body.slice(match.index + match[0].length)).trim();
  return { html: match[3], description, ...usesOf(meta.uses) };
}

/** The libraries a `uses:` names (a list, or text split on commas and
 *  spaces): those the app has, each once in the order named, and the rest. */
export function usesOf(raw: unknown): Pick<ViewSpec, "uses" | "unknown"> {
  const uses: ViewLibrary[] = [];
  const unknown: string[] = [];
  for (const item of namesOf(raw)) {
    const name = item.trim().toLowerCase();
    if (!name) continue;
    if (name in VIEW_LIBRARIES) {
      if (!uses.includes(name as ViewLibrary)) uses.push(name as ViewLibrary);
    } else if (!unknown.includes(name)) {
      unknown.push(name);
    }
  }
  return { uses, unknown };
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
  "border2",
  "accent",
  "accent-fg",
  "accent-soft",
  "green",
  "yellow",
  "red",
  // The categorical set the board's lanes use, tuned per theme: what a chart
  // colors its series, slices and branches with.
  "lane-1",
  "lane-2",
  "lane-3",
  "lane-4",
  "lane-5",
  "lane-6",
  "lane-7",
  "lane-8",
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

/** WebRTC reaches any STUN or TURN server, and no CSP covers it, so a sandboxed
 *  document goes without it. A child frame can't bring it back: its CSP refuses
 *  one. */
function webrtcLockdown(): string {
  return `for (const name of Object.getOwnPropertyNames(window)) {
  if (/^(webkit)?RTC/.test(name)) {
    try { Object.defineProperty(window, name, { value: undefined, writable: false, configurable: false }); } catch {}
  }
}`;
}

/** The tallest a page's frame grows; a page taller than this scrolls inside it. */
export const FRAME_MAX = 2400;

/** Below this width a page's frame is `narrow`, as in a chat column; below
 *  `PAGE_WIDE` it's `medium`, and `wide` above. In px of the frame, not the window. */
export const PAGE_NARROW = 480;
export const PAGE_WIDE = 768;

/** Ready-made layout every page has, for the frame's width: a grid that fits
 *  as many columns as there's room for, a row that wraps, a table that scrolls
 *  sideways rather than squash, and a way to drop something when narrow. */
const LAYOUT_STYLE = `
.m-grid { display: grid; gap: 12px; grid-template-columns: repeat(auto-fill, minmax(min(220px, 100%), 1fr)); }
.m-row { display: flex; flex-wrap: wrap; align-items: baseline; gap: 8px 16px; }
.m-table { display: block; max-width: 100%; overflow-x: auto; }
.m-table > table { min-width: 100%; }
.narrow .m-hide-narrow { display: none !important; }
.narrow .m-grid { grid-template-columns: 1fr; }`;

/** The app's own look for plain html, the way a message's prose is set
 *  (`.markdown-body` in globals.css): headings on the chat's small scale, and
 *  paragraphs, lists, tables, code, links and buttons on the tokens. Inside
 *  `:where()`, so it weighs nothing and any style the page sets wins. */
const ELEMENT_STYLE = `
:where(h1, h2, h3, h4, h5, h6) { margin: 0.9em 0 0.4em; color: var(--color-text); font-weight: 700; line-height: 1.35; }
:where(h1) { font-size: 1.2em; } :where(h2) { font-size: 1.1em; } :where(h3) { font-size: 1.05em; } :where(h4, h5, h6) { font-size: 1em; }
:where(body > :first-child, .m-grid > *, .m-row > *) { margin-top: 0; }
:where(p) { margin: 0.5em 0; line-height: 1.55; color: var(--color-prose); }
:where(ul, ol) { margin: 0.5em 0; padding-left: 1.4em; }
:where(li) { margin: 0.15em 0; line-height: 1.55; color: var(--color-prose); }
:where(a) { color: var(--color-accent); text-decoration: underline; text-underline-offset: 2px; }
:where(code, kbd) { font-family: var(--font-mono); font-size: 0.9em; padding: 1px 4px; border: 1px solid var(--color-border); border-radius: 4px; background: var(--color-surface); }
:where(pre) { font-family: var(--font-mono); font-size: 12px; line-height: 1.5; padding: 8px 10px; border: 1px solid var(--color-border); border-radius: 6px; background: var(--color-surface); overflow-x: auto; }
:where(pre code) { padding: 0; border: 0; background: none; font-size: inherit; }
:where(table) { border-collapse: collapse; font-size: 13px; }
:where(th) { text-align: left; font-weight: 500; color: var(--color-muted-foreground); padding: 4px 10px; border-bottom: 1px solid var(--color-border); }
:where(td) { padding: 4px 10px; border-bottom: 1px solid var(--color-border); color: var(--color-prose); }
:where(hr) { border: 0; border-top: 1px solid var(--color-border); margin: 0.8em 0; }
:where(button) { font: inherit; font-size: 13px; color: var(--color-text); background: var(--color-surface); border: 1px solid var(--color-border); border-radius: 6px; padding: 3px 10px; cursor: pointer; }
:where(button:hover) { background: var(--color-elevated); }`;

/** A page in a message, held to the chat's look: its base font and size are
 *  the chat's whatever it sets, and no heading grows past the chat's own. */
const IN_MESSAGE_STYLE = `
html, body { font-family: var(--font-sans) !important; font-size: 14px !important; background: transparent !important; }
h1 { font-size: 1.2em !important; } h2 { font-size: 1.1em !important; } h3, h4, h5, h6 { font-size: 1.05em !important; }`;

/** The `mycelium` helper every page gets, before its libraries and its own code. */
export function helperSource(theme: ViewTheme): string {
  return `(() => {
  ${webrtcLockdown()}
  const host = window.parent;
  const theme = Object.freeze(${JSON.stringify(theme)});
  let resolve;
  const data = new Promise((r) => { resolve = r; });
  let last = 0;
  // How wide the frame is, as a class on <html>: narrow (a chat column),
  // medium or wide. A page styles by it with no breakpoints of its own.
  const width = () => {
    const w = document.documentElement.clientWidth;
    const now = w < ${PAGE_NARROW} ? "narrow" : w < ${PAGE_WIDE} ? "medium" : "wide";
    const html = document.documentElement.classList;
    for (const c of ["narrow", "medium", "wide"]) html.toggle(c, c === now);
  };
  width();
  window.addEventListener("resize", width);
  const size = () => {
    const h = Math.ceil(document.documentElement.getBoundingClientRect().height);
    // The frame grows to the page, so the page scrolls itself only past the
    // frame's cap. Below it, no scrollbar: one shown in the moment the frame
    // is shorter than the page would narrow it, rewrap a line and change its
    // height again, and the page would shake until it settled.
    document.documentElement.style.overflowY = h > ${FRAME_MAX} ? "auto" : "hidden";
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
  // Hidden from the start, until the first measure says the page is past the cap.
  document.documentElement.style.overflowY = "hidden";
  new ResizeObserver(size).observe(document.documentElement);
  window.addEventListener("load", size);
  host.postMessage({ type: "mycelium:ready" }, "*");
})();`;
}

/** Mermaid's colors for one theme. `background` is the diagram's own paper. */
function mermaidThemeVariables(theme: ViewTheme, background: string | undefined) {
  const c = theme.colors;
  // Every kind that colors by series (pie slices, mindmap and timeline
  // branches, journey sections, kanban columns, radar curves, git branches,
  // chart bars) takes the lanes, in order. A theme without lanes falls back to
  // the accent and the state colors.
  const lanes = [1, 2, 3, 4, 5, 6, 7, 8]
    .map((n) => c[`lane-${n}`])
    .filter((v): v is string => Boolean(v));
  const series = lanes.length ? lanes : [c.accent, c.green, c.yellow, c.red].filter(Boolean);
  const at = (i: number) => series[i % series.length];
  // Text on a lane fill: the page's background reads on every lane, light or dark.
  const onSeries = c.bg;
  const indexed = (prefix: string, n: number, value: (i: number) => string) =>
    Object.fromEntries(Array.from({ length: n }, (_, i) => [`${prefix}${i}`, value(i)]));
  return {
    darkMode: theme.mode === "dark",
    background,
    // A box is a card on the page: `elevated` with the stronger border, so it
    // and its words read against the chat behind it. `surface` was barely off
    // the page.
    primaryColor: c.elevated,
    primaryTextColor: c.text,
    primaryBorderColor: c.border2 ?? c.border,
    lineColor: c["muted-foreground"],
    secondaryColor: c["accent-soft"],
    tertiaryColor: c.paper,
    edgeLabelBackground: c.bg,
    textColor: c.text,
    fontFamily: theme.fonts.sans,
    // Notes: the accent's tint, not mermaid's yellow.
    noteBkgColor: c["accent-soft"],
    noteBorderColor: c.accent,
    noteTextColor: c.text,
    // Series colors.
    ...indexed("cScale", 12, at),
    ...indexed("cScaleLabel", 12, () => onSeries),
    ...Object.fromEntries(Array.from({ length: 12 }, (_, i) => [`pie${i + 1}`, at(i)])),
    pieStrokeColor: c.bg,
    pieOuterStrokeColor: c.border,
    pieSectionTextColor: onSeries,
    pieTitleTextColor: c.text,
    pieLegendTextColor: c.text,
    // A user journey's sections.
    ...indexed("fillType", 8, at),
    // C4's people; its systems keep mermaid's own colors, which no theme sets.
    personBkg: c.accent,
    personBorder: c.accent,
    ...indexed("git", 8, at),
    ...indexed("gitBranchLabel", 8, () => onSeries),
    ...indexed("gitInv", 8, () => c.bg),
    commitLabelColor: c.text,
    commitLabelBackground: c.surface,
    xyChart: {
      plotColorPalette: series.join(","),
      backgroundColor: "transparent",
      titleColor: c.text,
      xAxisLabelColor: c["muted-foreground"],
      yAxisLabelColor: c["muted-foreground"],
      xAxisTitleColor: c["muted-foreground"],
      yAxisTitleColor: c["muted-foreground"],
      xAxisLineColor: c.border,
      yAxisLineColor: c.border,
      xAxisTickColor: c.border,
      yAxisTickColor: c.border,
    },
    // Quadrants: the card steps, so the points and words carry it.
    quadrant1Fill: c.surface,
    quadrant2Fill: c["accent-soft"],
    quadrant3Fill: c.bg,
    quadrant4Fill: c.surface,
    quadrant1TextFill: c.text,
    quadrant2TextFill: c.text,
    quadrant3TextFill: c["muted-foreground"],
    quadrant4TextFill: c.text,
    quadrantPointFill: c.accent,
    quadrantPointTextFill: c.text,
    quadrantTitleFill: c.text,
    quadrantXAxisTextFill: c["muted-foreground"],
    quadrantYAxisTextFill: c["muted-foreground"],
    quadrantInternalBorderStrokeFill: c.border,
    quadrantExternalBorderStrokeFill: c.border,
    // Gantt: tasks in the accent, done ones quieter, the grid a hairline.
    sectionBkgColor: c.surface,
    altSectionBkgColor: "transparent",
    sectionBkgColor2: c.surface,
    taskBkgColor: c["accent-soft"],
    taskBorderColor: c.accent,
    taskTextColor: c.text,
    taskTextLightColor: c.text,
    taskTextDarkColor: c.text,
    taskTextOutsideColor: c.text,
    activeTaskBkgColor: c.accent,
    activeTaskBorderColor: c.accent,
    doneTaskBkgColor: c.elevated,
    doneTaskBorderColor: c.border,
    critBkgColor: c.red,
    critBorderColor: c.red,
    gridColor: c.border,
    todayLineColor: c.accent,
  };
}

/**
 * Mermaid's shapes in the app's own look. Nothing in the app casts a shadow,
 * so mermaid's drop shadows go. Boxes take the cards' rounded corners, and a
 * node's words are the body size at medium weight, so they read in a chat.
 */
const MERMAID_CSS = [
  "* { filter: none !important; }",
  ".node rect, .actor, rect.actor, .classGroup rect, .stateGroup rect, .er.entityBox, .entityBox { rx: 6px; ry: 6px; }",
  ".nodeLabel, .label, .actor tspan, .messageText, .noteText, .er.entityLabel { font-size: 14px; font-weight: 500; }",
].join("\n");

/** Mermaid, drawn in the app's colors, rendering every `<pre class="mermaid">`. */
function mermaidSetup(theme: ViewTheme): string {
  const vars = mermaidThemeVariables(theme, theme.colors.bg);
  return `mermaid.initialize({ startOnLoad: true, securityLevel: "strict", theme: "base", themeVariables: ${JSON.stringify(vars)} });`;
}

/** How tall a diagram's place is while it's still being drawn. */
export const DIAGRAM_MIN_HEIGHT = 180;

/** How tall a diagram is drawn in place before its foot is cropped and the
 *  large view is the way to see the rest: about a screen's half in a message,
 *  more on a memory, which is read as a page. */
export const DIAGRAM_CAP = { message: 480, memory: 720 } as const;

/** How far a wide diagram shrinks to fit the column. Below this its words are
 *  under about 9px, so it keeps this scale and its right side is cropped. */
export const DIAGRAM_MIN_SCALE = 0.7;

/** Mermaid's settings, the same for every diagram: strict, in the app's colors. */
function mermaidInit(theme: ViewTheme): string {
  const vars = mermaidThemeVariables(theme, "transparent");
  // A gantt's axis as "Mar 4", which fits under a day; the default full date overlaps.
  return `mermaid.initialize({ startOnLoad: false, securityLevel: "strict", theme: "base", themeVariables: ${JSON.stringify(vars)}, themeCSS: ${JSON.stringify(MERMAID_CSS)}, gantt: { axisFormat: "%b %-d" }, logLevel: "fatal" });`;
}

/**
 * The page's one copy of Mermaid: a hidden frame, sandboxed like every diagram
 * frame (no network, no same-origin), that turns diagram source into SVG.
 *
 * The app sends `{ type: "mycelium:render", id, source, width }`, the width
 * being that of the frame the diagram will be shown in. The frame answers
 * `{ type: "mycelium:rendered", id, svg }`, or `mycelium:render-error` when the
 * source doesn't parse, one diagram at a time in the order asked. It reads
 * nothing but those requests, and only from the app. The SVG it returns is
 * still untrusted: it is only ever drawn inside a diagram's own sandboxed
 * frame ({@link buildMermaidDocument}), never in the app.
 */
export function buildMermaidRendererDocument(theme: ViewTheme, mermaidSource: string): string {
  const client = `
${webrtcLockdown()}
const host = window.parent;
let queue = Promise.resolve();
let n = 0;
let ready = false;
try {
  if (typeof mermaid === "undefined") throw new Error("mermaid missing");
  ${mermaidInit(theme)}
  ready = true;
} catch (err) {}
window.addEventListener("message", (e) => {
  if (e.source !== host || !e.data || e.data.type !== "mycelium:render") return;
  const id = e.data.id;
  const source = e.data.source;
  const width = e.data.width;
  if (typeof id !== "string" || typeof source !== "string") return;
  queue = queue.then(async () => {
    try {
      if (!ready) throw new Error("mermaid missing");
      // Drawn as wide as the frame it will be shown in: a gantt lays itself
      // out to the width it's given.
      document.body.style.width =
        typeof width === "number" && width > 0 && width < 10000 ? Math.round(width) + "px" : "";
      await mermaid.parse(source);
      n += 1;
      const drawn = await mermaid.render("mycelium-diagram-" + n, source);
      host.postMessage({ type: "mycelium:rendered", id, svg: drawn.svg }, "*");
    } catch (err) {
      host.postMessage({ type: "mycelium:render-error", id }, "*");
    }
  });
});
host.postMessage({ type: "mycelium:renderer-ready" }, "*");
`;
  return `<!doctype html>
<html class="${theme.mode}" style="color-scheme: ${theme.mode}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${VIEW_CSP}">
<meta http-equiv="x-dns-prefetch-control" content="off">
<meta name="referrer" content="no-referrer">
<style>
:root { ${cssVars(theme)} }
html, body { margin: 0; background: transparent; color: var(--color-text); }
</style>
</head>
<body>
<script>${scriptText(mermaidSource)}</script>
<script>${scriptText(client)}</script>
</body>
</html>`;
}

/** What the renderer frame can tell the app, or `null` for anything else. */
export type RendererMessage =
  | { type: "mycelium:renderer-ready" }
  | { type: "mycelium:rendered"; id: string; svg: string }
  | { type: "mycelium:render-error"; id: string };

export function readRendererMessage(data: unknown): RendererMessage | null {
  if (!data || typeof data !== "object") return null;
  const d = data as Record<string, unknown>;
  if (d.type === "mycelium:renderer-ready") return { type: "mycelium:renderer-ready" };
  if (typeof d.id !== "string") return null;
  if (d.type === "mycelium:rendered" && typeof d.svg === "string") {
    return { type: "mycelium:rendered", id: d.id, svg: d.svg };
  }
  if (d.type === "mycelium:render-error") return { type: "mycelium:render-error", id: d.id };
  return null;
}

/**
 * One drawn diagram, in the same sandboxed document a memory page uses. It is
 * handed the SVG the renderer frame drew ({@link buildMermaidRendererDocument})
 * and carries no Mermaid: only the few lines that fit it to the column and let
 * it zoom and pan. The document fetches nothing.
 *
 * Fitted, the diagram is drawn top left at mermaid's own size, never larger.
 * A wider one shrinks to the column down to {@link DIAGRAM_MIN_SCALE}, and past
 * that its right side is cropped. One taller than `maxHeight` has its foot
 * cropped. The frame says the size it's shown at and what it cropped
 * (`mycelium:diagram-size`), or asks to be opened large. Opened large, the
 * wheel or a pinch zooms and a drag pans.
 */
export function buildMermaidDocument(
  svg: string,
  theme: ViewTheme,
  maxHeight: number = DIAGRAM_CAP.message,
): string {
  const client = `
${webrtcLockdown()}
const drawnSvg = ${JSON.stringify(svg)};
const MAX_H = ${Math.round(maxHeight)};
const MIN_SCALE = ${DIAGRAM_MIN_SCALE};
let lastFit = "";
const host = window.parent;
let mode = "fit";
let wantExplore = false;
let userMoved = false;
let scale = 1, tx = 0, ty = 0;
let laying = false;
const post = (msg) => host.postMessage(msg, "*");
const svgEl = () => document.querySelector("svg");
function claimTouch(on) {
  const value = on ? "none" : "";
  document.documentElement.style.touchAction = value;
  document.body.style.touchAction = value;
}
function layoutFit() {
  if (laying) return;
  laying = true;
  mode = "fit";
  const svg = svgEl();
  if (!svg) { laying = false; return; }
  claimTouch(false);
  document.documentElement.style.height = "";
  document.documentElement.style.overflow = "";
  document.body.style.height = "";
  document.body.style.overflow = "";
  svg.style.transform = "";
  // Its own size, never larger. Shrunk to the column only so far: past
  // MIN_SCALE the words get too small to read, so a wider diagram keeps that
  // scale and its right side is cropped. Taller than MAX_H, its foot is.
  const vb = svg.viewBox && svg.viewBox.baseVal;
  const box = svg.getBoundingClientRect();
  const nw = vb && vb.width > 0 ? vb.width : box.width;
  const nh = vb && vb.height > 0 ? vb.height : box.height;
  const W = document.documentElement.clientWidth || nw;
  const s = Math.max(MIN_SCALE, Math.min(1, W / nw));
  const w = Math.ceil(nw * s);
  const h = Math.ceil(nh * s);
  svg.style.maxWidth = "none";
  svg.style.width = w + "px";
  svg.style.height = h + "px";
  svg.style.display = "block";
  svg.style.cursor = "zoom-in";
  document.documentElement.style.overflow = "hidden";
  document.body.style.overflow = "hidden";
  laying = false;
  const fit = { type: "mycelium:diagram-size", width: Math.min(w, W), height: Math.min(h, MAX_H), cropX: w > W + 1, cropY: h > MAX_H + 1 };
  const key = JSON.stringify(fit);
  if (key !== lastFit) { lastFit = key; post(fit); }
}
function apply() {
  const svg = svgEl();
  if (!svg) return;
  svg.style.transformOrigin = "0 0";
  svg.style.transform = "translate(" + tx + "px," + ty + "px) scale(" + scale + ")";
}
function enterExplore() {
  mode = "explore";
  const svg = svgEl();
  if (!svg) return;
  claimTouch(true);
  document.documentElement.style.height = "100%";
  document.documentElement.style.overflow = "hidden";
  document.body.style.height = "100%";
  document.body.style.overflow = "hidden";
  document.body.style.cursor = "grab";
  userMoved = false;
  const vb = svg.viewBox && svg.viewBox.baseVal;
  const aspect = vb && vb.width ? vb.height / vb.width : 0.6;
  const vw = document.documentElement.clientWidth;
  const vh = document.documentElement.clientHeight;
  let baseW = vw;
  let baseH = baseW * aspect;
  if (baseH > vh && aspect) { baseH = vh; baseW = vh / aspect; }
  svg.style.maxWidth = "none";
  svg.style.width = baseW + "px";
  svg.style.height = baseH + "px";
  scale = 1;
  tx = (vw - baseW) / 2;
  ty = (vh - baseH) / 2;
  apply();
}
function zoomAt(next, cx, cy) {
  userMoved = true;
  next = Math.min(8, Math.max(0.4, next));
  const localX = (cx - tx) / scale;
  const localY = (cy - ty) / scale;
  scale = next;
  tx = cx - localX * scale;
  ty = cy - localY * scale;
  apply();
}
const pointers = new Map();
let drag = null;
let pinch = null;
let moved = false;
document.addEventListener("pointerdown", (e) => {
  pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  moved = false;
  if (mode !== "explore") return;
  if (pointers.size === 1) drag = { id: e.pointerId, x: e.clientX, y: e.clientY, tx, ty };
  if (pointers.size === 2) {
    drag = null;
    const pts = [...pointers.values()];
    pinch = { dist: Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1, scale, tx, ty,
      cx: (pts[0].x + pts[1].x) / 2, cy: (pts[0].y + pts[1].y) / 2 };
  }
});
document.addEventListener("pointermove", (e) => {
  if (!pointers.has(e.pointerId)) return;
  const prev = pointers.get(e.pointerId);
  pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
  if (Math.hypot(e.clientX - prev.x, e.clientY - prev.y) > 4) moved = true;
  if (mode !== "explore") return;
  if (pointers.size >= 2 && pinch) {
    const pts = [...pointers.values()];
    userMoved = true;
    const dist = Math.hypot(pts[0].x - pts[1].x, pts[0].y - pts[1].y) || 1;
    const cx = (pts[0].x + pts[1].x) / 2, cy = (pts[0].y + pts[1].y) / 2;
    const localX = (pinch.cx - pinch.tx) / pinch.scale;
    const localY = (pinch.cy - pinch.ty) / pinch.scale;
    scale = Math.min(8, Math.max(0.4, pinch.scale * (dist / pinch.dist)));
    tx = cx - localX * scale;
    ty = cy - localY * scale;
    apply();
  } else if (drag && drag.id === e.pointerId) {
    userMoved = true;
    tx = drag.tx + (e.clientX - drag.x);
    ty = drag.ty + (e.clientY - drag.y);
    apply();
  }
});
const endPointer = (e) => { pointers.delete(e.pointerId); if (pointers.size < 2) pinch = null; if (drag && drag.id === e.pointerId) drag = null; };
document.addEventListener("pointerup", endPointer);
document.addEventListener("pointercancel", endPointer);
// Fitted, the drawing opens large on a click; the empty column beside a small one doesn't.
document.addEventListener("click", (e) => { if (mode === "fit" && !moved && e.target.closest && e.target.closest("svg")) post({ type: "mycelium:expand" }); });
document.addEventListener("wheel", (e) => {
  if (mode !== "explore") return;
  e.preventDefault();
  zoomAt(scale * Math.exp(-e.deltaY * (e.ctrlKey ? 0.01 : 0.0015)), e.clientX, e.clientY);
}, { passive: false });
function onKey(e) {
  if (mode !== "explore") return;
  const key = e.key;
  if (key === "Escape") { e.preventDefault(); post({ type: "mycelium:close" }); return; }
  if (key === "+" || key === "=") { e.preventDefault(); zoomAt(scale * 1.2, innerWidth / 2, innerHeight / 2); return; }
  if (key === "-" || key === "_") { e.preventDefault(); zoomAt(scale / 1.2, innerWidth / 2, innerHeight / 2); return; }
  if (key === "0") { e.preventDefault(); enterExplore(); return; }
  const step = { ArrowLeft: [-48, 0], ArrowRight: [48, 0], ArrowUp: [0, -48], ArrowDown: [0, 48] }[key];
  if (!step) return;
  e.preventDefault();
  tx += step[0];
  ty += step[1];
  apply();
}
window.addEventListener("keydown", onKey);
window.addEventListener("message", (e) => {
  if (e.source !== host || !e.data) return;
  if (e.data.type === "mycelium:explore") { wantExplore = true; enterExplore(); }
  // Asked to fit, it says its size again even if unchanged: the host may have
  // missed the first, sent before it was listening.
  else if (e.data.type === "mycelium:fit") { wantExplore = false; lastFit = ""; layoutFit(); }
  else if (e.data.type === "mycelium:reset") { if (wantExplore || mode === "explore") enterExplore(); else layoutFit(); }
  else if (e.data.type === "mycelium:nudge") onKey({ key: e.data.key, preventDefault() {} });
});
new ResizeObserver(() => {
  if (mode === "fit") layoutFit();
  else if (!userMoved) enterExplore();
}).observe(document.documentElement);
try {
  const stage = document.createElement("div");
  stage.id = "stage";
  stage.innerHTML = drawnSvg;
  if (!stage.querySelector("svg")) throw new Error("no diagram");
  document.body.replaceChildren(stage);
  if (wantExplore) enterExplore();
  else layoutFit();
} catch (err) {
  post({ type: "mycelium:diagram-error" });
}
`;
  return `<!doctype html>
<html class="${theme.mode}" style="color-scheme: ${theme.mode}">
<head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="${VIEW_CSP}">
<meta http-equiv="x-dns-prefetch-control" content="off">
<meta name="referrer" content="no-referrer">
<style>
:root { ${cssVars(theme)} }
html, body { margin: 0; background: transparent; color: var(--color-text); }
body { overflow-x: auto; }
svg { display: block; }
#stage { line-height: 0; }
</style>
</head>
<body>
<script>${scriptText(client)}</script>
</body>
</html>`;
}

/** What a diagram frame can tell the app, or `null` for anything else. */
export type DiagramMessage =
  | DiagramFit
  | { type: "mycelium:diagram-error" }
  | { type: "mycelium:expand" }
  | { type: "mycelium:close" };

/** How a fitted diagram came out: the size it's shown at, and whether its
 *  right side or its foot is cropped. */
export interface DiagramFit {
  type: "mycelium:diagram-size";
  width: number;
  height: number;
  cropX: boolean;
  cropY: boolean;
}

export function readDiagramMessage(data: unknown): DiagramMessage | null {
  if (!data || typeof data !== "object") return null;
  const type = (data as { type?: unknown }).type;
  if (type === "mycelium:diagram-size") {
    const d = data as Record<string, unknown>;
    const n = (v: unknown) => (typeof v === "number" && Number.isFinite(v) && v >= 0 ? v : null);
    const width = n(d.width);
    const height = n(d.height);
    if (width === null || height === null) return null;
    return { type, width, height, cropX: d.cropX === true, cropY: d.cropY === true };
  }
  switch (type) {
    case "mycelium:diagram-error":
      return { type: "mycelium:diagram-error" };
    case "mycelium:expand":
      return { type: "mycelium:expand" };
    case "mycelium:close":
      return { type: "mycelium:close" };
    default:
      return null;
  }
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
.token.tag, .token.property, .token.selector { color: var(--color-accent); }
.mycelium-code { position: relative; }
.mycelium-code > pre[data-wrap], .mycelium-code > pre[data-wrap] code { white-space: pre-wrap; overflow-wrap: anywhere; }
.mycelium-wrap { position: absolute; top: 4px; right: 4px; display: inline-flex; align-items: center; justify-content: center; width: 22px; height: 22px; padding: 0; border: 1px solid var(--color-border); border-radius: 6px; background: var(--color-surface); color: var(--color-muted-foreground); cursor: pointer; opacity: 0; transition: opacity .12s ease; }
.mycelium-code:hover .mycelium-wrap, .mycelium-wrap:focus-visible { opacity: 1; }
.mycelium-wrap:hover, .mycelium-wrap[aria-pressed="true"] { color: var(--color-text); }`;

/**
 * A wrap button on each code block of a page that uses Prism, as every code
 * block in the app has. It starts from the reader's `code.wrap` and flips
 * that block alone. Each `<pre>` is put in a frame for the button to sit in,
 * including any the page adds later, so an agent's page gets it without
 * writing one.
 */
export function prismSetup(wrap: boolean): string {
  // Lucide's wrap-text, drawn the way the app's button draws it.
  const icon =
    '<svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="m16 16-2 2 2 2"/><path d="M3 12h15a3 3 0 1 1 0 6h-4"/><path d="M3 18h7"/><path d="M3 6h18"/></svg>';
  return `(() => {
  const WRAP = ${JSON.stringify(wrap)};
  const ICON = ${JSON.stringify(icon)};
  function decorate(pre) {
    if (!pre.parentNode || pre.closest(".mycelium-code")) return;
    const box = document.createElement("div");
    box.className = "mycelium-code";
    pre.parentNode.insertBefore(box, pre);
    box.appendChild(pre);
    const button = document.createElement("button");
    button.type = "button";
    button.className = "mycelium-wrap";
    button.title = "Wrap long lines";
    button.setAttribute("aria-label", "Wrap long lines");
    button.innerHTML = ICON;
    const set = (on) => { pre.toggleAttribute("data-wrap", on); button.setAttribute("aria-pressed", String(on)); };
    set(WRAP);
    button.addEventListener("click", () => set(!pre.hasAttribute("data-wrap")));
    box.appendChild(button);
  }
  const scan = (root) => { if (root.nodeName === "PRE") decorate(root); else if (root.querySelectorAll) root.querySelectorAll("pre").forEach(decorate); };
  const start = () => {
    scan(document.body);
    // One watcher a document, should this ever run twice.
    window.__myceliumCode?.disconnect();
    window.__myceliumCode = new MutationObserver((changes) => changes.forEach((c) => c.addedNodes.forEach(scan)));
    window.__myceliumCode.observe(document.body, { childList: true, subtree: true });
  };
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start); else start();
})();`;
}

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
  /** `codeWrap` is the reader's `code.wrap`, for a page's code blocks.
   *  `inMessage` holds the page to the chat's look (`IN_MESSAGE_STYLE`). */
  { codeWrap = true, inMessage = false }: { codeWrap?: boolean; inMessage?: boolean } = {},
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
  if (spec.uses.includes("prism")) setup.push(prismSetup(codeWrap));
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
${ELEMENT_STYLE}
${LAYOUT_STYLE}
</style>
${spec.uses.includes("tailwind") ? `<style type="text/tailwindcss">${tailwindTheme(theme)}</style>` : ""}
${spec.uses.includes("prism") ? `<style>${PRISM_STYLE}</style>` : ""}
${inMessage ? `<style>${IN_MESSAGE_STYLE}</style>` : ""}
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
  return Math.min(Math.max(Math.round(asked), 48), FRAME_MAX);
}
