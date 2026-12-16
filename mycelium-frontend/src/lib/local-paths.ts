// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * A file path in a message, shown in the file manager from the desktop app.
 *
 * Agents name what they made by path ("it's at build/gallery/index.html"),
 * usually relative to the folder they run in. In the app, such a path is a
 * link that shows the file in its folder: a relative one only when its sender
 * is an agent on this computer, whose folder the machine report gives, and an
 * absolute or `~/` one as written. The app only ever shows it, never opens
 * it (`reveal_path` in `src-tauri/src/lib.rs`), since anyone in the room can
 * write a path. In a browser, paths stay text.
 */

import { useMemo } from "react";
import useSWR from "swr";
import { fetchRunners } from "@/lib/api";
import { appCall, useHasAppSettings } from "@/lib/desktop-app";
import { RUNNERS_KEY } from "@/lib/runners";

// What a path looks like in prose is `lib/path-shape.ts`, kept free of the
// app so the link recognizer can use it anywhere.
export { FILE_URL_SOURCE, PATH_SOURCE, fileUrlPath, isPath } from "@/lib/path-shape";

/** The path to show: absolute or `~/` as written, a relative one inside
 *  `folder`; null for a relative path with no folder to read it in. */
export function resolvePath(path: string, folder: string | null): string | null {
  if (path.startsWith("/") || path.startsWith("~/")) return path;
  if (!folder) return null;
  const parts = folder.replace(/\/+$/, "").split("/");
  for (const part of path.split("/")) {
    if (part === "..") parts.pop();
    else if (part !== "." && part !== "") parts.push(part);
  }
  return parts.join("/") || "/";
}

/** Show a path in the file manager; throws why when it can't. */
export function revealPath(path: string): Promise<void> {
  return appCall<void>("reveal_path", { path });
}

/** Turns a path in a message into the one to show, or null where it stays text. */
export type PathResolver = (path: string) => string | null;

/**
 * How paths in a message from `sender` in `room` resolve: null outside the
 * desktop app, where they stay text. A relative path resolves in the sender's
 * folder when the sender is an agent on this computer.
 */
export function useLocalPaths(room: string | undefined, sender: string | undefined): PathResolver | null {
  const app = useHasAppSettings();
  const { data: here } = useSWR(app ? ["app", "this_machine"] : null, () => appCall<string | null>("this_machine"), {
    revalidateOnFocus: false,
  });
  // The machine list every machine view reads, shared by key; only this
  // machine's own report is used.
  const { data: runners } = useSWR(app && here && sender && room ? RUNNERS_KEY : null, () => fetchRunners());
  const folder = useMemo(() => {
    if (!here || !sender || !room) return null;
    const machine = runners?.find((r) => r.id === here)?.machine;
    const same = (a: string, b: string) => a.toLowerCase() === b.toLowerCase();
    const agent = machine?.workspaces
      .flatMap((w) => w.agents)
      .find((a) => same(a.handle, sender) && same(a.room, room) && a.folder);
    return agent?.folder ?? null;
  }, [runners, here, sender, room]);
  return useMemo(() => (app ? (path: string) => resolvePath(path, folder) : null), [app, folder]);
}
