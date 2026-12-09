// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import path from "node:path";
import { defineConfig } from "vitest/config";

// The sandboxed page frame's rules, checked in a real browser (Playwright)
// rather than jsdom, which enforces neither a sandbox nor a CSP.
export default defineConfig({
  resolve: {
    alias: { "@": path.resolve(__dirname, "src") },
  },
  test: {
    environment: "node",
    include: ["src/**/*.frame.test.ts"],
  },
});
