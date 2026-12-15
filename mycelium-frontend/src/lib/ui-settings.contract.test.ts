// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Contract drift guard for the UI settings (frontend side). The CLI and the
// TUI read the same [ui] section of config.toml against
// contracts/personal-settings.json; this copy must say the same, or a value
// one writes would read as a default in another.

import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";
import { JSON_MAX, refusal, TEXT_MAX, UI_SETTINGS, valuesFrom } from "@/lib/ui-settings";

const contract = JSON.parse(
  readFileSync(path.resolve(__dirname, "../../../contracts/personal-settings.json"), "utf-8"),
) as { settings: unknown[]; text_max: number; json_max: number };

describe("UI settings contract", () => {
  it("is the contract's table, entry for entry", () => {
    expect(UI_SETTINGS).toEqual(contract.settings);
    expect(TEXT_MAX).toBe(contract.text_max);
    expect(JSON_MAX).toBe(contract.json_max);
  });

  it("takes every default it gives", () => {
    for (const s of UI_SETTINGS) expect(refusal(s.id, s.default)).toBeNull();
  });
});

describe("valuesFrom", () => {
  it("reads each setting from its table and nothing else", () => {
    const values = valuesFrom({ composer: { "auto-pair": false }, public_host: "x", other: { a: 1 } });
    expect(values["composer.auto-pair"]).toBe(false);
    expect(Object.keys(values)).toEqual(UI_SETTINGS.map((s) => s.id));
  });
});
