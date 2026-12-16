// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// What a file path and a `file://` URL look like in prose. Pure, with no
// imports, so the link recognizer (`lib/message-links.ts`) can use it from
// anywhere. Showing a path in its folder is `lib/local-paths.ts`.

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
