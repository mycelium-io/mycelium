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
  /** Whether both can run now. */
  ready: boolean;
  /** Why they can't; null when they can, and while the app hasn't answered yet. */
  unavailable: string | null;
}

/** The app reports no data folder for this hub: it runs on another computer, or
 *  here with its files in a folder the app can't confirm. */
export const NOT_HERE_HINT = "This hub's files aren't on this computer, so there's no path to show.";
/** The page is in a browser, not the desktop app. */
export const OUTSIDE_APP_HINT = "Open this in the desktop app to find its file.";
/** The app was asked and didn't answer. */
export const NO_ANSWER_HINT = "The app couldn't say where this hub's files are.";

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
  const guess = platformFileManager();
  if (!app) return { fileManager: guess, ready: false, unavailable: OUTSIDE_APP_HINT };
  if (error) return { fileManager: guess, ready: false, unavailable: NO_ANSWER_HINT };
  // Disabled with nothing said until the app answers, rather than a guess.
  if (!data) return { fileManager: guess, ready: false, unavailable: null };
  return { fileManager: data.file_manager, ready: data.local, unavailable: data.local ? null : NOT_HERE_HINT };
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
