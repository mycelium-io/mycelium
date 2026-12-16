// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The desktop app's downloads list: files saved from a room, and the app's own
 * update (`mycelium-desktop/src-tauri/src/downloads.rs`). The app tells the
 * page what's in it whenever it changes, by setting `__myceliumDownloads` and
 * firing `mycelium:downloads`, the way it says an update is available; the
 * page acts on a row through the app's commands. Outside the app it's empty.
 */

import { useEffect, useState } from "react";
import { appCall, hasAppSettings } from "@/lib/desktop-app";

/** One row, as the app sends it. */
export interface DownloadItem {
  id: number;
  kind: "file" | "image" | "update";
  /** A file's name, or "Mycelium 3.2.4" for an update. */
  name: string;
  state: "active" | "done" | "failed" | "ready";
  received: number;
  total: number | null;
  /** Why it failed, in a few words. */
  error?: string | null;
  canCancel: boolean;
  canRetry: boolean;
}

declare global {
  interface Window {
    __myceliumDownloads?: DownloadItem[];
  }
}

/** What's in the list now; empty outside the app. */
export function useDownloads(): DownloadItem[] {
  const [items, setItems] = useState<DownloadItem[]>(() =>
    typeof window === "undefined" ? [] : (window.__myceliumDownloads ?? []),
  );
  useEffect(() => {
    const onChange = (e: Event) => setItems(((e as CustomEvent).detail as DownloadItem[] | undefined) ?? []);
    window.addEventListener("mycelium:downloads", onChange);
    // A list the app sent before this page listened.
    if (hasAppSettings()) {
      void appCall<DownloadItem[]>("downloads").then(setItems, () => {});
    }
    return () => window.removeEventListener("mycelium:downloads", onChange);
  }, []);
  return items;
}

/** What can be done to a row; each asks the app, which tells the page what changed. */
export const downloadActions = {
  cancel: (id: number) => appCall("download_cancel", { id }),
  retry: (id: number) => appCall("download_retry", { id }),
  reveal: (id: number) => appCall("download_reveal", { id }),
  clear: () => appCall("downloads_clear"),
  restart: () => appCall("restart_to_update"),
};
