// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Review memories in the checkout room whose `mycelium-render` blocks are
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

const SHEET_TREE = "type: git-tree\nrange: 3f9c2e1..8b41d07";
const SHEET_RUN = "type: test-run\nrun: pnpm test src/checkout";
const FIX_RUN = "type: test-run\nrun: uv run pytest tests/payments -q";
const FIX_TREE = "type: git-tree\nbase: main";

export function reviewMemories(iso: (minsAgo: number) => string): MockMemory[] {
  return [...blockReviews(iso), gitReview(iso), checksReview(iso)];
}

function blockReviews(iso: (minsAgo: number) => string): MockMemory[] {
  const sheet = [
    "The Apple Pay sheet is built behind a flag, with the old card form kept as the fallback.",
    fence(SHEET_TREE),
    fence(SHEET_RUN),
  ].join("\n\n");
  const fix = [
    "The double-charge fix holds a payment's key across retries. Two tests still fail on the retry path.",
    fence(FIX_RUN),
    "The file tree goes here once it runs:",
    fence(FIX_TREE),
  ].join("\n\n");
  return [
    {
      key: "reviews/apple-pay-sheet",
      value: sheet,
      content_text: sheet,
      created_by: "builder",
      version: 1,
      updated_at: iso(60 * 22),
      meta: {
        "mycelium-render": [
          {
            source: SHEET_TREE,
            type: "git-tree",
            command: "git diff --name-status -M --numstat 3f9c2e1 8b41d07",
            facts: facts(iso, "8b41d07e5a9c2f13d6b0e47a19c8f2d35e6b7a40", null),
            text: [
              "src/checkout/",
              "  apple-pay-sheet.tsx  +212  new",
              "    apple-pay-sheet.test.tsx  +96  new",
              "  card-form.tsx  +4 -2",
              "  legacy-wallet.ts  -41  deleted",
              "  pay-button.tsx  +18 -6",
              "src/lib/",
              "  flags.ts  +3",
              "folded: lockfiles 1 file +312 -20, generated 2 files +6 -1",
              "9 files changed, +651 -70",
            ].join("\n"),
            data: {
              files: [
                { path: "src/checkout/apple-pay-sheet.tsx", status: "added", added: 212, deleted: 0, test_of: null },
                {
                  path: "src/checkout/apple-pay-sheet.test.tsx",
                  status: "added",
                  added: 96,
                  deleted: 0,
                  test_of: "src/checkout/apple-pay-sheet.tsx",
                },
                { path: "src/checkout/pay-button.tsx", status: "modified", added: 18, deleted: 6, test_of: null },
                { path: "src/checkout/card-form.tsx", status: "modified", added: 4, deleted: 2, test_of: null },
                { path: "src/lib/flags.ts", status: "modified", added: 3, deleted: 0, test_of: null },
                { path: "src/checkout/legacy-wallet.ts", status: "deleted", added: 0, deleted: 41, test_of: null },
              ],
              folded: [
                { label: "lockfiles", files: ["pnpm-lock.yaml"], added: 312, deleted: 20 },
                { label: "generated", files: ["src/lib/api.gen.ts", "docs/openapi.json"], added: 6, deleted: 1 },
              ],
              totals: { files: 9, added: 651, deleted: 70 },
            },
          },
          {
            source: SHEET_RUN,
            type: "test-run",
            command: "pnpm test src/checkout",
            facts: facts(iso, "8b41d07e5a9c2f13d6b0e47a19c8f2d35e6b7a40", 0),
            text: "$ pnpm test src/checkout\n48 passed in 6.3s\nexit 0",
            data: { summary: "48 passed in 6.3s", tail: [] },
          },
        ],
      },
    },
    {
      key: "reviews/double-charge-fix",
      value: fix,
      content_text: fix,
      created_by: "builder",
      version: 1,
      updated_at: iso(60 * 23),
      meta: {
        "mycelium-render": [
          {
            source: FIX_RUN,
            type: "test-run",
            command: "uv run pytest tests/payments -q",
            facts: { ...facts(iso, "c27e9a4b1f3d5e7a9c0b2d4f6e8a1c3b5d7f9e02", 1), branch: "double-charge-fix", dirty: true },
            text: [
              "$ uv run pytest tests/payments -q",
              "2 failed, 61 passed in 3.8s",
              "exit 1",
              "FAILED tests/payments/test_retry.py::test_retry_keeps_the_key - KeyError: 'idem'",
              "FAILED tests/payments/test_retry.py::test_second_charge_is_refused - assert 2 == 1",
            ].join("\n"),
            data: {
              summary: "2 failed, 61 passed in 3.8s",
              tail: [
                "FAILED tests/payments/test_retry.py::test_retry_keeps_the_key - KeyError: 'idem'",
                "FAILED tests/payments/test_retry.py::test_second_charge_is_refused - assert 2 == 1",
              ],
            },
          },
        ],
      },
    },
  ];
}
