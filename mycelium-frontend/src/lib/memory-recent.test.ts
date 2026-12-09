// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import type { MemorySummary } from "@/lib/api";
import { groupOf, groupRecent, stampOf } from "@/lib/memory-recent";

// A Wednesday afternoon, local time.
const NOW = new Date(2026, 11, 9, 15, 0);
const at = (y: number, mo: number, d: number, h = 12) => new Date(y, mo, d, h, 0).toISOString();
const memory = (key: string, updated_at: string): MemorySummary => ({
  key,
  title: key,
  version: 1,
  created_by: "ada",
  updated_at,
});

describe("groupOf", () => {
  it("widens with age: days, then weeks, then months, then years", () => {
    const label = (iso: string) => groupOf(iso, NOW).label;
    expect(label(at(2026, 11, 9, 9))).toBe("Today");
    expect(label(at(2026, 11, 8))).toBe("Yesterday");
    // This week runs from Monday the 7th.
    expect(label(at(2026, 11, 7))).toBe("This week");
    expect(label(at(2026, 11, 6))).toBe("Last week");
    expect(label(at(2026, 10, 30))).toBe("Last week");
    expect(label(at(2026, 10, 29))).toBe(new Date(2026, 10, 1).toLocaleDateString(undefined, { month: "long" }));
    expect(label(at(2026, 0, 15))).toBe(new Date(2026, 0, 1).toLocaleDateString(undefined, { month: "long" }));
    // Within the last twelve months, a month of last year names its year.
    expect(label(at(2025, 11, 20))).toBe(
      new Date(2025, 11, 1).toLocaleDateString(undefined, { month: "long", year: "numeric" }),
    );
    // Further back, a year at a time.
    expect(label(at(2025, 2, 3))).toBe("2025");
    expect(label(at(2023, 5, 1))).toBe("2023");
  });

  it("stamps each group's rows at the grain that tells them apart", () => {
    expect(groupOf(at(2026, 11, 9), NOW).grain).toBe("time");
    expect(groupOf(at(2026, 11, 7), NOW).grain).toBe("weekday");
    expect(groupOf(at(2026, 10, 2), NOW).grain).toBe("date");
    expect(groupOf(at(2024, 6, 2), NOW).grain).toBe("month");
    expect(stampOf(at(2026, 11, 9, 9), "time")).toMatch(/09.00/);
  });
});

describe("groupRecent", () => {
  it("keeps far-apart dates to one heading each, not one per memory", () => {
    const memories = [
      memory("context/a", at(2026, 11, 9)),
      memory("context/b", at(2026, 6, 4)),
      memory("context/c", at(2026, 6, 20)),
      memory("context/d", at(2024, 1, 1)),
      memory("context/e", at(2024, 9, 9)),
      memory("context/f", at(2021, 4, 4)),
    ];
    const groups = groupRecent(memories, NOW);
    expect(groups.map((g) => [g.key, g.count])).toEqual([
      ["today", 1],
      ["2026-6", 2],
      ["2024", 2],
      ["2021", 1],
    ]);
    // Newest first, inside a group too.
    expect(groups[1].entries.map((e) => (e.kind === "memory" ? e.memory.key : ""))).toEqual(["context/c", "context/b"]);
  });

  it("folds a group's uploads into one entry, placed by its newest file", () => {
    const memories = [
      memory("decisions/a", at(2026, 11, 9, 14)),
      memory("uploads/new.png", at(2026, 11, 9, 13)),
      memory("context/b", at(2026, 11, 9, 12)),
      memory("uploads/old.png", at(2026, 11, 9, 11)),
    ];
    const [today] = groupRecent(memories, NOW);
    expect(today.count).toBe(4);
    expect(today.entries.map((e) => (e.kind === "memory" ? e.memory.key : `files:${e.files.length}`))).toEqual([
      "decisions/a",
      "files:2",
      "context/b",
    ]);
  });
});
