// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A wrapper that starts `dev:mock` for the TUI's camera.
 *
 * The camera is `uv run python -m mycelium.tui.shots` in `mycelium-cli`, which
 * shoots the TUI's scenes against any hub you point it at. This boots the mock
 * through shotkit (or uses the one on $PORT with `--keep`), runs the camera
 * there, and renders each SVG to a PNG beside it in `.shotkit/tui/`.
 *
 *   pnpm tui:shots                  # every scene
 *   pnpm tui:shots thread keys      # just these
 *   pnpm tui:shots --keep           # use the dev:mock already on $PORT
 *   pnpm tui:shots --record         # refresh the recording the snapshot tests run on
 */

import { spawnSync } from "node:child_process";
import { mkdir, readdir, readFile, writeFile } from "node:fs/promises";
import { join, resolve } from "node:path";
import { capture, shutdown } from "../../shotkit/src/api.mjs";
import { ensureMockServer, stopMockServer } from "../../shotkit/src/app.mjs";

const CLI_DIR = resolve(import.meta.dirname, "../../mycelium-cli");
const OUT_DIR = resolve(import.meta.dirname, "../../.shotkit/tui");
const RECORDING = join(CLI_DIR, "tests/tui/mock-hub.json");

function log(msg: string): void {
  process.stdout.write(`[tui:shots] ${msg}\n`);
}

function shots(hub: string, args: string[]): void {
  const run = spawnSync("uv", ["run", "python", "-m", "mycelium.tui.shots", "--hub", hub, ...args], {
    cwd: CLI_DIR,
    stdio: "inherit",
  });
  if (run.status !== 0) throw new Error(`mycelium.tui.shots exited ${run.status}`);
}

async function main(): Promise<void> {
  const argv = process.argv.slice(2);
  const keep = argv.includes("--keep");
  const record = argv.includes("--record");
  const scenes = argv.filter((a) => !a.startsWith("--"));

  const hub = keep ? `http://localhost:${process.env.PORT ?? 3000}` : await ensureMockServer({ log });
  log(`driving the TUI against ${hub}`);
  try {
    if (record) {
      shots(hub, ["--record", RECORDING]);
      log(`recorded ${RECORDING}`);
      return;
    }
    await mkdir(OUT_DIR, { recursive: true });
    shots(hub, ["--out", OUT_DIR, ...scenes]);
    const svgs = (await readdir(OUT_DIR)).filter(
      (f) => f.endsWith(".svg") && (scenes.length === 0 || scenes.includes(f.slice(0, -4))),
    );
    for (const svg of svgs) {
      const page = join(OUT_DIR, svg.replace(/\.svg$/, ".html"));
      await writeFile(page, `<!doctype html><body style="margin:0">${await readFile(join(OUT_DIR, svg), "utf8")}</body>`);
      const out = join(OUT_DIR, svg.replace(/\.svg$/, ".png"));
      await capture({ op: "html", file: page, out }, { log });
      log(out);
    }
  } finally {
    await shutdown();
    if (!keep) stopMockServer();
  }
}

main().catch((err) => {
  process.stderr.write(`[tui:shots] failed: ${err?.stack ?? err}\n`);
  process.exit(1);
});
