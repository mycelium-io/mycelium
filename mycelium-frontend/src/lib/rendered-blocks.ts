// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Frozen `mycelium-render` blocks: what a command printed when an agent saved
 * a memory, kept beside the memory so every reader sees the same thing. The
 * CLI runs each block once on `memory set`, on the agent's own checkout, and
 * writes the result into the memory's frontmatter under `mycelium-render`,
 * in the shape `contracts/render-blocks.json` freezes.
 * The app only draws what was frozen. Nothing here runs anything.
 *
 * A fence finds its frozen entry by its body, exactly as written, so moving
 * blocks around a page keeps each one's output with it.
 */

/** The frontmatter key the CLI freezes blocks under (`contracts/render-blocks.json`). */
export const RENDER_KEY = "mycelium-render";

/** The fence language a block is written in. */
export const RENDER_LANG = "mycelium-render";

/** What was true where the command ran, when it ran. */
export interface RenderFacts {
  /** The full SHA. */
  head?: string;
  branch?: string;
  /** Uncommitted changes in the checkout; null outside one. */
  dirty?: boolean | null;
  /** Null for a git-tree. */
  exit_code?: number | null;
  at?: string;
  handle?: string;
  /** The checkout's GitHub repository as `owner/name`; null or absent when
   *  there's none, and then nothing on the block links to GitHub. */
  repo?: string | null;
}

// ── GitHub links ────────────────────────────────────────────────────────────

/** A path or branch encoded one segment at a time, keeping each `/`: every
 *  byte outside `A-Z a-z 0-9 -._~` is encoded, `!'()*` included, as the
 *  contract's `links` says, so the app and the TUI build the same URL. */
export function encodeSegments(value: string): string {
  return value
    .split("/")
    .map((s) => encodeURIComponent(s).replace(/[!'()*]/g, (c) => `%${c.charCodeAt(0).toString(16).toUpperCase()}`))
    .join("/");
}

/** `owner/name` as the CLI records one (`render/facts.py`, `github_repo`): a
 *  name of only dots is a path step, not a repository. */
const REPO = /^[A-Za-z0-9][A-Za-z0-9-]*\/(?!\.+$)[A-Za-z0-9._-]+$/;
/** A commit id: hex, short or whole, SHA-1 or SHA-256. */
const SHA = /^[0-9a-f]{4,64}$/i;

/** The GitHub links a block can give, from `contracts/render-blocks.json`'s
 *  `links`. Each is null when the block has no repository to link into. Any
 *  member can edit a block's facts by hand, so a repository or a commit id
 *  that isn't shaped like one links nothing: a link always goes where its
 *  label says. */
export function githubLinks(facts: RenderFacts) {
  const repo = typeof facts.repo === "string" && REPO.test(facts.repo) ? facts.repo : null;
  const base = repo ? `https://github.com/${repo}` : null;
  const head = typeof facts.head === "string" && SHA.test(facts.head) ? facts.head : null;
  return {
    commit: (sha: string) => (base && SHA.test(sha) ? `${base}/commit/${sha}` : null),
    file: (path: string, line?: number | null) =>
      base && head ? `${base}/blob/${head}/${encodeSegments(path)}${line ? `#L${line}` : ""}` : null,
    /** A range `a..b` or `a...b`: GitHub's compare view. */
    range: (range: string) => {
      const m = /^(.+?)\.{2,3}(.+)$/.exec(range.trim());
      return base && m ? `${base}/compare/${encodeSegments(m[1])}...${encodeSegments(m[2])}` : null;
    },
    /** A detached HEAD's branch reads `HEAD`, which has no page. */
    branch: () =>
      base && facts.branch && facts.branch !== "HEAD" ? `${base}/tree/${encodeSegments(facts.branch)}` : null,
  };
}

const STATUSES = ["added", "modified", "deleted", "renamed", "copied"] as const;
export type FileStatus = (typeof STATUSES)[number];

export interface GitTreeFile {
  path: string;
  status: FileStatus;
  /** Null for a binary file. */
  added: number | null;
  deleted: number | null;
  /** The source file this one tests, drawn under it. */
  test_of?: string | null;
  /** Where a renamed file was. */
  from?: string | null;
}

/** Files folded onto one line: lockfiles, generated files. */
export interface GitTreeFold {
  label: string;
  files: string[];
  added?: number | null;
  deleted?: number | null;
}

export interface GitTreeData {
  files: GitTreeFile[];
  folded?: GitTreeFold[];
  /** The whole change, folded files included. */
  totals?: { files: number; added: number; deleted: number } | null;
}

export interface TestRunData {
  summary: string;
  /** The last lines of the output. */
  tail?: string[];
}

export interface FrozenBlock {
  source: string;
  type: string;
  command: string;
  facts: RenderFacts;
  /** The plain-text form, for the TUI and the agent's digest. */
  text?: string;
  data: unknown;
}

const isRecord = (v: unknown): v is Record<string, unknown> => !!v && typeof v === "object" && !Array.isArray(v);
const num = (v: unknown): number => (typeof v === "number" && Number.isFinite(v) ? v : 0);
const numOrNull = (v: unknown): number | null => (typeof v === "number" && Number.isFinite(v) ? v : null);

/** The frozen blocks in a memory's frontmatter. An entry without its source,
 *  type or command is left out, and its fence reads as not rendered yet. */
export function frozenBlocksOf(meta: Record<string, unknown> | null | undefined): FrozenBlock[] {
  const raw = meta?.[RENDER_KEY];
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((e): FrozenBlock[] => {
    if (!isRecord(e) || typeof e.source !== "string" || typeof e.type !== "string" || typeof e.command !== "string") {
      return [];
    }
    return [
      {
        source: e.source,
        type: e.type,
        command: e.command,
        facts: isRecord(e.facts) ? (e.facts as RenderFacts) : {},
        text: typeof e.text === "string" ? e.text : undefined,
        data: e.data,
      },
    ];
  });
}

const sameSource = (a: string, b: string) => a.replace(/\s+$/, "") === b.replace(/\s+$/, "");

/** The frozen entry for a fence with this body, if the CLI froze one. */
export function findFrozen(blocks: readonly FrozenBlock[], source: string): FrozenBlock | undefined {
  return blocks.find((b) => sameSource(b.source, source));
}

/** A `git-tree` block's data, when it has the shape the app draws. */
export function gitTreeData(data: unknown): GitTreeData | null {
  if (!isRecord(data) || !Array.isArray(data.files)) return null;
  const files = data.files.flatMap((f): GitTreeFile[] =>
    isRecord(f) && typeof f.path === "string"
      ? [
          {
            path: f.path,
            status: STATUSES.find((s) => s === f.status) ?? "modified",
            added: numOrNull(f.added),
            deleted: numOrNull(f.deleted),
            test_of: typeof f.test_of === "string" ? f.test_of : null,
            from: typeof f.from === "string" ? f.from : null,
          },
        ]
      : [],
  );
  const folded = Array.isArray(data.folded)
    ? data.folded.flatMap((g): GitTreeFold[] =>
        isRecord(g) && typeof g.label === "string"
          ? [
              {
                label: g.label,
                files: Array.isArray(g.files) ? g.files.filter((p): p is string => typeof p === "string") : [],
                added: numOrNull(g.added),
                deleted: numOrNull(g.deleted),
              },
            ]
          : [],
      )
    : [];
  const t = data.totals;
  const totals = isRecord(t) ? { files: num(t.files), added: num(t.added), deleted: num(t.deleted) } : null;
  return { files, folded, totals };
}

/** A `test-run` block's data, when it has the shape the app draws. */
export function testRunData(data: unknown): TestRunData | null {
  if (!isRecord(data) || typeof data.summary !== "string") return null;
  return { summary: data.summary, tail: Array.isArray(data.tail) ? data.tail.filter((l): l is string => typeof l === "string") : [] };
}

export type TreeRow =
  | { kind: "dir"; path: string; depth: 0 }
  | { kind: "file"; file: GitTreeFile; name: string; depth: 1 | 2; test: boolean };

const dirOf = (path: string) => (path.includes("/") ? path.slice(0, path.lastIndexOf("/") + 1) : "");
const nameOf = (path: string) => path.slice(path.lastIndexOf("/") + 1);

/**
 * The tree's rows: each folder once, in the order its first file comes, its
 * files under it, and each test under the file it tests. A test whose source
 * isn't in the change sits in its own folder like any other file.
 */
export function treeRows(files: readonly GitTreeFile[]): TreeRow[] {
  const paths = new Set(files.map((f) => f.path));
  const testsOf = new Map<string, GitTreeFile[]>();
  for (const f of files) {
    if (f.test_of && paths.has(f.test_of)) testsOf.set(f.test_of, [...(testsOf.get(f.test_of) ?? []), f]);
  }
  const placedAsTest = (f: GitTreeFile) => !!f.test_of && paths.has(f.test_of);
  const dirs = new Map<string, GitTreeFile[]>();
  for (const f of files) {
    if (placedAsTest(f)) continue;
    const d = dirOf(f.path);
    dirs.set(d, [...(dirs.get(d) ?? []), f]);
  }
  const rows: TreeRow[] = [];
  for (const [dir, inDir] of dirs) {
    if (dir) rows.push({ kind: "dir", path: dir, depth: 0 });
    for (const f of inDir) {
      rows.push({ kind: "file", file: f, name: dir ? nameOf(f.path) : f.path, depth: 1, test: false });
      for (const t of testsOf.get(f.path) ?? []) {
        rows.push({ kind: "file", file: t, name: dirOf(t.path) === dir ? nameOf(t.path) : t.path, depth: 2, test: true });
      }
    }
  }
  return rows;
}

/** What a file's row says it is. */
export function statusWord(status: FileStatus): string {
  return { added: "new", modified: "changed", deleted: "deleted", renamed: "renamed", copied: "copied" }[status];
}

/** A file's line counts: a new file's length, or what changed in it. A binary
 *  file has none to count. */
export function countOf(f: GitTreeFile): string {
  if (f.added === null || f.deleted === null) return "binary";
  if (f.status === "added") return String(f.added);
  if (f.status === "deleted") return `−${f.deleted}`;
  return `+${f.added} −${f.deleted}`;
}

/** How much of the change a file is, for its size bar. */
export function weightOf(f: GitTreeFile): number {
  return (f.added ?? 0) + (f.deleted ?? 0);
}

const lines = (added?: number | null, deleted?: number | null) =>
  [added ? `+${added}` : "", deleted ? `−${deleted}` : ""].filter(Boolean).join(" ");

const fileCount = (n: number) => `${n} ${n === 1 ? "file" : "files"}`;

/** A folded line, as the tree's foot says it: "lockfiles 1 file +1902 −47". */
export function foldWord(g: GitTreeFold): string {
  return [g.label, g.files.length ? fileCount(g.files.length) : "", lines(g.added, g.deleted)].filter(Boolean).join(" ");
}

/** The whole change, as the tree's foot ends: "5 files changed +2395 −52". */
export function totalsWord(t: NonNullable<GitTreeData["totals"]>): string {
  return [`${fileCount(t.files)} changed`, lines(t.added, t.deleted)].filter(Boolean).join(" ");
}

/** The command as a block's details list it: what ran, without the output
 *  format the CLI asked git for, which tells a reader nothing. `git log
 *  --format=%H%x09%s 3f9a2c1..8be41d0` reads `git log 3f9a2c1..8be41d0`, as
 *  the TUI shows it. */
export function captionOf(block: FrozenBlock): string {
  return block.command
    .split(/\s+/)
    .filter((part) => !/^--(format|pretty)(=|$)/.test(part))
    .join(" ");
}

/** One `key: value` line of a fence's source, such as a log's `range:`. */
export function argumentOf(source: string, key: string): string | null {
  for (const line of source.split("\n")) {
    const at = line.indexOf(":");
    if (at > 0 && line.slice(0, at).trim() === key) return line.slice(at + 1).trim() || null;
  }
  return null;
}

/** A run's exit code when it failed, the one fact drawn on the block. */
export function failedExit(block: FrozenBlock): number | null {
  const code = block.facts.exit_code;
  return typeof code === "number" && code !== 0 ? code : null;
}

/**
 * Everything about a block's run that isn't drawn on it, for its details:
 * the command, its type, and where, when and by whom it ran. Only what was
 * recorded is listed. A `git-show` also lists the commit the file was shown
 * at and which lines.
 */
export function detailsOf(block: FrozenBlock, when: (iso: string) => string): [label: string, value: string][] {
  const f = block.facts;
  const rows: [string, string][] = [
    ["Command", captionOf(block)],
    ["Type", block.type],
  ];
  if (f.head) rows.push(["Commit", f.head.slice(0, 7)]);
  if (f.branch) rows.push(["Branch", f.branch]);
  if (typeof f.dirty === "boolean") rows.push(["Checkout", f.dirty ? "Uncommitted changes" : "Clean"]);
  if (f.handle) rows.push(["By", `@${f.handle}`]);
  if (f.at) rows.push(["Ran", when(f.at)]);
  if (typeof f.exit_code === "number") rows.push(["Exit code", String(f.exit_code)]);
  const show = block.type === "git-show" ? gitShowData(block.data) : null;
  if (show) {
    rows.push(["Shown at", show.at.slice(0, 7)]);
    if (show.lines.length > 0) {
      const first = show.lines[0].n, last = show.lines[show.lines.length - 1].n;
      rows.push(["Lines", `${first}–${last}${show.file_lines ? ` of ${show.file_lines}` : ""}`]);
    }
  }
  return rows;
}

// ── git-diff, git-show, git-log ─────────────────────────────────────────────

export interface DiffLine {
  kind: "add" | "del" | "ctx";
  old: number | null;
  new: number | null;
  text: string;
}

export interface DiffHunk {
  header: string;
  lines: DiffLine[];
}

export interface DiffFile extends GitTreeFile {
  hunks: DiffHunk[];
}

export interface GitDiffData {
  files: DiffFile[];
  totals?: GitTreeData["totals"];
}

export interface GitShowData {
  path: string;
  at: string;
  lines: { n: number; text: string }[];
  /** How many lines the whole file has, when known. */
  file_lines?: number | null;
}

export interface GitLogCommit {
  sha: string;
  subject: string;
  author: string;
  /** From the commit's `Mycelium-Handle` trailer, when it has one. */
  handle: string | null;
  at?: string;
}

export interface GitLogData {
  commits: GitLogCommit[];
  /** How many commits the range has; more than `commits` when it was cut. */
  total?: number | null;
}

const str = (v: unknown): string => (typeof v === "string" ? v : "");

/** A `git-diff` block's data, when it has the shape the app draws. */
export function gitDiffData(data: unknown): GitDiffData | null {
  const tree = gitTreeData(data);
  if (!tree || !isRecord(data) || !Array.isArray(data.files)) return null;
  // The same files `gitTreeData` kept, in the same order.
  const raw = (data.files as unknown[]).filter((x): x is Record<string, unknown> => isRecord(x) && typeof x.path === "string");
  const files = tree.files.map((f, i): DiffFile => {
    const r = raw[i];
    const hunks = Array.isArray(r?.hunks)
      ? r.hunks.flatMap((h): DiffHunk[] =>
          isRecord(h) && Array.isArray(h.lines)
            ? [
                {
                  header: str(h.header),
                  lines: h.lines.flatMap((l): DiffLine[] =>
                    isRecord(l)
                      ? [
                          {
                            kind: l.kind === "add" || l.kind === "del" ? l.kind : "ctx",
                            old: numOrNull(l.old),
                            new: numOrNull(l.new),
                            text: str(l.text),
                          },
                        ]
                      : [],
                  ),
                },
              ]
            : [],
        )
      : [];
    return { ...f, hunks };
  });
  return { files, totals: tree.totals };
}

/** A `git-show` block's data, when it has the shape the app draws. */
export function gitShowData(data: unknown): GitShowData | null {
  if (!isRecord(data) || typeof data.path !== "string" || !Array.isArray(data.lines)) return null;
  return {
    path: data.path,
    at: str(data.at),
    lines: data.lines.flatMap((l) => (isRecord(l) && typeof l.n === "number" ? [{ n: l.n, text: str(l.text) }] : [])),
    file_lines: numOrNull(data.file_lines),
  };
}

/** A `git-log` block's data, when it has the shape the app draws. */
export function gitLogData(data: unknown): GitLogData | null {
  if (!isRecord(data) || !Array.isArray(data.commits)) return null;
  return {
    commits: data.commits.flatMap((c): GitLogCommit[] =>
      isRecord(c) && typeof c.sha === "string"
        ? [
            {
              sha: c.sha,
              subject: str(c.subject),
              author: str(c.author),
              handle: typeof c.handle === "string" && c.handle ? c.handle : null,
              at: typeof c.at === "string" ? c.at : undefined,
            },
          ]
        : [],
    ),
    total: numOrNull(data.total),
  };
}

// ── check and follow-up: written by the agent, acted on by a reader ─────────

/** The frontmatter key readers' ticks and filed tasks are recorded under. */
export const STATE_KEY = "mycelium-blocks";

/** The block types a reader acts on, in the same fence: nothing runs for
 *  them, and they never get a frozen entry. */
export const INTERACTIVE_TYPES = ["check", "follow-up"] as const;
export type InteractiveType = (typeof INTERACTIVE_TYPES)[number];

/** A `check` or `follow-up`, read from its fence. */
export interface InteractiveBlock {
  type: InteractiveType;
  /** Who it's for: the reader who ticks it, or who the task goes to. */
  for: string;
  /** A check's text, or a follow-up's title. */
  text: string;
  /** A follow-up's description. */
  detail: string;
}

const FIELD_KEYS = ["type", "for", "text", "title"];

/** The interactive block a fence holds, if it holds one: its leading
 *  `key: value` fields, then any lines after them, which stand in for `text:`. */
export function interactiveOf(source: string): InteractiveBlock | null {
  const fields: Record<string, string> = {};
  const lines = source.split("\n");
  let i = 0;
  for (; i < lines.length; i++) {
    const m = /^\s*([\w-]+)\s*:\s*(.*)$/.exec(lines[i]);
    if (!m || !FIELD_KEYS.includes(m[1].toLowerCase())) break;
    fields[m[1].toLowerCase()] = m[2].trim();
  }
  const type = INTERACTIVE_TYPES.find((t) => t === fields.type);
  if (!type) return null;
  const text = fields.text || lines.slice(i).join("\n").trim();
  const who = (fields.for ?? "").replace(/^@/, "");
  if (type === "check") return text ? { type, for: who, text, detail: "" } : null;
  return fields.title ? { type, for: who, text: fields.title, detail: text } : null;
}

/** What readers have done to one block. */
export interface BlockState {
  source: string;
  /** A tick, at the version the reader saw. */
  checked?: { by: string; at: string; version: number } | null;
  /** The task a follow-up was filed as. */
  filed?: { key: string; by: string; at: string } | null;
}

/** What readers have done to a memory's checks and follow-ups. */
export function blockStatesOf(meta: Record<string, unknown> | null | undefined): BlockState[] {
  const raw = meta?.[STATE_KEY];
  if (!Array.isArray(raw)) return [];
  return raw.flatMap((s): BlockState[] => {
    if (!isRecord(s) || typeof s.source !== "string") return [];
    const c = s.checked;
    const f = s.filed;
    return [
      {
        source: s.source,
        ...(isRecord(c) && typeof c.by === "string" ? { checked: { by: c.by, at: str(c.at), version: num(c.version) } } : {}),
        ...(isRecord(f) && typeof f.key === "string" ? { filed: { key: f.key, by: str(f.by), at: str(f.at) } } : {}),
      },
    ];
  });
}

/** The state recorded for a fence with this body. */
export function stateFor(states: readonly BlockState[], source: string): BlockState | undefined {
  return states.find((s) => sameSource(s.source, source));
}

/**
 * The whole list with one block's state changed: `checked` or `filed` set,
 * or taken away when null (an untick). A block left with nothing recorded
 * drops out of the list.
 */
export function withState(
  states: readonly BlockState[],
  source: string,
  change: Partial<Omit<BlockState, "source">>,
): BlockState[] {
  const found = stateFor(states, source);
  const merged: BlockState = { ...(found ?? { source }), ...change };
  for (const k of ["checked", "filed"] as const) if (merged[k] == null) delete merged[k];
  const rest = states.filter((s) => s !== found);
  return merged.checked || merged.filed ? [...rest, merged] : rest;
}
