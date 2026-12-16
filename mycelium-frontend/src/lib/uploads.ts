// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import type { Upload, UploadKind } from "@/lib/api";
import { findLinks, wikilinkParts } from "@/lib/message-links";
import { signedMediaUrl } from "@/lib/ui-token";

/** The memory namespace uploads live in; `[[uploads/<name>]]` links one. */
export const UPLOADS_PREFIX = "uploads/";

export function isUploadKey(key: string): boolean {
  return key.startsWith(UPLOADS_PREFIX);
}

/** The `[[uploads/…]]` links in a message, in order, each once, with the
 *  embed form `![[uploads/…]]` too: agents write that one for a picture, and
 *  it means the same file. A code span or block is prose about the syntax, so
 *  links inside one don't count. */
export function uploadKeysIn(text: string): string[] {
  const prose = text.replace(/```[\s\S]*?```/g, "").replace(/`[^`\n]*`/g, "");
  const keys: string[] = [];
  // The links the chat draws (`lib/message-links.ts`), so a file is listed
  // under a message exactly when its link is drawn in it.
  for (const span of findLinks(prose)) {
    if (span.kind !== "wikilink") continue;
    const { key } = wikilinkParts(span.text);
    if (key.startsWith("uploads/") && !keys.includes(key)) keys.push(key);
  }
  return keys;
}

/** A message's prose without the trailing line of upload links the composer
 *  adds, for drawing above the files themselves. The text sent keeps them (an
 *  agent reads the links); a link written mid-sentence is left where it is. */
export function withoutTrailingUploadLinks(text: string): string {
  return text.replace(/(?:^|\n)(?:[ \t]*!?\[\[uploads\/[^\]\n]+\]\][ \t]*)+\s*$/, "").trimEnd();
}

/** The link to put in a message for an upload. */
export function uploadLink(upload: Pick<Upload, "key">): string {
  return `[[${upload.key}]]`;
}

export function extensionOf(filename: string): string {
  const dot = filename.lastIndexOf(".");
  return dot > 0 || (dot === 0 && filename.length > 1) ? filename.slice(dot + 1).toLowerCase() : "";
}

/** By default, a paste longer than this attaches as a text file rather than
 *  filling the composer: a log or a settings page reads better as a file, and
 *  an agent reads it whole with `mycelium memory get uploads/<name>`. Each
 *  person can change it (`general.long-paste`). */
export const LONG_PASTE_CHARS = 10_000;

/** The limits Settings offers, in characters; 0 is "never". */
export const LONG_PASTE_CHOICES = [2_000, 5_000, 10_000, 50_000, 0] as const;

/** The file a long paste attaches as, named for when it was pasted:
 *  `pasted-text-1042.txt`, with seconds added only when two land in a minute. */
export function pastedTextFile(text: string, at: Date, taken: readonly string[] = []): File {
  const pad = (n: number) => String(n).padStart(2, "0");
  let name = `pasted-text-${pad(at.getHours())}${pad(at.getMinutes())}.txt`;
  if (taken.includes(name)) name = name.replace(".txt", `${pad(at.getSeconds())}.txt`);
  return new File([text], name, { type: "text/plain" });
}

/** Why the hub would refuse this file, said before sending it, or null when
 *  it should take it. The hub checks again: this only saves a round trip. */
export function refusalFor(
  file: Pick<File, "name" | "size">,
  accepted: readonly string[],
  maxBytes: number,
): string | null {
  const ext = extensionOf(file.name);
  if (accepted.length && !accepted.includes(ext)) {
    return ext ? `.${ext} files can't be uploaded` : "Files without an extension can't be uploaded";
  }
  if (maxBytes && file.size > maxBytes) return `Larger than ${formatBytes(maxBytes)}`;
  if (file.size === 0) return "This file is empty";
  return null;
}

/** The `accept` attribute for a file picker, from the hub's list. */
export function acceptAttribute(accepted: readonly string[]): string | undefined {
  return accepted.length ? accepted.map((ext) => `.${ext}`).join(",") : undefined;
}

export function formatBytes(size: number): string {
  if (size < 1024) return `${size} B`;
  const units = ["KB", "MB", "GB"];
  let value = size / 1024;
  let unit = 0;
  while (value >= 1024 && unit < units.length - 1) {
    value /= 1024;
    unit += 1;
  }
  return `${value < 10 ? value.toFixed(1) : Math.round(value)} ${units[unit]}`;
}

/** How a text upload is drawn: rendered Markdown, a table, or source. */
export type TextView = "markdown" | "table" | "source";

export function textViewFor(filename: string): TextView {
  const ext = extensionOf(filename);
  if (ext === "md" || ext === "markdown") return "markdown";
  if (ext === "csv" || ext === "tsv") return "table";
  return "source";
}

/** A CSV or TSV file as rows, quotes honoured. Enough for a preview; capped so
 *  a large file can't stall the page. */
export function parseDelimited(text: string, delimiter: string, maxRows = 500): string[][] {
  const rows: string[][] = [];
  let row: string[] = [];
  let cell = "";
  let quoted = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i];
    if (quoted) {
      if (ch === '"' && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else if (ch === '"') quoted = false;
      else cell += ch;
      continue;
    }
    if (ch === '"' && cell === "") quoted = true;
    else if (ch === delimiter) {
      row.push(cell);
      cell = "";
    } else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(cell);
      rows.push(row);
      row = [];
      cell = "";
      if (rows.length >= maxRows) return rows;
    } else cell += ch;
  }
  if (cell !== "" || row.length) {
    row.push(cell);
    rows.push(row);
  }
  return rows;
}

/** What a file of `kind` is called; "File" for a kind this app doesn't know. */
export function kindLabel(kind: string): string {
  const labels: Record<UploadKind, string> = {
    image: "Image",
    pdf: "PDF",
    text: "Text",
    audio: "Audio",
    video: "Video",
    archive: "ZIP archive",
    document: "Word document",
    model: "3D model",
  };
  return labels[kind as UploadKind] ?? "File";
}

export function downloadUrl(upload: Pick<Upload, "url">): string {
  return signedMediaUrl(`${upload.url}?download=1`);
}

/** An upload's bytes (or its thumbnail) for an `<img>`, `<audio>` or `<video>`,
 *  which can't send a header: in the desktop app it carries a short-lived
 *  signature for that one file, never the launch's token (`lib/ui-token.ts`). */
export function mediaUrl(url: string): string;
export function mediaUrl(url: string | null | undefined): string | null | undefined;
export function mediaUrl(url: string | null | undefined): string | null | undefined {
  return signedMediaUrl(url);
}
