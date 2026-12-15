// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import { LANGUAGES, fenceLanguage, fileLanguage, inferLanguage, tooLongToColor } from "@/lib/code-language";

const SAMPLES: Record<string, string[]> = {
  json: ['{"order": 1042, "refunded": true}', '[\n  {"id": 1},\n  {"id": 2}\n]'],
  bash: [
    "#!/usr/bin/env bash\nset -euo pipefail\necho done",
    "$ pnpm install\n$ pnpm dev:mock",
    "cd mycelium-frontend && pnpm lint\ngit push origin main",
  ],
  python: [
    "def refund(order):\n    if order.charged:\n        return None\n    return charge(order)",
    "from app.services import tasks\nimport json\n\nclass Retry:\n    pass",
  ],
  javascript: [
    "const key = idem();\nconst retry = (order) => charge(order, key);\nconsole.log(retry);",
    "module.exports = function refund(order) {\n  return order.total;\n};",
  ],
  typescript: [
    "interface Order {\n  id: string;\n  total: number;\n}\nexport const refund = (o: Order): boolean => o.total > 0;",
    "type Retry = { key: string; tries: number };\nexport function next(r: Retry): Retry {\n  return { ...r, tries: r.tries + 1 };\n}",
  ],
  rust: ['fn main() {\n    let mut tries = 0;\n    println!("{}", tries);\n}', "use std::collections::HashMap;\npub fn refund(id: u32) -> bool {\n    true\n}"],
  go: ['package main\n\nimport "fmt"\n\nfunc main() {\n\tfmt.Println("refund")\n}', "func refund(id int) error {\n\tok, err := charge(id)\n\tif err != nil {\n\t\treturn err\n\t}\n\treturn nil\n}"],
  sql: ["SELECT id, total FROM orders WHERE refunded = false ORDER BY id;", "INSERT INTO refunds (order_id, amount) VALUES (1042, 12.50);"],
  diff: [
    "@@ -12,4 +12,5 @@ export function pageHeaders(\n   const headers = new Headers();\n-  headers.set(\"a\", \"b\");\n+  headers.set(\"a\", \"c\");",
    "diff --git a/pay.py b/pay.py\n--- a/pay.py\n+++ b/pay.py\n-old\n+new",
  ],
  yaml: ["---\nname: checkout\nversion: 3\nservices:\n  - api\n  - web", "on: push\njobs:\n  test:\n    runs-on: ubuntu-latest"],
  toml: ['[project]\nname = "mycelium"\nversion = "3.2.2"', '[tool.ruff]\nline-length = 120\nselect = ["ALL"]'],
  markup: ["<!doctype html>\n<html>\n<body><p>Hi</p></body>\n</html>", '<div class="card">\n  <h3>Refunds</h3>\n  <p>12 today</p>\n</div>'],
  css: [".card {\n  border: 1px solid var(--color-border);\n  padding: 8px;\n}", ":root {\n  --accent: teal;\n  color: red;\n}"],
  markdown: ["# Release 3.2\n\n- Refunds retry\n- See [the PR](https://example.com/pr/1)", "## Notes\n\n## Next\n* ship it"],
};

describe("inferLanguage", () => {
  for (const [lang, samples] of Object.entries(SAMPLES)) {
    it(`reads ${lang}`, () => {
      for (const sample of samples) expect(inferLanguage(sample), sample).toBe(lang);
    });
  }

  it("leaves a block with no clear answer as plain text", () => {
    for (const text of [
      "refund tests pass on staging: 41 of 41",
      "ok",
      "Error: connection refused\n    at retry (pay:12)",
      "a = 1",
      "x",
      "TODO: ship it\nthen: tell the room",
    ]) {
      expect(inferLanguage(text), text).toBeNull();
    }
  });

  it("only guesses languages the app highlights", () => {
    const ids = new Set(LANGUAGES.map((l) => l.id));
    for (const samples of Object.values(SAMPLES)) for (const s of samples) expect(ids.has(inferLanguage(s)!)).toBe(true);
  });
});

describe("tooLongToColor", () => {
  it("is true past 50,000 characters or 2,000 lines, and false up to them", () => {
    expect(tooLongToColor("a".repeat(50_000))).toBe(false);
    expect(tooLongToColor("a".repeat(50_001))).toBe(true);
    expect(tooLongToColor("a\n".repeat(1_999) + "a")).toBe(false);
    expect(tooLongToColor("a\n".repeat(2_000) + "a")).toBe(true);
  });
});

describe("fence and file names", () => {
  it("reads a fence's name and its common aliases, and nothing it doesn't highlight", () => {
    expect(fenceLanguage("py")).toBe("python");
    expect(fenceLanguage("TSX")).toBe("typescript");
    expect(fenceLanguage("shell")).toBe("bash");
    expect(fenceLanguage("html")).toBe("markup");
    expect(fenceLanguage("cobol")).toBeNull();
    expect(fenceLanguage("")).toBeNull();
  });

  it("reads a file's language from its extension", () => {
    expect(fileLanguage("src/payments/retry.py")).toBe("python");
    expect(fileLanguage("mycelium-frontend/src/lib/view-page.ts")).toBe("typescript");
    expect(fileLanguage("Makefile")).toBeNull();
  });
});
