// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// What the mock review memories share: a block's fence, and the facts of a
// run on the agent's checkout.

export const fence = (source: string): string => "```mycelium-render\n" + source + "\n```";

export const facts = (iso: (minsAgo: number) => string, head: string, exitCode: number | null) => ({
  head,
  branch: "apple-pay-sheet",
  dirty: false,
  exit_code: exitCode,
  at: iso(60 * 22),
  handle: "builder",
  repo: "acme/checkout",
});
