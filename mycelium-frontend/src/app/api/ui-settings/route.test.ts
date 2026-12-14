// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The UI settings route: reads and writes only [ui] of this machine's
// config.toml, never sends anything else in the file, writes atomically after
// reading the file again, and is absent where no file is configured.

import { mkdtemp, readFile, rm, stat, writeFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { parse } from "smol-toml";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { createSseDecoder } from "@/lib/sse";
import { uiDefaults } from "@/lib/ui-settings";
import { uiSettingsEvents } from "@/lib/ui-settings-file";
import { GET, PATCH } from "./route";

const SECRET = "sk-test-not-a-real-key-0123456789";

const BASE = `[identity]
name = "avery"

[llm]
model = "anthropic/claude-sonnet-4-6"
api_key = "${SECRET}"

[ui]
public_host = "mycelium.example.com"
`;

let home: string;
let file: string;

const patch = (body: unknown) =>
  PATCH(new Request("http://localhost/api/ui-settings", { method: "PATCH", body: JSON.stringify(body) }));
const fileDoc = async () => parse(await readFile(file, "utf8")) as Record<string, Record<string, unknown>>;

beforeEach(async () => {
  home = await mkdtemp(path.join(tmpdir(), "myc-ui-settings-"));
  file = path.join(home, "config.toml");
  vi.stubEnv("MYCELIUM_CONFIG_FILE", file);
});

afterEach(async () => {
  vi.unstubAllEnvs();
  await rm(home, { recursive: true, force: true });
});

describe("GET /api/ui-settings", () => {
  it("is unavailable where no file is configured, and says the defaults", async () => {
    vi.stubEnv("MYCELIUM_CONFIG_FILE", "");
    const body = await (await GET()).json();
    expect(body).toEqual({ available: false, values: uiDefaults() });
  });

  it("reads the defaults when there's no file yet", async () => {
    const body = await (await GET()).json();
    expect(body).toEqual({ available: true, values: uiDefaults() });
  });

  it("returns only the UI settings, never anything else in the file", async () => {
    await writeFile(file, `${BASE}\n[ui.composer]\nauto-pair = false\n`);
    const res = await GET();
    const text = await res.clone().text();
    expect(text).not.toContain(SECRET);
    expect(text).not.toContain("api_key");
    expect(text).not.toContain("public_host");
    const body = (await res.json()) as { values: Record<string, unknown> };
    expect(Object.keys(body.values)).toEqual(Object.keys(uiDefaults()));
    expect(body.values["composer.auto-pair"]).toBe(false);
  });

  it("reads a value its setting refuses as the default", async () => {
    await writeFile(file, `${BASE}\n[ui.general]\nsend = "shift-enter"\nlong-paste = -4\n`);
    const { values } = (await (await GET()).json()) as { values: Record<string, unknown> };
    expect(values["general.send"]).toBe("enter");
    expect(values["general.long-paste"]).toBe(10000);
  });

  it("says a file that won't parse can't be read, without quoting it", async () => {
    await writeFile(file, `[llm]\napi_key = "${SECRET}\n[[[ broken`);
    const res = await GET();
    const text = await res.text();
    expect(text).not.toContain(SECRET);
    expect(JSON.parse(text).values).toEqual(uiDefaults());
  });
});

describe("PATCH /api/ui-settings", () => {
  it("writes the change under [ui] and leaves everything else in the file as it was", async () => {
    await writeFile(file, BASE);
    const res = await patch({ "composer.auto-pair": false, "general.send": "enter" });
    expect(res.status).toBe(200);
    const text = await res.text();
    expect(text).not.toContain(SECRET);
    const doc = await fileDoc();
    expect(doc.llm).toEqual({ model: "anthropic/claude-sonnet-4-6", api_key: SECRET });
    expect(doc.identity).toEqual({ name: "avery" });
    // Only what differs from a default is written.
    expect(doc.ui).toEqual({ public_host: "mycelium.example.com", composer: { "auto-pair": false } });
  });

  it("keeps the file owner-only", async () => {
    await writeFile(file, BASE, { mode: 0o600 });
    await patch({ "code.wrap": false });
    expect((await stat(file)).mode & 0o777).toBe(0o600);
  });

  it("reads the file again before writing, so a change made from the terminal since isn't lost", async () => {
    await writeFile(file, BASE);
    await GET();
    await writeFile(file, `${BASE}\n[ui.general]\ntime-zone = "Europe/Paris"\n`);
    await patch({ "code.wrap": false });
    const doc = await fileDoc();
    expect(doc.ui.general).toEqual({ "time-zone": "Europe/Paris" });
    expect(doc.ui.code).toEqual({ wrap: false });
  });

  it("puts a setting back with a null and removes the emptied table", async () => {
    await writeFile(file, `${BASE}\n[ui.code]\nwrap = false\n`);
    const body = await (await patch({ "code.wrap": null })).json();
    expect(body.values["code.wrap"]).toBe(true);
    expect((await fileDoc()).ui).toEqual({ public_host: "mycelium.example.com" });
  });

  it.each([
    [{ "general.nope": true }, "is not a UI setting"],
    [{ "composer.auto-pair": "yes" }, "on or off"],
    [{ "general.send": "shift-enter" }, "one of enter, mod-enter"],
    [{ "general.long-paste": 2.5 }, "whole number"],
    [{ "keys.overrides": { palette: "mod+k" } }, "list of strings"],
  ])("refuses %j, saying why, and writes nothing", async (change, says) => {
    await writeFile(file, BASE);
    const res = await patch({ "code.wrap": false, ...change });
    expect(res.status).toBe(422);
    expect((await res.json()).detail).toContain(says);
    expect(await readFile(file, "utf8")).toBe(BASE);
  });

  it("won't write over a file it can't parse, and doesn't quote it", async () => {
    const broken = `[llm]\napi_key = "${SECRET}\n[[[ broken`;
    await writeFile(file, broken);
    const res = await patch({ "code.wrap": false });
    expect(res.status).toBe(409);
    expect(await res.text()).not.toContain(SECRET);
    expect(await readFile(file, "utf8")).toBe(broken);
  });

  it("is absent where no file is configured", async () => {
    vi.stubEnv("MYCELIUM_CONFIG_FILE", "");
    expect((await patch({ "code.wrap": false })).status).toBe(404);
  });
});

describe("uiSettingsEvents", () => {
  it("says so at the start and when the file is written, and nothing for another file", async () => {
    const abort = new AbortController();
    const reader = uiSettingsEvents(file, abort.signal).body!.getReader();
    const decode = createSseDecoder();
    const decoder = new TextDecoder();
    let frames = 0;
    void (async () => {
      for (;;) {
        const { done, value } = await reader.read();
        if (done) break;
        frames += decode(decoder.decode(value, { stream: true })).length;
      }
    })().catch(() => {});
    const until = async (n: number) => {
      const end = Date.now() + 3000;
      while (frames < n) {
        if (Date.now() > end) throw new Error("timed out");
        await new Promise((r) => setTimeout(r, 20));
      }
    };
    await until(1);
    await writeFile(path.join(home, "other.txt"), "x");
    await new Promise((r) => setTimeout(r, 300));
    expect(frames).toBe(1);
    await writeFile(file, BASE);
    await until(2);
    abort.abort();
  });
});
