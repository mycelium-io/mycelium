// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// A review in the checkout room with a frozen `git-log`, `git-diff` and
// `git-show` (contracts/render-blocks.json), for the TUI's snapshot scenes.

import type { MockMemory } from "./fixtures";
import { facts, fence } from "./review-fences";

const LOG = "type: git-log\nrange: main..e41a9c2";
const DIFF = "type: git-diff\nrange: main..e41a9c2\npaths: src/payments";
const SHOW = "type: git-show\nat: e41a9c2\npath: src/payments/retry.py\nlines: 18-22";
const HEAD = "e41a9c2d7b3f5a19c0e8d6b4a2f1c3e5d7b9a0c2";

export function gitReview(iso: (minsAgo: number) => string): MockMemory {
  const text = [
    "The retry now keeps the payment's key, so a retried charge is refused rather than taken twice.",
    fence(LOG),
    fence(DIFF),
    "Where the key is kept:",
    fence(SHOW),
  ].join("\n\n");
  const ran = { ...facts(iso, HEAD, null), branch: "double-charge-fix" };
  return {
    key: "reviews/refund-retry",
    value: text,
    content_text: text,
    created_by: "builder",
    version: 1,
    updated_at: iso(60 * 21),
    meta: {
      "mycelium-render": [
        {
          source: LOG,
          type: "git-log",
          command: "git log main..e41a9c2",
          facts: ran,
          text: "e41a9c2  Keep the payment's key across retries  @builder\n7d20b18  Refuse a second charge with the same key  @builder\nc93f0e4  Test a timeout between charge and reply  Ana Ruiz",
          data: {
            commits: [
              { sha: HEAD, short: "e41a9c2", subject: "Keep the payment's key across retries", author: "Ada Lee", handle: "builder", at: iso(60 * 22) },
              {
                sha: "7d20b18c5a3e9f1b2d4c6e8a0b1d3f5e7a9c2b4d",
                short: "7d20b18",
                subject: "Refuse a second charge with the same key",
                author: "Ada Lee",
                handle: "builder",
                at: iso(60 * 23),
              },
              {
                sha: "c93f0e4a1b5d7c9e2f4a6b8d0c1e3f5a7b9d2c4e",
                short: "c93f0e4",
                subject: "Test a timeout between charge and reply",
                author: "Ana Ruiz",
                handle: null,
                at: iso(60 * 24),
              },
            ],
            total: 3,
          },
        },
        {
          source: DIFF,
          type: "git-diff",
          command: "git diff -M main..e41a9c2 -- src/payments",
          facts: ran,
          text: "src/payments/retry.py  +3 -1\nsrc/payments/test_retry.py  +12  new\n2 files changed, +15 -1",
          data: {
            files: [
              {
                path: "src/payments/retry.py",
                status: "modified",
                test_of: null,
                added: 3,
                deleted: 1,
                hunks: [
                  {
                    header: "@@ -18,5 +18,7 @@ def retry(order):",
                    lines: [
                      { kind: "ctx", old: 18, new: 18, text: "def retry(order):" },
                      { kind: "del", old: 19, new: null, text: "    key = new_key()" },
                      { kind: "add", old: null, new: 19, text: "    key = order.idempotency_key" },
                      { kind: "add", old: null, new: 20, text: "    if charged(key):" },
                      { kind: "add", old: null, new: 21, text: "        return refused(order)" },
                      { kind: "ctx", old: 20, new: 22, text: "    return charge(order, key=key)" },
                    ],
                  },
                ],
              },
              {
                path: "src/payments/test_retry.py",
                status: "added",
                test_of: "src/payments/retry.py",
                added: 12,
                deleted: 0,
                hunks: [
                  {
                    header: "@@ -0,0 +1,12 @@",
                    lines: [
                      { kind: "add", old: null, new: 1, text: "def test_a_second_charge_is_refused(order):" },
                      { kind: "add", old: null, new: 2, text: "    retry(order)" },
                      { kind: "add", old: null, new: 3, text: "    assert retry(order).refused" },
                    ],
                  },
                ],
              },
            ],
            folded: [],
            totals: { files: 2, added: 15, deleted: 1 },
          },
        },
        {
          source: SHOW,
          type: "git-show",
          command: "git show e41a9c2:src/payments/retry.py (lines 18-22)",
          facts: ran,
          text: "18  def retry(order):\n19      key = order.idempotency_key\n20      if charged(key):\n21          return refused(order)\n22      return charge(order, key=key)",
          data: {
            path: "src/payments/retry.py",
            at: HEAD,
            start: 18,
            end: 22,
            file_lines: 64,
            lines: [
              { n: 18, text: "def retry(order):" },
              { n: 19, text: "    key = order.idempotency_key" },
              { n: 20, text: "    if charged(key):" },
              { n: 21, text: "        return refused(order)" },
              { n: 22, text: "    return charge(order, key=key)" },
            ],
          },
        },
      ],
    },
  };
}
