// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// A review in the dependencies room with `check` and `follow-up` blocks, one
// of each already acted on: what readers did is kept under `mycelium-blocks`,
// matched to its fence by the fence's text (contracts/render-blocks.json).
// For the TUI's snapshot scenes.

import type { MockMemory } from "./fixtures";
import { fence } from "./review-fences";

const NO_TOKENS = "type: check\nfor: julia\ntext: The nightly build ran with no tokens after rotation.";
const OLD_REVOKED = "type: check\nfor: reviewer\ntext: Every old CI token answers 401 now.";
const DEPLOY_KEY = "type: follow-up\nfor: updater\ntitle: Rotate the deploy key";
const AUDIT_LOG = "type: follow-up\nfor: auditor\ntitle: Read the registry's audit log for Tuesday\nLook for any publish made with the old token.";

export function checksReview(iso: (minsAgo: number) => string): MockMemory {
  const text = [
    "The CI tokens are ready to rotate on Friday night. Two things to confirm first:",
    fence(NO_TOKENS),
    fence(OLD_REVOKED),
    "And two to file for after the hold:",
    fence(DEPLOY_KEY),
    fence(AUDIT_LOG),
  ].join("\n\n");
  return {
    key: "reviews/token-rotation",
    value: text,
    content_text: text,
    created_by: "updater",
    version: 2,
    updated_at: iso(60 * 20),
    meta: {
      "mycelium-blocks": [
        { source: OLD_REVOKED, checked: { by: "reviewer", at: iso(60 * 20), version: 2 } },
        { source: DEPLOY_KEY, filed: { key: "work/rotate-the-deploy-key", by: "julia", at: iso(60 * 20) } },
      ],
    },
  };
}
