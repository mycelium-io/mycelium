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

/**
 * A path as prose writes one: at least two parts joined by `/`, standing
 * alone (not inside a URL, a word or a mention), and either rooted (`/`,
 * `~/`, `./`, `../`) or ending in a file's extension, so `and/or` and `1/2`
 * stay words. An extension has a letter in it, so a version's `.2` in
 * `releases/v3.2.2` isn't one. Its last character is a letter or digit, so a
 * sentence's full stop isn't taken with it.
 */
export const PATH_SOURCE = String.raw`(?<![\w@/:.~\\-])(?:~\/|\.{1,2}\/|\/)?(?:[\w.+-]+\/)+[\w.+-]*[\w]`;

/** A `file://` URL, as a token in prose: up to whitespace or closing
 *  punctuation, and not ending in a sentence's full stop or comma. */
export const FILE_URL_SOURCE = String.raw`file:\/\/[^\s)\]>"'\x60]*[^\s)\]>"'\x60.,;:!?]`;

const PATH = new RegExp(`^${PATH_SOURCE}$`);
const ROOTED = /^(?:~\/|\.{1,2}\/|\/)/;
const EXTENSION = /\.(?=[0-9]*[A-Za-z])[A-Za-z0-9]{1,10}$/;

/** Whether `text`, whole, is a path a message could mean. */
export function isPath(text: string): boolean {
  return PATH.test(text) && (ROOTED.test(text) || EXTENSION.test(text));
}

/** The path a `file://` URL names on this computer (`file:///a/b` or
 *  `file://localhost/a/b`), decoded; null for another host or a bad URL. */
export function fileUrlPath(url: string): string | null {
  const m = /^file:\/\/(localhost)?(\/[^?#]*)$/i.exec(url);
  if (!m) return null;
  try {
    return decodeURIComponent(m[2]);
  } catch {
    return null;
  }
}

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
