// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * Message ids for the fixtures.
 *
 * The hub's message ids are UUIDs (`MessageRead.id` in `openapi.json`), and a
 * typed client, the CLI's generated one that the TUI reads with, refuses
 * anything else. The fixtures stay readable all the same: each names its
 * message (`"long2"`, `` `sent-${n}` ``) and `mockId` turns the name into a
 * fixed UUID, version 5 under a namespace of the mocks' own, so the same name
 * is the same id on every run and in every test.
 *
 * `openapi-contract.test.ts` checks that the served ids parse, and
 * `ids.test.ts` that every room's and every stream's are UUIDs, and unique.
 */

import { createHash } from "node:crypto";

/** The namespace the mock's names are hashed under (a random v4, fixed here). */
const NAMESPACE = "3b1f6e2a-9c4d-4f7e-8a21-6d5c0e9b7f13";

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Whether `id` is a UUID, as the hub's message ids are. */
export function isUuid(id: string): boolean {
  return UUID.test(id);
}

/** The fixed UUID for a fixture's readable `name`. A UUID passes through as it is. */
export function mockId(name: string): string {
  if (isUuid(name)) return name;
  const hash = createHash("sha1")
    .update(Buffer.from(NAMESPACE.replace(/-/g, ""), "hex"))
    .update(name, "utf8")
    .digest();
  hash[6] = (hash[6] & 0x0f) | 0x50; // version 5
  hash[8] = (hash[8] & 0x3f) | 0x80; // RFC 4122 variant
  const hex = hash.subarray(0, 16).toString("hex");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}
