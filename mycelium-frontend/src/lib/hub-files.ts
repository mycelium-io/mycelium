// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Copy path and Show in Finder for a file the hub keeps: a memory's `.md`, or
 * an upload's stored file. The page names the file (a room and a key, or a
 * room and a hash) and the desktop app works out where it is
 * (`src-tauri/src/hub_files.rs`), only when the hub's files are on this
 * computer and only inside its data folder. The page never sees a path from a
 * hub somewhere else.
 */

import useSWR from "swr";
import { appCall, useHasAppSettings } from "@/lib/desktop-app";

/** A file the hub keeps, as the app is asked about it. */
export type HubFile = { kind: "memory"; room: string; key: string } | { kind: "upload"; room: string; sha256: string };

interface HubFilesAnswer {
  local: boolean;
  /** "Finder", "Explorer" or "File Manager". */
  file_manager: string;
}

/** Whether the actions can run here, and if not, why. */
export interface HubFileActions {
  /** The file manager's name, for "Show in …". */
  fileManager: string;
  /** Why both are disabled; null when they work. */
  unavailable: string | null;
}

export const REMOTE_HINT = "The hub is on another computer, so this file has no path here.";
export const OUTSIDE_APP_HINT = "Only the Mycelium app can find this file on your computer.";

/** The file manager's name, guessed from the browser outside the app. */
function platformFileManager(): string {
  const ua = typeof navigator === "undefined" ? "" : navigator.userAgent;
  if (/Mac/.test(ua)) return "Finder";
  if (/Windows/.test(ua)) return "Explorer";
  return "File Manager";
}

/** What the app says about the hub's files: whether they're on this computer. */
export function useHubFileActions(): HubFileActions {
  const app = useHasAppSettings();
  const { data, error } = useSWR<HubFilesAnswer>(app ? ["app", "hub_files"] : null, () => appCall<HubFilesAnswer>("hub_files"), {
    revalidateOnFocus: true,
  });
  if (!app || error) return { fileManager: platformFileManager(), unavailable: OUTSIDE_APP_HINT };
  if (!data) return { fileManager: platformFileManager(), unavailable: REMOTE_HINT };
  return { fileManager: data.file_manager, unavailable: data.local ? null : REMOTE_HINT };
}

/** An upload's stored file, from the room in its URL (`…/rooms/<room>/uploads/…`). */
export function uploadFile(upload: { url: string; sha256: string }): HubFile | null {
  const room = /\/rooms\/([^/?#]+)\/uploads\//.exec(upload.url)?.[1];
  return room ? { kind: "upload", room: decodeURIComponent(room), sha256: upload.sha256 } : null;
}

/** The file's path on this computer; throws why when there isn't one. */
export function hubFilePath(file: HubFile): Promise<string> {
  return appCall<string>("hub_file_path", { file });
}

/** Show the file in the file manager; throws why when it can't. */
export function revealHubFile(file: HubFile): Promise<void> {
  return appCall<void>("reveal_hub_file", { file });
}
