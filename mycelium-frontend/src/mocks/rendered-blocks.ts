// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A review memory with frozen `mycelium-render` blocks, as the CLI writes
 * them on `memory set` (`lib/rendered-blocks.ts` reads them). Invented: the
 * dependencies room's fix that stops CI installs running install scripts,
 * with a file tree, a passing run, a run that failed, and a block the CLI
 * hasn't frozen yet.
 */

import { RENDER_KEY } from "@/lib/rendered-blocks";
import type { MockMemory } from "./fixtures";

const TREE_SOURCE = "type: git-tree\nrange: 3f9a2c1..8be41d0";
const PASS_SOURCE = "type: test-run\nrun: npm test -- ci/install";
const FAIL_SOURCE = "type: test-run\nrun: npm test -- ci/allow-list";
const LATER_SOURCE = "type: test-run\nrun: npm run nightly:dry-run";
const DIFF_SOURCE = "type: git-diff\nrange: 3f9a2c1..8be41d0\npaths: ci/install.sh .npmrc";
const SHOW_SOURCE = "type: git-show\nat: 8be41d0\npath: ci/allow-list.mjs\nlines: 12-24";
const LOG_SOURCE = "type: git-log\nrange: 3f9a2c1..8be41d0";
// For the mock's own reader, so the box can be ticked in the mock.
const CHECK_SOURCE = "type: check\nfor: operator\ntext: The nightly export still builds the feed with scripts off.";
const FOLLOW_SOURCE =
  "type: follow-up\nfor: updater\ntitle: Check a package added after the allow list\nThe failing test at allow-list.test.mjs:142 shows the case.";

const ctx = (n: number, text: string) => ({ kind: "ctx", old: n, new: n, text });

const runFacts = (at: string, exit_code: number | null = 0) => ({
  head: "8be41d0c7a2f9e14b3d6a8c5e0f2b7d9a1c4e6f3",
  branch: "fix/ignore-scripts",
  dirty: false,
  exit_code,
  at,
  handle: "updater",
});

export function reviewMemory(at: string): MockMemory {
  // The run's own time reads against the real clock, as the memory's does once
  // the handlers move fixture times up to today.
  const ranAt = new Date(Date.now() - 12 * 60_000).toISOString();
  const facts = (_at: string, exit_code: number | null = 0) => runFacts(ranAt, exit_code);
  return {
    key: "context/review-ignore-scripts",
    value:
      "# Review: install scripts off in CI\n\n" +
      "Every CI install now runs with `ignore-scripts`. The three packages that need a script are on an allow list.\n\n" +
      "```mycelium-render\n" + CHECK_SOURCE + "\n```\n\n" +
      "```mycelium-render\n" + TREE_SOURCE + "\n```\n\n" +
      "The commits, one per step:\n\n" +
      "```mycelium-render\n" + LOG_SOURCE + "\n```\n\n" +
      "The install step and the npm config change only a little:\n\n" +
      "```mycelium-render\n" + DIFF_SOURCE + "\n```\n\n" +
      "The allow list is read here:\n\n" +
      "```mycelium-render\n" + SHOW_SOURCE + "\n```\n\n" +
      "The install tests pass:\n\n" +
      "```mycelium-render\n" + PASS_SOURCE + "\n```\n\n" +
      "One allow-list test still fails on a package added later:\n\n" +
      "```mycelium-render\n" + FAIL_SOURCE + "\n```\n\n" +
      "```mycelium-render\n" + FOLLOW_SOURCE + "\n```\n\n" +
      "The nightly dry run goes in once the build server has it:\n\n" +
      "```mycelium-render\n" + LATER_SOURCE + "\n```\n",
    meta: {
      [RENDER_KEY]: [
        {
          source: LOG_SOURCE,
          type: "git-log",
          command: "git log 3f9a2c1..8be41d0",
          facts: facts(at, null),
          text: "8be41d0 Run CI installs with ignore-scripts\n2c71e9a Allow scripts for three packages by name\n9d04b3f Drop the postinstall hook from the exporter",
          data: {
            commits: [
              { sha: "8be41d0c7a2f9e14b3d6a8c5e0f2b7d9a1c4e6f3", subject: "Run CI installs with ignore-scripts", author: "Beth Mercer", handle: "updater" },
              { sha: "2c71e9a4b8d3f6e0a1c5b9d2e7f4a8c3b6d0e9f1", subject: "Allow scripts for three packages by name", author: "Beth Mercer", handle: "updater" },
              { sha: "9d04b3f2e8a1c7d5b0f3e9a6c2d8b4f1a7e5c3d9", subject: "Drop the postinstall hook from the exporter", author: "Carol Dunn", handle: null },
            ],
          },
        },
        {
          source: DIFF_SOURCE,
          type: "git-diff",
          command: "git diff -M 3f9a2c1..8be41d0 -- ci/install.sh .npmrc",
          facts: facts(at, null),
          text: "ci/install.sh +9 -3\n.npmrc +6 -2",
          data: {
            files: [
              {
                path: "ci/install.sh",
                status: "modified",
                added: 3,
                deleted: 1,
                hunks: [
                  {
                    header: "@@ -41,7 +41,9 @@ install_deps() {",
                    lines: [
                      ctx(41, "  cd \"$EXPORTER_DIR\""),
                      { kind: "del", old: 42, new: null, text: "  npm install" },
                      { kind: "add", old: null, new: 42, text: "  # Install exactly the lockfile, and run no package's scripts." },
                      { kind: "add", old: null, new: 43, text: "  npm ci --ignore-scripts" },
                      ctx(43, "  node ci/allow-list.mjs"),
                      { kind: "add", old: null, new: 45, text: "  npm rebuild $(node ci/allow-list.mjs --names)" },
                      ctx(44, "  npm run build:feed"),
                      ctx(45, "}"),
                    ],
                  },
                ],
              },
              {
                path: ".npmrc",
                status: "modified",
                added: 1,
                deleted: 2,
                hunks: [
                  {
                    header: "@@ -3,6 +3,5 @@",
                    lines: [
                      ctx(3, "registry=https://registry.npmjs.org/"),
                      { kind: "del", old: 4, new: null, text: "save-exact=false" },
                      { kind: "del", old: 5, new: null, text: "ignore-scripts=false" },
                      { kind: "add", old: null, new: 4, text: "ignore-scripts=true" },
                      ctx(6, "fund=false"),
                    ],
                  },
                ],
              },
            ],
            totals: { files: 2, added: 4, deleted: 3 },
          },
        },
        {
          source: SHOW_SOURCE,
          type: "git-show",
          command: "git show 8be41d0:ci/allow-list.mjs",
          facts: facts(at, null),
          text: "12  export function allowed(pkg) {",
          data: {
            path: "ci/allow-list.mjs",
            at: "8be41d0c7a2f9e14b3d6a8c5e0f2b7d9a1c4e6f3",
            lines: [
              "/** The packages whose install script CI runs: by name, at a pinned version. */",
              "export function allowed(pkg) {",
              "  // A name alone would let a new version's script through.",
              "  return ALLOWED.get(pkg.name) === pkg.version;",
              "}",
              "",
              "/** Every package in the lockfile that wants a script and isn't allowed. */",
              "export function refused(lock) {",
              "  return lock.packages.filter((p) => p.hasInstallScript && !allowed(p));",
              "}",
            ].map((text, i) => ({ n: 12 + i, text })),
          },
        },
        {
          source: TREE_SOURCE,
          type: "git-tree",
          command: "git diff --name-status --numstat -M 3f9a2c1..8be41d0",
          facts: facts(at, null),
          text: "ci/\n  install.sh  changed  +48 −12\n  ...",
          data: {
            files: [
              { path: "ci/install.sh", status: "modified", added: 48, deleted: 12 },
              { path: "ci/install.test.mjs", status: "modified", added: 61, deleted: 4, test_of: "ci/install.sh" },
              { path: "ci/allow-list.mjs", status: "added", added: 94, deleted: 0 },
              { path: "ci/allow-list.test.mjs", status: "added", added: 117, deleted: 0, test_of: "ci/allow-list.mjs" },
              { path: ".npmrc", status: "modified", added: 9, deleted: 3 },
              { path: "package.json", status: "modified", added: 6, deleted: 2 },
              { path: "scripts/postinstall.mjs", status: "deleted", added: 0, deleted: 37 },
              { path: "docs/ci.md", status: "modified", added: 14, deleted: 1 },
            ],
            folded: [
              { label: "lockfiles", files: ["package-lock.json"], added: 212, deleted: 40 },
              {
                label: "generated",
                files: ["feed/schema.ts", "feed/types.ts", "feed/schema.json"],
                added: 88,
                deleted: 0,
              },
            ],
            totals: { files: 12, added: 649, deleted: 99 },
          },
        },
        {
          source: PASS_SOURCE,
          type: "test-run",
          command: "npm test -- ci/install",
          facts: facts(at),
          text: "42 passed in 6.1s",
          data: { summary: "42 passed in 6.1s", tail: [] },
        },
        {
          source: FAIL_SOURCE,
          type: "test-run",
          command: "npm test -- ci/allow-list",
          facts: facts(at, 1),
          text: "1 failed, 17 passed in 3.4s",
          data: {
            summary: "1 failed, 17 passed in 3.4s",
            tail: [
              " ✓ runs no install script by default",
              " ✓ runs the script of an allowed package",
              " ✓ refuses an allowed package at a new version",
              " ✓ refuses strcase-utils 4.1.3",
              " ✓ names every refused package in the log",
              " ✓ installs from the lockfile only",
              " ✓ fails when the lockfile is out of date",
              " ✗ refuses a package added after the allow list",
              "   Expected: 1 refused",
              "   Received: 0 refused",
              "     at allow-list.test.mjs:142:7",
            ],
          },
        },
      ],
    },
    created_by: "updater",
    version: 1,
    updated_at: at,
  };
}
