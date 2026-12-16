// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/** How large a request body can be, from `contracts/uploads.json`
 *  (`upload-limit.contract.test.ts` holds them together).
 *
 *  This file imports nothing, so next.config.ts, the proxy and the page all
 *  read it. */

/** The largest file a room takes: the hub's default `UPLOADS_MAX_BYTES`. */
export const UPLOAD_MAX_BYTES = 100 * 1024 * 1024;

/** Room for the form around a file (its field names, `created_by`). */
export const BODY_HEADROOM_BYTES = 1024 * 1024;

/** The largest request body this server passes to the hub. Next.js would
 *  otherwise cut a body at 10 MB and hand the hub half an upload. */
export const API_BODY_MAX_BYTES = UPLOAD_MAX_BYTES + BODY_HEADROOM_BYTES;

/** A size as a person reads it: 640 B, 9.5 KB, 18 MB. */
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

/** Why a file can't be sent, or null when it can. `limit` is the hub's, when
 *  the app knows it; never past what this server passes on. */
export function tooLarge(name: string, size: number, limit = UPLOAD_MAX_BYTES): string | null {
  const most = Math.min(limit > 0 ? limit : UPLOAD_MAX_BYTES, UPLOAD_MAX_BYTES);
  if (size <= most) return null;
  return `${name} is ${formatBytes(size)}, and the most a room takes is ${formatBytes(most)}.`;
}
