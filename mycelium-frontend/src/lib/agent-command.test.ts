// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import { memoryCommand, roomCommand, taskCommand } from "./agent-command";

describe("commands for an agent", () => {
  it("reads a memory", () => {
    expect(memoryCommand("dependencies", "context/api")).toBe("mycelium memory get context/api --room dependencies");
  });

  it("reads a task and its thread, one command a line", () => {
    expect(taskCommand("dependencies", "work/pin-strcase-utils").split("\n")).toEqual([
      "mycelium memory get work/pin-strcase-utils --room dependencies",
      "mycelium board messages work/pin-strcase-utils --room dependencies",
    ]);
  });

  it("catches up on a room", () => {
    expect(roomCommand("dependencies").split("\n")).toEqual([
      "mycelium board --room dependencies",
      "mycelium room messages --room dependencies",
    ]);
  });

  it("quotes a value the shell would split", () => {
    expect(memoryCommand("my room", "notes/it's here")).toBe(
      "mycelium memory get 'notes/it'\\''s here' --room 'my room'",
    );
  });
});
