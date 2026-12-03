// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import type { ViewAsset } from "@/lib/view-page";

/** Where the app serves each library a view page can use: the pinned npm
 *  dependency's browser build, emitted by the bundler as a static file. The
 *  app reads it and inlines it into the page, which itself fetches nothing.
 *  The paths are relative because the packages' `exports` don't list these
 *  builds, so a package path wouldn't resolve. */
function urlOf(asset: ViewAsset): string {
  switch (asset) {
    case "mermaid":
      return new URL("../../node_modules/mermaid/dist/mermaid.min.js", import.meta.url).toString();
    case "d3":
      return new URL("../../node_modules/d3/dist/d3.min.js", import.meta.url).toString();
    case "plot":
      return new URL("../../node_modules/@observablehq/plot/dist/plot.umd.min.js", import.meta.url).toString();
    case "preact":
      return new URL("../../node_modules/htm/preact/standalone.umd.js", import.meta.url).toString();
    case "tailwind":
      return new URL("../../node_modules/@tailwindcss/browser/dist/index.global.js", import.meta.url).toString();
  }
}

const loaded = new Map<ViewAsset, Promise<string>>();

/** A library's source, read once per app session. */
export function loadViewAsset(asset: ViewAsset): Promise<string> {
  let source = loaded.get(asset);
  if (!source) {
    source = fetch(urlOf(asset)).then((res) => {
      if (!res.ok) throw new Error(`couldn't load ${asset} (${res.status})`);
      return res.text();
    });
    source.catch(() => loaded.delete(asset));
    loaded.set(asset, source);
  }
  return source;
}
