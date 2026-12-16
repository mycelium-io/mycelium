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
import type { Links } from "@/lib/ref-shape";

// What a `scheme:id` looks like and where it opens is `lib/ref-shape.ts`,
// kept free of the app so the link recognizer can use it anywhere.
export { linkHref, linkTokenSource, type Links } from "@/lib/ref-shape";

interface LinksEvent {
  links: Record<string, string>;
  problems: string[];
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
