// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The app and the hub (fastapi-backend/tests/test_message_context.py) both
// assert contracts/message-context.json, so a block the hub keeps whole for an
// agent is the same block the app takes out of a message and shows as a chip.

import fs from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { CONTEXT_FENCE, RESERVED, linkTemplate, splitContext } from "@/lib/message-context";

const CONTRACT = JSON.parse(
  fs.readFileSync(path.resolve(__dirname, "../../../contracts/message-context.json"), "utf8"),
) as {
  fence: string;
  reserved: Record<string, string>;
  cases: { name: string; text: string; prose: string; context: Record<string, unknown> | null }[];
};

describe("message context", () => {
  it("names the fence and the reserved keys the contract does", () => {
    expect(CONTEXT_FENCE).toBe(CONTRACT.fence);
    expect([...RESERVED]).toEqual(Object.keys(CONTRACT.reserved));
  });

  it.each(CONTRACT.cases)("$name", ({ text, prose, context }) => {
    const got = splitContext(text);
    expect(got.prose).toBe(prose);
    expect(got.context).toEqual(context);
    if (context) {
      expect(text).toContain(got.block);
      expect(got.block?.startsWith(`\`\`\`${CONTEXT_FENCE}`)).toBe(true);
    } else {
      expect(got.block).toBeNull();
    }
  });
});

describe("linkTemplate", () => {
  const ctx = (url: string | null) => ({ ...splitContext(CONTRACT.cases[0].text).context!, url });

  it("puts {id} where the ref's id sits in the address", () => {
    expect(linkTemplate(ctx("https://geumul.example/open/furniture-studio/scene/kitchen?change=14"))).toBe(
      "https://geumul.example/open/{id}?change=14",
    );
    expect(linkTemplate(ctx("https://geumul.example/open/furniture-studio%2Fscene%2Fkitchen"))).toBe(
      "https://geumul.example/open/{id}",
    );
  });

  it("has none when the id isn't in the address, or there's no address", () => {
    expect(linkTemplate(ctx("https://geumul.example/latest"))).toBeNull();
    expect(linkTemplate(ctx(null))).toBeNull();
  });
});
