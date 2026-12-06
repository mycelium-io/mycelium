// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

/**
 * The person's own links: `[links]` in this computer's `~/.mycelium/config.toml`,
 * read by the desktop app (`mycelium/desktop/links.py`). Each entry is a scheme
 * and the address a `scheme:id` in a message opens, with `{id}` where the id
 * goes. Nothing here comes from a room or the hub, and no scheme is known by
 * name: a scheme with no entry is plain text.
 */

import useSWR from "swr";
import { appCall, useHasAppSettings } from "@/lib/desktop-app";

/** Scheme to address, each address http or https with `{id}` in it. */
export type Links = Readonly<Record<string, string>>;

interface LinksEvent {
  links: Record<string, string>;
  problems: string[];
}

// An id: letters, digits and `_`, with `.`, `-` and `~` inside but never at its
// end, so the full stop after it in a sentence is left out. A `@version` may
// follow. Nothing may come right before the scheme that would make it part of
// a longer word, a path, an address or another token.
const ID = String.raw`[A-Za-z0-9_](?:[A-Za-z0-9_.~-]*[A-Za-z0-9_])?`;
const VERSION = String.raw`@[A-Za-z0-9_](?:[A-Za-z0-9_.-]*[A-Za-z0-9_])?`;
const SCHEME = /^[a-z][a-z0-9-]{0,31}$/;

/** The token source for these links, to sit inside a larger pattern's
 *  alternation; null when there are none. Longer schemes come first, so one
 *  that starts another is never matched short. */
export function linkTokenSource(links: Links | null): string | null {
  const schemes = Object.keys(links ?? {})
    .filter((s) => SCHEME.test(s))
    .sort((a, b) => b.length - a.length);
  if (schemes.length === 0) return null;
  return String.raw`(?<![\w\-/#.:@~!])(?:${schemes.join("|")}):${ID}(?:${VERSION})?(?![\w/@])`;
}

/** Where a token opens, or null when it isn't one of these links. The whole
 *  id, any `@version` included, is URL-encoded into `{id}`. */
export function linkHref(links: Links | null, token: string): string | null {
  const colon = token.indexOf(":");
  if (colon < 1 || !links) return null;
  const scheme = token.slice(0, colon);
  const address = Object.prototype.hasOwnProperty.call(links, scheme) ? links[scheme] : undefined;
  if (!address) return null;
  const href = address.split("{id}").join(encodeURIComponent(token.slice(colon + 1)));
  try {
    const url = new URL(href);
    return url.protocol === "http:" || url.protocol === "https:" ? href : null;
  } catch {
    return null;
  }
}

/** The links the desktop app last read; null outside the app and until it has said. */
export function useLinks(): Links | null {
  const app = useHasAppSettings();
  const { data } = useSWR<LinksEvent | null>(app ? ["app", "links"] : null, () => appCall<LinksEvent | null>("links"), {
    refreshInterval: 10_000,
    revalidateOnFocus: true,
  });
  return data?.links ?? null;
}
