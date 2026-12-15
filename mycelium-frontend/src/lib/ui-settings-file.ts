// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * This machine's UI settings file, on the app's own server: the [ui] section
 * of ~/.mycelium/config.toml (`lib/ui-settings.ts` has the table). Only where
 * the desktop app runs this server for its person and says where the file is
 * (MYCELIUM_CONFIG_FILE); anywhere else there is no file and the app keeps its
 * browser copy.
 *
 * config.toml also holds keys and sign-in settings. Nothing outside [ui] is
 * ever returned, logged or quoted in an error from here: reads go through
 * `valuesFrom`, which picks each setting by id, and a file that won't parse is
 * reported without its text.
 */

import { watch, type FSWatcher } from "node:fs";
import { promises as fs } from "node:fs";
import path from "node:path";
import { parse, stringify } from "smol-toml";
import { refusal, tableOf, uiSettingSpec, valuesFrom } from "@/lib/ui-settings";

export function configFile(): string | null {
  const file = process.env.MYCELIUM_CONFIG_FILE?.trim();
  return file ? path.resolve(file) : null;
}

/** The file can't be read as TOML, or its [ui] isn't a table. Carries no text
 *  from the file. */
export class UnreadableConfig extends Error {
  constructor() {
    super("config.toml can't be read as TOML, so the settings weren't changed. Fix the file, or run `mycelium config ui`.");
  }
}

/** A change the table refuses. */
export class SettingRefused extends Error {}

type Table = Record<string, unknown>;

const isTable = (v: unknown): v is Table => !!v && typeof v === "object" && !Array.isArray(v) && !(v instanceof Date);

async function readDoc(file: string): Promise<Table> {
  let text: string;
  try {
    text = await fs.readFile(file, "utf8");
  } catch (err) {
    if ((err as NodeJS.ErrnoException).code === "ENOENT") return {};
    throw new UnreadableConfig();
  }
  try {
    return parse(text) as Table;
  } catch {
    throw new UnreadableConfig();
  }
}

/** Every UI setting's value, its default where the file says nothing valid. */
export async function readUiValues(file: string): Promise<Record<string, unknown>> {
  const doc = await readDoc(file);
  return valuesFrom(doc.ui);
}

/**
 * Apply `changes` (`{id: value}`, a null putting a setting back to its
 * default), checked whole before anything is written. The file is read again
 * just before the write, so a `mycelium config set` made since the page last
 * read it is kept, and replaced in one rename, so no reader sees half a file.
 * Only what differs from a default is written; an emptied table is removed.
 */
export async function writeUi(file: string, changes: Record<string, unknown>): Promise<Record<string, unknown>> {
  for (const [id, value] of Object.entries(changes)) {
    const why = value === null ? (uiSettingSpec(id) ? null : refusal(id, value)) : refusal(id, value);
    if (why) throw new SettingRefused(why);
  }
  const doc = await readDoc(file);
  if (doc.ui !== undefined && !isTable(doc.ui)) throw new UnreadableConfig();
  const ui: Table = isTable(doc.ui) ? doc.ui : {};
  for (const [id, value] of Object.entries(changes)) {
    const [table, key] = tableOf(id);
    if (ui[table] !== undefined && !isTable(ui[table])) throw new UnreadableConfig();
    const own: Table = isTable(ui[table]) ? { ...ui[table] } : {};
    const spec = uiSettingSpec(id)!;
    if (value === null || JSON.stringify(value) === JSON.stringify(spec.default)) delete own[key];
    else own[key] = value;
    if (Object.keys(own).length) ui[table] = own;
    else delete ui[table];
  }
  if (Object.keys(ui).length) doc.ui = ui;
  else delete doc.ui;

  await fs.mkdir(path.dirname(file), { recursive: true });
  const tmp = path.join(path.dirname(file), `.config.${process.pid}.${Date.now()}.toml`);
  try {
    // Owner-only, like the CLI writes it: the file holds keys.
    await fs.writeFile(tmp, `${stringify(doc)}\n`, { mode: 0o600 });
    await fs.rename(tmp, file);
  } catch (err) {
    await fs.rm(tmp, { force: true });
    throw err;
  }
  return valuesFrom(doc.ui);
}

/** One write is often several file events (a temp file, then a rename). */
const SETTLE_MS = 100;
const CHANGED = "data: {}\n\n";

/**
 * A stream of server-sent events, one each time config.toml is written,
 * whoever wrote it (the CLI, the TUI, this server), and one at the start, so a
 * feed that (re)opens reads the settings once. It carries nothing from the
 * file; the app reads the settings from GET /api/ui-settings. Ends when
 * `signal` aborts.
 */
export function uiSettingsEvents(file: string, signal: AbortSignal): Response {
  const dir = path.dirname(file);
  const name = path.basename(file);
  const encoder = new TextEncoder();
  let stop = () => {};

  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      let settle: ReturnType<typeof setTimeout> | undefined;
      let watcher: FSWatcher | null = null;
      const send = () => {
        try {
          controller.enqueue(encoder.encode(CHANGED));
        } catch {
          stop();
        }
      };
      try {
        // Watched through its folder: the file is replaced by a rename, which
        // would end a watch on the file itself.
        watcher = watch(dir, (_event, changed) => {
          const file = changed?.toString();
          if (file && file !== name) return;
          clearTimeout(settle);
          settle = setTimeout(send, SETTLE_MS);
        });
        watcher.on("error", () => stop());
      } catch {
        // Nothing to watch it by: the app still reads the settings when it opens.
      }
      stop = () => {
        clearTimeout(settle);
        watcher?.close();
        watcher = null;
        try {
          controller.close();
        } catch {
          // Already closed.
        }
      };
      if (signal.aborted) stop();
      else signal.addEventListener("abort", () => stop(), { once: true });
      send();
    },
    cancel() {
      stop();
    },
  });

  return new Response(body, { headers: { "Content-Type": "text/event-stream" } });
}
