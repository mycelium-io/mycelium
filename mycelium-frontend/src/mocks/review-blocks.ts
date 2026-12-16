// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Review memories in the dependencies room whose `mycelium-render` blocks are
// already frozen, as `memory set` keeps them: one entry per block under the
// `mycelium-render` frontmatter key (contracts/render-blocks.json), matched
// to its fence by the fence's text. One review has a file tree and a passing
// run; another a failed run and a fence that hasn't run yet; the rest are in
// ./review-git.ts (a log, a diff and an excerpt) and ./review-checks.ts
// (checks and follow-ups, with what readers did kept under
// `mycelium-blocks`). The TUI's snapshot scenes are recorded from these.

import type { MockMemory } from "./fixtures";
import { checksReview } from "./review-checks";
import { facts, fence } from "./review-fences";
import { gitReview } from "./review-git";

const SWITCH_TREE = "type: git-tree\nrange: 3f9c2e1..8b41d07";
const SWITCH_RUN = "type: test-run\nrun: npm test -- ci/nightly";
const FIX_RUN = "type: test-run\nrun: npm test -- ci/install";
const FIX_TREE = "type: git-tree\nbase: main";

export function reviewMemories(iso: (minsAgo: number) => string): MockMemory[] {
  return [...blockReviews(iso), gitReview(iso), checksReview(iso)];
}

function blockReviews(iso: (minsAgo: number) => string): MockMemory[] {
  const sheet = [
    "The nightly build runs npm ci behind a switch. The old npm install step stays as the fallback until the dry run passes.",
    fence(SWITCH_TREE),
    fence(SWITCH_RUN),
  ].join("\n\n");
  const fix = [
    "The install-script fix keeps scripts off for every package not on the allow list. Two tests still fail on a package added later.",
    fence(FIX_RUN),
    "The file tree goes here once it runs:",
    fence(FIX_TREE),
  ].join("\n\n");
  return [
    {
      key: "reviews/npm-ci-switch",
      value: sheet,
      content_text: sheet,
      created_by: "updater",
      version: 1,
      updated_at: iso(60 * 22),
      meta: {
        "mycelium-render": [
          {
            source: SWITCH_TREE,
            type: "git-tree",
            command: "git diff --name-status -M --numstat 3f9c2e1 8b41d07",
            facts: facts(iso, "8b41d07e5a9c2f13d6b0e47a19c8f2d35e6b7a40", null),
            text: [
              "ci/",
              "  nightly.sh  +212  new",
              "    nightly.test.mjs  +96  new",
              "  install.sh  +4 -2",
              "  legacy-install.sh  -41  deleted",
              "  export-feed.sh  +18 -6",
              "ci/lib/",
              "  switches.mjs  +3",
              "folded: lockfiles 1 file +312 -20, generated 2 files +6 -1",
              "9 files changed, +651 -70",
            ].join("\n"),
            data: {
              files: [
                { path: "ci/nightly.sh", status: "added", added: 212, deleted: 0, test_of: null },
                {
                  path: "ci/nightly.test.mjs",
                  status: "added",
                  added: 96,
                  deleted: 0,
                  test_of: "ci/nightly.sh",
                },
                { path: "ci/export-feed.sh", status: "modified", added: 18, deleted: 6, test_of: null },
                { path: "ci/install.sh", status: "modified", added: 4, deleted: 2, test_of: null },
                { path: "ci/lib/switches.mjs", status: "modified", added: 3, deleted: 0, test_of: null },
                { path: "ci/legacy-install.sh", status: "deleted", added: 0, deleted: 41, test_of: null },
              ],
              folded: [
                { label: "lockfiles", files: ["package-lock.json"], added: 312, deleted: 20 },
                { label: "generated", files: ["feed/schema.gen.ts", "docs/feed.json"], added: 6, deleted: 1 },
              ],
              totals: { files: 9, added: 651, deleted: 70 },
            },
          },
          {
            source: SWITCH_RUN,
            type: "test-run",
            command: "npm test -- ci/nightly",
            facts: facts(iso, "8b41d07e5a9c2f13d6b0e47a19c8f2d35e6b7a40", 0),
            text: "$ npm test -- ci/nightly\n48 passed in 6.3s\nexit 0",
            data: { summary: "48 passed in 6.3s", tail: [] },
          },
        ],
      },
    },
    {
      key: "reviews/ignore-scripts-fix",
      value: fix,
      content_text: fix,
      created_by: "updater",
      version: 1,
      updated_at: iso(60 * 23),
      meta: {
        "mycelium-render": [
          {
            source: FIX_RUN,
            type: "test-run",
            command: "npm test -- ci/install",
            facts: { ...facts(iso, "c27e9a4b1f3d5e7a9c0b2d4f6e8a1c3b5d7f9e02", 1), branch: "fix/ignore-scripts", dirty: true },
            text: [
              "$ npm test -- ci/install",
              "2 failed, 61 passed in 3.8s",
              "exit 1",
              "FAILED ci/install.test.mjs > refuses a package added later - TypeError: no entry 'fastcsv-lite'",
              "FAILED ci/install.test.mjs > runs no script for strcase-utils - expected 1 to be 0",
            ].join("\n"),
            data: {
              summary: "2 failed, 61 passed in 3.8s",
              tail: [
                "FAILED ci/install.test.mjs > refuses a package added later - TypeError: no entry 'fastcsv-lite'",
                "FAILED ci/install.test.mjs > runs no script for strcase-utils - expected 1 to be 0",
              ],
            },
          },
        ],
      },
    },
  ];
}
