// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A review memory with frozen `mycelium-render` blocks, as the CLI writes
 * them on `memory set` (`lib/rendered-blocks.ts` reads them). Invented: the
 * checkout room's double-charge fix, with a file tree, a passing run, a run
 * that failed, and a block the CLI hasn't frozen yet.
 */

import { RENDER_KEY } from "@/lib/rendered-blocks";
import type { MockMemory } from "./fixtures";

const TREE_SOURCE = "type: git-tree\nrange: 3f9a2c1..8be41d0";
const PASS_SOURCE = "type: test-run\nrun: pnpm test src/checkout";
const FAIL_SOURCE = "type: test-run\nrun: pnpm test src/refunds";
const LATER_SOURCE = "type: test-run\nrun: pnpm test:e2e checkout";

const runFacts = (at: string, exit_code: number | null = 0) => ({
  head: "8be41d0c7a2f9e14b3d6a8c5e0f2b7d9a1c4e6f3",
  branch: "fix/double-charge",
  dirty: false,
  exit_code,
  at,
  handle: "builder",
});

export function reviewMemory(at: string): MockMemory {
  // The run's own time reads against the real clock, as the memory's does once
  // the handlers move fixture times up to today.
  const ranAt = new Date(Date.now() - 12 * 60_000).toISOString();
  const facts = (_at: string, exit_code: number | null = 0) => runFacts(ranAt, exit_code);
  return {
    key: "context/review-double-charge-fix",
    value:
      "# Review: the double-charge fix\n\n" +
      "Refunds now reuse the order's idempotency key, so a retried charge can't land twice.\n\n" +
      "```mycelium-render\n" + TREE_SOURCE + "\n```\n\n" +
      "The checkout tests pass:\n\n" +
      "```mycelium-render\n" + PASS_SOURCE + "\n```\n\n" +
      "One refund test still fails on a timeout after the charge:\n\n" +
      "```mycelium-render\n" + FAIL_SOURCE + "\n```\n\n" +
      "The end-to-end run goes in once staging is up:\n\n" +
      "```mycelium-render\n" + LATER_SOURCE + "\n```\n",
    meta: {
      [RENDER_KEY]: [
        {
          source: TREE_SOURCE,
          type: "git-tree",
          command: "git diff --name-status --numstat -M 3f9a2c1..8be41d0",
          facts: facts(at, null),
          text: "src/payments/\n  refunds.ts  changed  +48 −12\n  ...",
          data: {
            files: [
              { path: "src/payments/refunds.ts", status: "modified", added: 48, deleted: 12 },
              { path: "src/payments/refunds.test.ts", status: "modified", added: 61, deleted: 4, test_of: "src/payments/refunds.ts" },
              { path: "src/payments/idempotency.ts", status: "added", added: 94, deleted: 0 },
              { path: "src/payments/idempotency.test.ts", status: "added", added: 117, deleted: 0, test_of: "src/payments/idempotency.ts" },
              { path: "src/payments/charge.ts", status: "modified", added: 9, deleted: 3 },
              { path: "src/checkout/confirm.tsx", status: "modified", added: 6, deleted: 2 },
              { path: "src/checkout/retry-banner.tsx", status: "deleted", added: 0, deleted: 37 },
              { path: "docs/refunds.md", status: "modified", added: 14, deleted: 1 },
            ],
            folded: [
              { label: "lockfiles", files: ["pnpm-lock.yaml"], added: 212, deleted: 40 },
              {
                label: "generated",
                files: ["src/api/client.ts", "src/api/types.ts", "src/api/schema.json"],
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
          command: "pnpm test src/checkout",
          facts: facts(at),
          text: "42 passed in 6.1s",
          data: { summary: "42 passed in 6.1s", tail: [] },
        },
        {
          source: FAIL_SOURCE,
          type: "test-run",
          command: "pnpm test src/refunds",
          facts: facts(at, 1),
          text: "1 failed, 17 passed in 3.4s",
          data: {
            summary: "1 failed, 17 passed in 3.4s",
            tail: [
              " ✓ refunds a double charge under $50 automatically",
              " ✓ sends a refund over $50 to support",
              " ✓ reuses the idempotency key on a retry",
              " ✓ keeps one refund when the webhook arrives twice",
              " ✓ records who approved a manual refund",
              " ✓ refunds in the order's currency",
              " ✓ leaves a settled refund alone",
              " ✗ refunds a charge that timed out after it went through",
              "   Expected: 1 refund",
              "   Received: 0 refunds",
              "     at refunds.test.ts:142:7",
            ],
          },
        },
      ],
    },
    created_by: "builder",
    version: 1,
    updated_at: at,
  };
}
