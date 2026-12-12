// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Frozen `mycelium-render` blocks: what a command printed when an agent saved
 * a memory, kept beside the memory so every reader sees the same thing. The
 * CLI runs each block once on `memory set`, on the agent's own checkout, and
 * writes the result into the memory's frontmatter under `rendered`.
 * The app only draws what was frozen. Nothing here runs anything.
 *
 * A fence finds its frozen entry by its body, exactly as written, so moving
 * blocks around a page keeps each one's output with it.
 */

/** The frontmatter key the CLI freezes blocks under. */
export const RENDER_KEY = "rendered";

/** The fence language a block is written in. */
export const RENDER_LANG = "mycelium-render";

/** What was true where the command ran, when it ran. */
export interface RenderFacts {
  head?: string;
  branch?: string;
  /** Uncommitted changes in the checkout. */
  dirty?: boolean;
  exit_code?: number;
  at?: string;
  handle?: string;
}

export type FileStatus = "added" | "modified" | "deleted" | "renamed";

export interface GitTreeFile {
  path: string;
  status: FileStatus;
  added: number;
  deleted: number;
  /** The source file this one tests, drawn under it. */
  test_of?: string | null;
}

/** Changes folded onto one line: lockfiles, generated files, the small rest. */
export interface GitTreeFold {
  label: string;
  files?: number;
  added?: number;
  deleted?: number;
}

export interface GitTreeData {
  files: GitTreeFile[];
  folded?: GitTreeFold[];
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
            status: (["added", "modified", "deleted", "renamed"] as const).find((s) => s === f.status) ?? "modified",
            added: num(f.added),
            deleted: num(f.deleted),
            test_of: typeof f.test_of === "string" ? f.test_of : null,
          },
        ]
      : [],
  );
  const folded = Array.isArray(data.folded)
    ? data.folded.flatMap((g): GitTreeFold[] =>
        isRecord(g) && typeof g.label === "string"
          ? [{ label: g.label, files: num(g.files) || undefined, added: num(g.added), deleted: num(g.deleted) }]
          : [],
      )
    : [];
  return { files, folded };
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
  return { added: "new", modified: "changed", deleted: "deleted", renamed: "renamed" }[status];
}

/** A file's line counts: a new file's length, or what changed in it. */
export function countOf(f: GitTreeFile): string {
  if (f.status === "added") return String(f.added);
  if (f.status === "deleted") return `−${f.deleted}`;
  return `+${f.added} −${f.deleted}`;
}

/** A folded line, as the tree's last row says it. */
export function foldWord(g: GitTreeFold): string {
  const lines = [g.added ? `+${g.added}` : "", g.deleted ? `−${g.deleted}` : ""].filter(Boolean).join(" ");
  const files = g.files ? `${g.files} ${g.files === 1 ? "file" : "files"}` : "";
  return [g.label, files, lines].filter(Boolean).join(" ");
}

/**
 * The byline under a block: what was frozen, where and when. A test run says
 * its exit code second, since that's what a reader of a test run looks for.
 */
export function bylineOf(block: FrozenBlock, when: (iso: string) => string): string {
  const f = block.facts;
  return [
    "frozen at save",
    block.type === "test-run" && typeof f.exit_code === "number" ? `exit ${f.exit_code}` : "",
    f.head ? `as of ${f.head}` : "",
    f.branch ?? "",
    f.dirty ? "uncommitted changes" : "",
    f.handle ? `@${f.handle}` : "",
    f.at ? when(f.at) : "",
  ]
    .filter(Boolean)
    .join(" · ");
}
