// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The languages a code block can be highlighted as, the names a fence or a
// file gives them, and a guess for a block that names none. The guess reads a
// few strong signals per language and answers only when one language leads
// clearly; otherwise the block stays plain text. The highlighting itself is
// `lib/code-highlight.ts`.

export interface CodeLanguage {
  /** Prism's name for the grammar. */
  id: string;
  /** What the selector shows. */
  label: string;
}

export const LANGUAGES: readonly CodeLanguage[] = [
  { id: "bash", label: "Bash" },
  { id: "css", label: "CSS" },
  { id: "diff", label: "Diff" },
  { id: "go", label: "Go" },
  { id: "markup", label: "HTML" },
  { id: "javascript", label: "JavaScript" },
  { id: "json", label: "JSON" },
  { id: "markdown", label: "Markdown" },
  { id: "python", label: "Python" },
  { id: "rust", label: "Rust" },
  { id: "sql", label: "SQL" },
  { id: "toml", label: "TOML" },
  { id: "typescript", label: "TypeScript" },
  { id: "yaml", label: "YAML" },
];

const BY_ID = new Map(LANGUAGES.map((l) => [l.id, l]));

/** Other names a fence uses for a language. */
const ALIASES: Record<string, string> = {
  sh: "bash", shell: "bash", zsh: "bash", console: "bash", shellsession: "bash",
  html: "markup", xml: "markup", svg: "markup",
  js: "javascript", jsx: "javascript", mjs: "javascript", cjs: "javascript", node: "javascript",
  ts: "typescript", tsx: "typescript",
  py: "python", python3: "python",
  rs: "rust", golang: "go",
  yml: "yaml", md: "markdown", patch: "diff", postgres: "sql", postgresql: "sql", sqlite: "sql",
};

/** A file's extension to its language, for a block that shows a file. */
const EXTENSIONS: Record<string, string> = {
  sh: "bash", bash: "bash", zsh: "bash",
  css: "css", diff: "diff", patch: "diff", go: "go",
  html: "markup", htm: "markup", xml: "markup", svg: "markup",
  js: "javascript", jsx: "javascript", mjs: "javascript", cjs: "javascript",
  json: "json", md: "markdown", py: "python", rs: "rust", sql: "sql", toml: "toml",
  ts: "typescript", tsx: "typescript", yml: "yaml", yaml: "yaml",
};

export function languageById(id: string | null | undefined): CodeLanguage | null {
  return (id && BY_ID.get(id)) || null;
}

/** The language a fence names: its id, or null for a name we don't highlight. */
export function fenceLanguage(name: string | null | undefined): string | null {
  const key = (name ?? "").trim().toLowerCase();
  if (!key) return null;
  if (BY_ID.has(key)) return key;
  return ALIASES[key] ?? null;
}

/** The language of a file, from its name. */
export function fileLanguage(path: string): string | null {
  const ext = /\.([A-Za-z0-9]+)$/.exec(path)?.[1]?.toLowerCase();
  return (ext && EXTENSIONS[ext]) || null;
}

// ── A block's language ─────────────────────────────────────────────────────

/** What a block is drawn as, and where that came from. */
export interface BlockLanguage {
  /** The grammar to draw with; null draws plain text. */
  id: string | null;
  /** What the selector shows: a language, a fence's name we don't highlight, or "Plain text". */
  label: string;
  /** A guess, which the selector says is one. */
  guessed: boolean;
}

export const PLAIN = "Plain text";

/** Past these, a block stays plain: Prism on a long pasted log takes over a
 *  hundred milliseconds before a span is drawn, and stalls the chat. */
export const COLOR_MAX_CHARS = 50_000;
export const COLOR_MAX_LINES = 2_000;

/** Whether a block is too long to color. */
export function tooLongToColor(text: string): boolean {
  if (text.length > COLOR_MAX_CHARS) return true;
  let lines = 1;
  for (let i = text.indexOf("\n"); i !== -1; i = text.indexOf("\n", i + 1)) if (++lines > COLOR_MAX_LINES) return true;
  return false;
}

/**
 * A block's language. The reader's own pick wins, then the fence's name, then
 * the file it shows, then the guess. A fence naming a language we don't
 * highlight is drawn plain, under its own name, and never guessed over.
 */
export function blockLanguage({
  text,
  fence,
  file,
  picked,
}: {
  text: string;
  fence?: string | null;
  file?: string | null;
  /** The reader's pick: a language's id, or "" for plain text. */
  picked?: string | null;
}): BlockLanguage {
  const named = (id: string | null, guessed = false): BlockLanguage => ({
    id,
    label: languageById(id)?.label ?? PLAIN,
    guessed,
  });
  if (picked !== null && picked !== undefined) return named(languageById(picked) ? picked : null);
  if (fence?.trim()) {
    const id = fenceLanguage(fence);
    return id ? named(id) : { id: null, label: fence.trim(), guessed: false };
  }
  const fromFile = file ? fileLanguage(file) : null;
  if (fromFile) return named(fromFile);
  const guess = inferLanguage(text);
  return guess ? named(guess, true) : named(null);
}

/** A short, stable name for a block's text: where its pick is remembered. */
export function blockKey(text: string): string {
  // FNV-1a over the text: the same block, anywhere it's shown, finds its pick.
  let h = 0x811c9dc5;
  for (let i = 0; i < text.length; i++) {
    h ^= text.charCodeAt(i);
    h = Math.imul(h, 0x01000193);
  }
  return `code.lang.${(h >>> 0).toString(36)}.${text.length}`;
}

// ── The guess ──────────────────────────────────────────────────────────────

/** How many lines the guess reads: enough for a block's shape, never a whole log. */
const LINES_READ = 60;
/** A guess needs at least this score, and to lead the next language by this much. */
const MIN_SCORE = 3;
const MIN_LEAD = 2;

type Scorer = (text: string, lines: string[]) => number;

const count = (lines: string[], re: RegExp) => lines.filter((l) => re.test(l)).length;
const has = (text: string, re: RegExp) => (re.test(text) ? 1 : 0);

function parsesAsJson(text: string): boolean {
  const t = text.trim();
  if (!/^[[{]/.test(t)) return false;
  try {
    JSON.parse(t);
    return true;
  } catch {
    return false;
  }
}

const SCORERS: Record<string, Scorer> = {
  json: (text) => (parsesAsJson(text) ? 10 : 0),
  bash: (text, lines) =>
    4 * has(text, /^#!.*\b(?:ba|z)?sh\b/) +
    3 * Math.min(count(lines, /^\s*\$ \S/), 2) +
    Math.min(count(lines, /^\s*(?:cd|ls|echo|export|sudo|git|npm|pnpm|uv|pip|curl|brew|docker|mkdir|rm|cat)\s/), 3) +
    2 * has(text, /\|\s*(?:grep|sed|awk|xargs|head|tail)\b|&&\s*\w|\$\{?\w+\}?/),
  python: (text, lines) =>
    4 * has(text, /^#!.*python/) +
    3 * Math.min(count(lines, /^\s*(?:async\s+)?def \w+\(.*\)\s*(?:->.*)?:\s*$/), 2) +
    2 * Math.min(count(lines, /^\s*(?:from [\w.]+ import |import [\w.]+(?:\s+as\s+\w+)?\s*$)/), 2) +
    2 * has(text, /^\s*class \w+(?:\(.*\))?:\s*$/m) +
    has(text, /\bself\.|\bNone\b|\belif\b|print\(/),
  javascript: (text, lines) =>
    2 * Math.min(count(lines, /^\s*(?:const|let|var) \w+\s*=/), 2) +
    2 * has(text, /=>\s*[{(\w]|\bfunction\s*\w*\(/) +
    2 * has(text, /\b(?:require\(|module\.exports|console\.log\(|document\.|window\.)/) +
    has(text, /^\s*(?:import .* from ['"]|export (?:default |const |function ))/m),
  typescript: (text, lines) =>
    3 * Math.min(count(lines, /^\s*(?:export\s+)?(?:interface|type) \w+(?:<.*>)?\s*[={]/), 2) +
    2 * has(text, /\w\??:\s*(?:string|number|boolean|unknown|void|Record<|Promise<)\b/) +
    has(text, /^\s*(?:import .* from ['"]|export (?:default |const |function ))/m) +
    has(text, /=>\s*[{(\w]|\bconst \w+\s*=/),
  rust: (text, lines) =>
    3 * Math.min(count(lines, /^\s*(?:pub\s+)?fn \w+(?:<.*>)?\(/), 2) +
    2 * has(text, /\blet mut\b|::new\(|println!\(|&mut\b|\bimpl\b.*\{/) +
    2 * has(text, /^\s*use \w+(?:::\w+)+;/m),
  go: (text, lines) =>
    4 * has(text, /^\s*package \w+\s*$/m) +
    3 * Math.min(count(lines, /^\s*func (?:\(.*\) )?\w+\(/), 2) +
    2 * has(text, /:=|fmt\.\w+\(|\berr != nil\b/),
  sql: (text) =>
    4 * has(text, /\bSELECT\b[\s\S]+\bFROM\b/i) +
    3 * has(text, /\b(?:INSERT INTO|UPDATE \w+ SET|DELETE FROM|CREATE TABLE|ALTER TABLE)\b/i) +
    has(text, /\b(?:WHERE|JOIN|GROUP BY|ORDER BY)\b/i),
  diff: (text, lines) =>
    5 * has(text, /^@@ -\d+(?:,\d+)? \+\d+(?:,\d+)? @@/m) +
    3 * has(text, /^(?:---|\+\+\+) [ab]\//m) +
    3 * has(text, /^diff --git /m) +
    (count(lines, /^[+-](?![+-])/) >= Math.max(2, lines.length / 2) ? 3 : 0),
  yaml: (text, lines) =>
    2 * has(text, /^---\s*$/m) +
    // Two `word: text` lines are as likely prose as YAML; three make a shape.
    (count(lines, /^\s*[\w.-]+:(?:\s|$)/) >= Math.max(3, lines.length * 0.6) ? 4 : 0) +
    2 * Math.min(count(lines, /^\s*- [\w"']/), 1) -
    3 * has(text, /[;{}]\s*$/m),
  toml: (text, lines) =>
    4 * Math.min(count(lines, /^\s*\[\[?[\w.-]+\]\]?\s*$/), 1) +
    (count(lines, /^\s*[\w.-]+\s*=\s*\S/) >= Math.max(2, lines.length * 0.5) ? 3 : 0),
  markup: (text, lines) =>
    4 * has(text, /^\s*<!doctype html|<html[\s>]/i) +
    (count(lines, /^\s*<\/?[a-z][\w-]*(?:\s[^>]*)?>/i) >= Math.max(2, lines.length * 0.4) ? 4 : 0),
  css: (text, lines) =>
    (count(lines, /^\s*[\w.#:[\]\s>,*-]+\{\s*$/) >= 1 ? 2 : 0) +
    (count(lines, /^\s*[a-z-]+:\s*[^;]+;\s*$/) >= Math.max(2, lines.length * 0.4) ? 4 : 0) +
    has(text, /@media|@import|:root\s*\{/) -
    // A typed field (`id: string;`) reads like a declaration; code words say it isn't one.
    4 * has(text, /\b(?:interface|function|const|let|return|class|type)\b|=>/),
  markdown: (text, lines) =>
    2 * Math.min(count(lines, /^#{1,6} \S/), 2) +
    Math.min(count(lines, /^\s*[-*] \S/), 2) +
    2 * has(text, /\[[^\]]+\]\([^)]+\)|^```/m),
};

/** A guess at a block's language, or null when nothing leads clearly. */
export function inferLanguage(text: string): string | null {
  const trimmed = text.trim();
  if (trimmed.length < 4) return null;
  const lines = trimmed.split("\n").slice(0, LINES_READ).filter((l) => l.trim());
  const head = lines.join("\n");
  const scores = Object.entries(SCORERS)
    .map(([id, score]) => [id, score(head, lines)] as const)
    .sort((a, b) => b[1] - a[1]);
  const [first, second] = scores;
  // TypeScript reads as JavaScript plus types: a TypeScript block scores on
  // both, so it leads only by what its types add, which is enough.
  const rival = first[0] === "typescript" && second[0] === "javascript" ? scores[2] : second;
  if (first[1] < MIN_SCORE || first[1] - rival[1] < MIN_LEAD) return null;
  return first[0];
}
