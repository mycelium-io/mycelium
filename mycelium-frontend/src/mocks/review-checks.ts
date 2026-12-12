// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// A review in the checkout room with `mycelium-check` and
// `mycelium-follow-up` blocks, one of each already acted on: what readers did
// is kept under `mycelium-actions`, matched to its fence by kind and the
// fence's text (contracts/render-blocks.json). For the TUI's snapshot scenes.

import type { MockMemory } from "./fixtures";
import { fence } from "./review-fences";

const TEST_ORDERS = "for: julia\nTest orders went through on a real iPhone and a real Pixel.";
const FALLBACK = "for: reviewer\nThe old card form still shows when Apple Pay is off.";
const REFUNDS = "for: builder\ntitle: Refund a double charge automatically";
const RECEIPTS = "for: design\ntitle: Show Apple Pay on the receipt\nThe receipt says Card for now.";

export function checksReview(iso: (minsAgo: number) => string): MockMemory {
  const text = [
    "Apple Pay is ready to turn on Friday morning. Two things to confirm first:",
    fence(TEST_ORDERS, "mycelium-check"),
    fence(FALLBACK, "mycelium-check"),
    "And two to file for after the sale:",
    fence(REFUNDS, "mycelium-follow-up"),
    fence(RECEIPTS, "mycelium-follow-up"),
  ].join("\n\n");
  return {
    key: "reviews/apple-pay-launch",
    value: text,
    content_text: text,
    created_by: "builder",
    version: 2,
    updated_at: iso(60 * 20),
    meta: {
      "mycelium-actions": [
        { source: FALLBACK, kind: "check", by: "reviewer", at: iso(60 * 20) },
        {
          source: REFUNDS,
          kind: "follow-up",
          by: "julia",
          at: iso(60 * 20),
          task: "work/refund-a-double-charge",
        },
      ],
    },
  };
}
