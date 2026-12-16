// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// A review in the dependencies room with a frozen `git-log`, `git-diff` and
// `git-show` (contracts/render-blocks.json), for the TUI's snapshot scenes.

import type { MockMemory } from "./fixtures";
import { facts, fence } from "./review-fences";

const LOG = "type: git-log\nrange: main..e41a9c2";
const DIFF = "type: git-diff\nrange: main..e41a9c2\npaths: package.json";
const SHOW = "type: git-show\nat: e41a9c2\npath: package.json\nlines: 18-22";
const HEAD = "e41a9c2d7b3f5a19c0e8d6b4a2f1c3e5d7b9a0c2";

export function gitReview(iso: (minsAgo: number) => string): MockMemory {
  const text = [
    "The exporter now pins strcase-utils to 4.1.2, so no install can resolve 4.1.3 again.",
    fence(LOG),
    fence(DIFF),
    "Where the pin is kept:",
    fence(SHOW),
  ].join("\n\n");
  const ran = { ...facts(iso, HEAD, null), branch: "fix/pin-strcase-utils" };
  return {
    key: "reviews/lockfile-pin",
    value: text,
    content_text: text,
    created_by: "updater",
    version: 1,
    updated_at: iso(60 * 21),
    meta: {
      "mycelium-render": [
        {
          source: LOG,
          type: "git-log",
          command: "git log main..e41a9c2",
          facts: ran,
          text: "e41a9c2  Pin strcase-utils to 4.1.2  @updater\n7d20b18  Override strcase-utils under fastcsv-lite  @updater\nc93f0e4  Test that the lockfile holds 4.1.2  Greg Tillman",
          data: {
            commits: [
              { sha: HEAD, short: "e41a9c2", subject: "Pin strcase-utils to 4.1.2", author: "Carol Dunn", handle: "updater", at: iso(60 * 22) },
              {
                sha: "7d20b18c5a3e9f1b2d4c6e8a0b1d3f5e7a9c2b4d",
                short: "7d20b18",
                subject: "Override strcase-utils under fastcsv-lite",
                author: "Carol Dunn",
                handle: "updater",
                at: iso(60 * 23),
              },
              {
                sha: "c93f0e4a1b5d7c9e2f4a6b8d0c1e3f5a7b9d2c4e",
                short: "c93f0e4",
                subject: "Test that the lockfile holds 4.1.2",
                author: "Greg Tillman",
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
          command: "git diff -M main..e41a9c2 -- package.json",
          facts: ran,
          text: "package.json  +3 -1\nci/lockfile.test.mjs  +12  new\n2 files changed, +15 -1",
          data: {
            files: [
              {
                path: "package.json",
                status: "modified",
                test_of: null,
                added: 3,
                deleted: 1,
                hunks: [
                  {
                    header: "@@ -18,5 +18,7 @@",
                    lines: [
                      { kind: "ctx", old: 18, new: 18, text: "  \"dependencies\": {" },
                      { kind: "del", old: 19, new: null, text: "    \"transitkit-export\": \"^2.6.0\"" },
                      { kind: "add", old: null, new: 19, text: "    \"transitkit-export\": \"2.6.1\"" },
                      { kind: "add", old: null, new: 20, text: "  }," },
                      { kind: "add", old: null, new: 21, text: "  \"overrides\": { \"strcase-utils\": \"4.1.2\" }" },
                      { kind: "ctx", old: 20, new: 22, text: "}" },
                    ],
                  },
                ],
              },
              {
                path: "ci/lockfile.test.mjs",
                status: "added",
                test_of: "package.json",
                added: 12,
                deleted: 0,
                hunks: [
                  {
                    header: "@@ -0,0 +1,12 @@",
                    lines: [
                      { kind: "add", old: null, new: 1, text: "test(\"the lockfile holds strcase-utils 4.1.2\", () => {" },
                      { kind: "add", old: null, new: 2, text: "  const lock = readLock();" },
                      { kind: "add", old: null, new: 3, text: "  expect(versionOf(lock, \"strcase-utils\")).toBe(\"4.1.2\");" },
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
          command: "git show e41a9c2:package.json (lines 18-22)",
          facts: ran,
          text: "18    \"dependencies\": {\n19      \"transitkit-export\": \"2.6.1\"\n20    },\n21    \"overrides\": { \"strcase-utils\": \"4.1.2\" }\n22  }",
          data: {
            path: "package.json",
            at: HEAD,
            start: 18,
            end: 22,
            file_lines: 64,
            lines: [
              { n: 18, text: "  \"dependencies\": {" },
              { n: 19, text: "    \"transitkit-export\": \"2.6.1\"" },
              { n: 20, text: "  }," },
              { n: 21, text: "  \"overrides\": { \"strcase-utils\": \"4.1.2\" }" },
              { n: 22, text: "}" },
            ],
          },
        },
      ],
    },
  };
}
