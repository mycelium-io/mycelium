// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Contract drift guard for what acting on a message writes (app side). The TUI
// writes the same from its own copy (mycelium-cli's
// `tui/state/message_actions.py`), and both assert
// contracts/message-actions.json.

import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { appendToDraft, quoteText, replyText, silenceMentions, taskBody, taskTitle } from "@/lib/message-actions";

const CONTRACT = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../contracts/message-actions.json"), "utf-8"),
) as {
  reply: { sender: string; text: string }[];
  silence: { text: string; silent: string }[];
  quote: { content: string; sender: string; text: string }[];
  append: { draft: string; text: string; draft_after: string }[];
  task_title: { content: string; title: string }[];
  task_body: { content: string; sender: string; link: string | null; body: string }[];
};

describe("message-actions contract", () => {
  it("replies and quotes as frozen", () => {
    for (const c of CONTRACT.reply) expect(replyText(c.sender)).toBe(c.text);
    for (const c of CONTRACT.silence) expect(silenceMentions(c.text)).toBe(c.silent);
    for (const c of CONTRACT.quote) expect(quoteText(c.content, c.sender)).toBe(c.text);
    for (const c of CONTRACT.append) expect(appendToDraft(c.draft, c.text)).toBe(c.draft_after);
  });

  it("makes a task from a message as frozen", () => {
    for (const c of CONTRACT.task_title) expect(taskTitle(c.content)).toBe(c.title);
    for (const c of CONTRACT.task_body) expect(taskBody(c.content, c.sender, c.link)).toBe(c.body);
  });
});
