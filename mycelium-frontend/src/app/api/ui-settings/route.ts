// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// This machine's UI settings: the [ui] section of ~/.mycelium/config.toml,
// the same one `mycelium config set ui.<id>` and the TUI write
// (`lib/ui-settings-file.ts`). Served by the app's own server, never the hub,
// and only when the desktop app runs it for its person and says where the file
// is (MYCELIUM_CONFIG_FILE). Anywhere else there's nothing here, and the app
// keeps the settings this browser has.
//
// GET   → { available, values }: every setting's value, its default filled in.
// PATCH { id: value } → checked against the table, then written; a null puts a
//       setting back to its default. Answers as GET does.
//
// Nothing outside [ui] is ever sent: config.toml also holds keys.
//
// The open app hears that the file changed on its held stream (the
// `ui-settings` feed), not by asking here.

import { NextResponse } from "next/server";
import { uiDefaults } from "@/lib/ui-settings";
import { configFile, readUiValues, SettingRefused, UnreadableConfig, writeUi } from "@/lib/ui-settings-file";

export const dynamic = "force-dynamic";

export async function GET(): Promise<Response> {
  const file = configFile();
  if (!file) return NextResponse.json({ available: false, values: uiDefaults() });
  try {
    return NextResponse.json({ available: true, values: await readUiValues(file) });
  } catch (err) {
    if (err instanceof UnreadableConfig) {
      return NextResponse.json({ available: true, values: uiDefaults(), detail: err.message });
    }
    return NextResponse.json({ detail: "The settings couldn't be read." }, { status: 500 });
  }
}

export async function PATCH(req: Request): Promise<Response> {
  const file = configFile();
  if (!file) return NextResponse.json({ detail: "This app keeps no settings file." }, { status: 404 });
  let changes: unknown;
  try {
    changes = await req.json();
  } catch {
    return NextResponse.json({ detail: "Send { id: value }." }, { status: 422 });
  }
  if (!changes || typeof changes !== "object" || Array.isArray(changes)) {
    return NextResponse.json({ detail: "Send { id: value }." }, { status: 422 });
  }
  try {
    const values = await writeUi(file, changes as Record<string, unknown>);
    return NextResponse.json({ available: true, values });
  } catch (err) {
    if (err instanceof SettingRefused) return NextResponse.json({ detail: err.message }, { status: 422 });
    if (err instanceof UnreadableConfig) return NextResponse.json({ detail: err.message }, { status: 409 });
    return NextResponse.json({ detail: "The settings couldn't be saved." }, { status: 500 });
  }
}
