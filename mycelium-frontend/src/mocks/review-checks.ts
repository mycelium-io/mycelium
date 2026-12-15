// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// A review in the checkout room with `check` and `follow-up` blocks, one of
// each already acted on: what readers did is kept under `mycelium-blocks`,
// matched to its fence by the fence's text (contracts/render-blocks.json).
// For the TUI's snapshot scenes.

import type { MockMemory } from "./fixtures";
import { fence } from "./review-fences";

const TEST_ORDERS = "type: check\nfor: julia\ntext: Test orders went through on a real iPhone and a real Pixel.";
const FALLBACK = "type: check\nfor: reviewer\ntext: The old card form still shows when Apple Pay is off.";
const REFUNDS = "type: follow-up\nfor: builder\ntitle: Refund a double charge automatically";
const RECEIPTS = "type: follow-up\nfor: design\ntitle: Show Apple Pay on the receipt\nThe receipt says Card for now.";

export function checksReview(iso: (minsAgo: number) => string): MockMemory {
  const text = [
    "Apple Pay is ready to turn on Friday morning. Two things to confirm first:",
    fence(TEST_ORDERS),
    fence(FALLBACK),
    "And two to file for after the sale:",
    fence(REFUNDS),
    fence(RECEIPTS),
  ].join("\n\n");
  return {
    key: "reviews/apple-pay-launch",
    value: text,
    content_text: text,
    created_by: "builder",
    version: 2,
    updated_at: iso(60 * 20),
    meta: {
      "mycelium-blocks": [
        { source: FALLBACK, checked: { by: "reviewer", at: iso(60 * 20), version: 2 } },
        { source: REFUNDS, filed: { key: "work/refund-a-double-charge", by: "julia", at: iso(60 * 20) } },
      ],
    },
  };
}
