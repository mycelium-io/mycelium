// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/** This machine's UI settings, shared by the app and the TUI.
 *
 *  They live in ~/.mycelium/config.toml under [ui] (`composer.auto-pair` is
 *  `auto-pair` under `[ui.composer]`), which the app reaches through its own
 *  server's `/api/ui-settings`, never the hub, and only where the desktop app
 *  runs that server for its person. `mycelium config set ui.<id>` and the TUI
 *  write the same file. The table is a copy of contracts/personal-settings.json
 *  (`ui-settings.contract.test.ts` holds them together).
 *
 *  This file has no Node imports, so the page and the server share it. */

export type UiSettingType = "bool" | "choice" | "text" | "number" | "json";

export interface UiSettingSpec {
  id: string;
  label: string;
  description: string;
  type: UiSettingType;
  choices?: string[];
  min?: number;
  max?: number;
  shape?: "map-of-string-lists";
  default: unknown;
  where: "all" | "app" | "tui";
  group: string;
}

export const TEXT_MAX = 200;
export const JSON_MAX = 65536;

export const UI_SETTINGS: UiSettingSpec[] = [
  {
    id: "general.send",
    label: "Send with",
    description: "Which key sends a message; the other one starts a new line.",
    type: "choice",
    choices: ["enter", "mod-enter"],
    default: "enter",
    where: "all",
    group: "General",
  },
  {
    id: "general.long-paste",
    label: "Attach long pastes",
    description: "A paste longer than this many characters is attached as a text file instead. 0 never does.",
    type: "number",
    min: 0,
    default: 10000,
    where: "all",
    group: "General",
  },
  {
    id: "general.agent-avatars",
    label: "Agent avatars",
    description: "Show agents as their creature or their initials. People always show their initials.",
    type: "choice",
    choices: ["creatures", "initials"],
    default: "creatures",
    where: "app",
    group: "General",
  },
  {
    id: "general.time-zone",
    label: "Time zone",
    description: "The zone days and times are shown in. Empty means this computer's.",
    type: "text",
    default: "",
    where: "all",
    group: "General",
  },
  {
    id: "composer.auto-pair",
    label: "Close brackets and quotes",
    description: "Typing an opening bracket, quote or tag adds its closing one, with the cursor in between.",
    type: "bool",
    default: true,
    where: "all",
    group: "Composer",
  },
  {
    id: "code.wrap",
    label: "Wrap code",
    description: "Code blocks wrap long lines instead of scrolling sideways. Each block also has a button to flip it.",
    type: "bool",
    default: true,
    where: "all",
    group: "Appearance",
  },
  {
    id: "keys.overrides",
    label: "Keyboard shortcuts",
    description: "The app's shortcuts changed from their defaults, by action id. The TUI's keys are its own.",
    type: "json",
    shape: "map-of-string-lists",
    default: {},
    where: "app",
    group: "Keyboard",
  },
  {
    id: "notifications.scope",
    label: "Notify me about",
    description: "Only what needs you, or everything in your rooms.",
    type: "choice",
    choices: ["needs-me", "everything"],
    default: "needs-me",
    where: "app",
    group: "Notifications",
  },
  {
    id: "notifications.sound",
    label: "Play a sound",
    description: "Ring when a notification arrives.",
    type: "bool",
    default: true,
    where: "app",
    group: "Notifications",
  },
  {
    id: "notifications.desktop",
    label: "Desktop notifications",
    description: "Show notifications from the operating system.",
    type: "bool",
    default: false,
    where: "app",
    group: "Notifications",
  },
];

const BY_ID = new Map(UI_SETTINGS.map((s) => [s.id, s]));

export function uiSettingSpec(id: string): UiSettingSpec | undefined {
  return BY_ID.get(id);
}

/** Every setting's default, by id. */
export function uiDefaults(): Record<string, unknown> {
  return Object.fromEntries(UI_SETTINGS.map((s) => [s.id, s.default]));
}

/** What a setting takes, in words. */
export function takes(spec: UiSettingSpec): string {
  switch (spec.type) {
    case "bool":
      return "on or off";
    case "choice":
      return `one of ${(spec.choices ?? []).join(", ")}`;
    case "text":
      return `text of at most ${TEXT_MAX} characters`;
    case "number": {
      const { min, max } = spec;
      if (min !== undefined && max !== undefined) return `a whole number from ${min} to ${max}`;
      if (min !== undefined) return `a whole number of at least ${min}`;
      if (max !== undefined) return `a whole number of at most ${max}`;
      return "a whole number";
    }
    default:
      return "JSON: an object mapping each name to a list of strings";
  }
}

/** Whether `value` is one `spec` takes. */
export function fits(spec: UiSettingSpec, value: unknown): boolean {
  switch (spec.type) {
    case "bool":
      return typeof value === "boolean";
    case "choice":
      return typeof value === "string" && (spec.choices ?? []).includes(value);
    case "text":
      return typeof value === "string" && value.length <= TEXT_MAX;
    case "number":
      return (
        typeof value === "number" &&
        Number.isInteger(value) &&
        (spec.min === undefined || value >= spec.min) &&
        (spec.max === undefined || value <= spec.max)
      );
    default:
      return (
        !!value &&
        typeof value === "object" &&
        !Array.isArray(value) &&
        Object.values(value).every((v) => Array.isArray(v) && v.every((s) => typeof s === "string")) &&
        JSON.stringify(value).length <= JSON_MAX
      );
  }
}

/** Why `value` can't be saved for `id`, or null when it can. Says what the
 *  setting takes, never what was sent beyond a short quote of it. */
export function refusal(id: string, value: unknown): string | null {
  const spec = BY_ID.get(id);
  if (!spec) return `${id} is not a UI setting.`;
  if (fits(spec, value)) return null;
  let shown = JSON.stringify(value) ?? String(value);
  if (shown.length > 80) shown = `${shown.slice(0, 77)}...`;
  return `ui.${id} takes ${takes(spec)}, not ${shown}`;
}

/** The [ui] table split into one setting's table and key: `composer.auto-pair`
 *  is `auto-pair` under `[ui.composer]`. */
export function tableOf(id: string): [string, string] {
  const at = id.indexOf(".");
  return [id.slice(0, at), id.slice(at + 1)];
}

/** Every setting's value from a parsed [ui] table: the stored one where the
 *  setting takes it, else its default. Reads nothing outside the table's
 *  settings, so whatever else [ui] holds never leaves this function. */
export function valuesFrom(ui: unknown): Record<string, unknown> {
  const out: Record<string, unknown> = {};
  const tables = ui && typeof ui === "object" ? (ui as Record<string, unknown>) : {};
  for (const spec of UI_SETTINGS) {
    const [table, key] = tableOf(spec.id);
    const own = tables[table];
    const stored = own && typeof own === "object" ? (own as Record<string, unknown>)[key] : undefined;
    out[spec.id] = stored !== undefined && fits(spec, stored) ? stored : spec.default;
  }
  return out;
}

export interface UiSettingsRead {
  /** False when this server keeps no settings file (a UI serving many people):
   *  the app keeps its browser copy then. */
  available: boolean;
  values: Record<string, unknown>;
}

/** GET /api/ui-settings. A server that can't be reached reads as unavailable. */
export async function fetchUiSettings(): Promise<UiSettingsRead> {
  try {
    const res = await fetch("/api/ui-settings", { cache: "no-store" });
    if (!res.ok) return { available: false, values: uiDefaults() };
    return (await res.json()) as UiSettingsRead;
  } catch {
    return { available: false, values: uiDefaults() };
  }
}

/** PATCH /api/ui-settings: `{id: value}`, a null putting one back to its
 *  default. Throws with the server's reason when it refuses. */
export async function saveUiSettings(changes: Record<string, unknown>): Promise<UiSettingsRead> {
  const res = await fetch("/api/ui-settings", {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(changes),
  });
  const body = (await res.json().catch(() => ({}))) as UiSettingsRead & { detail?: string };
  if (!res.ok) throw new Error(body.detail ?? `The settings weren't saved (${res.status}).`);
  return body;
}
