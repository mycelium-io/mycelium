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
const DIFF_SOURCE = "type: git-diff\nrange: 3f9a2c1..8be41d0\npaths: src/payments/charge.ts src/checkout/confirm.tsx";
const SHOW_SOURCE = "type: git-show\nat: 8be41d0\npath: src/payments/idempotency.ts\nlines: 12-24";
const LOG_SOURCE = "type: git-log\nrange: 3f9a2c1..8be41d0";
// For the mock's own reader, so the box can be ticked in the mock.
const CHECK_SOURCE = "type: check\nfor: operator\ntext: Refunds over $50 still go to support, not back to the card.";
const FOLLOW_SOURCE =
  "type: follow-up\nfor: builder\ntitle: Refund a charge that times out after it goes through\nThe failing test at refunds.test.ts:142 shows the case.";

const ctx = (n: number, text: string) => ({ kind: "ctx", old: n, new: n, text });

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
      "```mycelium-render\n" + CHECK_SOURCE + "\n```\n\n" +
      "```mycelium-render\n" + TREE_SOURCE + "\n```\n\n" +
      "The commits, one per step:\n\n" +
      "```mycelium-render\n" + LOG_SOURCE + "\n```\n\n" +
      "The charge path and the confirm screen change only a little:\n\n" +
      "```mycelium-render\n" + DIFF_SOURCE + "\n```\n\n" +
      "The key is made once per order, here:\n\n" +
      "```mycelium-render\n" + SHOW_SOURCE + "\n```\n\n" +
      "The checkout tests pass:\n\n" +
      "```mycelium-render\n" + PASS_SOURCE + "\n```\n\n" +
      "One refund test still fails on a timeout after the charge:\n\n" +
      "```mycelium-render\n" + FAIL_SOURCE + "\n```\n\n" +
      "```mycelium-render\n" + FOLLOW_SOURCE + "\n```\n\n" +
      "The end-to-end run goes in once staging is up:\n\n" +
      "```mycelium-render\n" + LATER_SOURCE + "\n```\n",
    meta: {
      [RENDER_KEY]: [
        {
          source: LOG_SOURCE,
          type: "git-log",
          command: "git log --format=%H%x09%s%x09%an%x09%(trailers:key=Mycelium-Handle,valueonly) 3f9a2c1..8be41d0",
          facts: facts(at, null),
          text: "8be41d0 Refund a retried charge once\n2c71e9a Make the idempotency key per order\n9d04b3f Drop the retry banner",
          data: {
            commits: [
              { sha: "8be41d0c7a2f9e14b3d6a8c5e0f2b7d9a1c4e6f3", subject: "Refund a retried charge once", author: "Morgan Reyes", handle: "builder" },
              { sha: "2c71e9a4b8d3f6e0a1c5b9d2e7f4a8c3b6d0e9f1", subject: "Make the idempotency key per order", author: "Morgan Reyes", handle: "builder" },
              { sha: "9d04b3f2e8a1c7d5b0f3e9a6c2d8b4f1a7e5c3d9", subject: "Drop the retry banner from the confirm screen", author: "Ada Lindqvist", handle: null },
            ],
          },
        },
        {
          source: DIFF_SOURCE,
          type: "git-diff",
          command: "git diff -M 3f9a2c1..8be41d0 -- src/payments/charge.ts src/checkout/confirm.tsx",
          facts: facts(at, null),
          text: "src/payments/charge.ts +9 -3\nsrc/checkout/confirm.tsx +6 -2",
          data: {
            files: [
              {
                path: "src/payments/charge.ts",
                status: "modified",
                added: 3,
                deleted: 1,
                hunks: [
                  {
                    header: "@@ -41,7 +41,9 @@ export async function charge(order: Order) {",
                    lines: [
                      ctx(41, "  const amount = totalOf(order);"),
                      { kind: "del", old: 42, new: null, text: "  const key = crypto.randomUUID();" },
                      { kind: "add", old: null, new: 42, text: "  // One key per order, so a retry can't charge twice." },
                      { kind: "add", old: null, new: 43, text: "  const key = idempotencyKey(order);" },
                      ctx(43, "  return stripe.charges.create("),
                      { kind: "add", old: null, new: 45, text: "    { idempotencyKey: key }," },
                      ctx(44, "    { amount, currency: order.currency },"),
                      ctx(45, "  );"),
                    ],
                  },
                ],
              },
              {
                path: "src/checkout/confirm.tsx",
                status: "modified",
                added: 1,
                deleted: 2,
                hunks: [
                  {
                    header: "@@ -88,6 +88,5 @@ function Confirm() {",
                    lines: [
                      ctx(88, "      <OrderSummary order={order} />"),
                      { kind: "del", old: 89, new: null, text: "      {retrying && <RetryBanner />}" },
                      { kind: "del", old: 90, new: null, text: "      <PayButton onPay={pay} />" },
                      { kind: "add", old: null, new: 89, text: "      <PayButton onPay={pay} disabled={paying} />" },
                      ctx(91, "    </Page>"),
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
          command: "git show 8be41d0:src/payments/idempotency.ts",
          facts: facts(at, null),
          text: "12  export function idempotencyKey(order: Order): string {",
          data: {
            path: "src/payments/idempotency.ts",
            at: "8be41d0c7a2f9e14b3d6a8c5e0f2b7d9a1c4e6f3",
            lines: [
              "/** The key Stripe dedupes a charge on: one per order, whatever retries it. */",
              "export function idempotencyKey(order: Order): string {",
              "  // The order id alone would collide across a refund and its charge.",
              "  return `charge:${order.id}:${order.attempt ?? 0}`;",
              "}",
              "",
              "/** A refund's key, tied to the charge it reverses. */",
              "export function refundKey(order: Order, chargeId: string): string {",
              "  return `refund:${order.id}:${chargeId}`;",
              "}",
            ].map((text, i) => ({ n: 12 + i, text })),
          },
        },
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
