// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import type { ViewAsset } from "@/lib/view-page";

/** Where the app serves each library a view page can use: the pinned npm
 *  dependency's browser build, emitted by the bundler as a static file. The
 *  app reads it and inlines it into the page, which itself fetches nothing.
 *  The paths are relative because the packages' `exports` don't list these
 *  builds, so a package path wouldn't resolve. */
export function urlOf(asset: ViewAsset): string {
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
    case "vega":
      return new URL("../../node_modules/vega/build/vega.min.js", import.meta.url).toString();
    case "vega-lite":
      return new URL("../../node_modules/vega-lite/build/vega-lite.min.js", import.meta.url).toString();
    case "vega-embed":
      return new URL("../../node_modules/vega-embed/build/vega-embed.min.js", import.meta.url).toString();
    case "vega-interpreter":
      return new URL("../../node_modules/vega-interpreter/build/vega-interpreter.js", import.meta.url).toString();
    case "cytoscape":
      return new URL("../../node_modules/cytoscape/dist/cytoscape.min.js", import.meta.url).toString();
    case "lucide":
      return new URL("../../node_modules/lucide/dist/umd/lucide.min.js", import.meta.url).toString();
    case "katex":
      return new URL("../../node_modules/katex/dist/katex.min.js", import.meta.url).toString();
    case "marked":
      return new URL("../../node_modules/marked/lib/marked.umd.js", import.meta.url).toString();
    case "prism":
      return new URL("../../node_modules/prismjs/prism.js", import.meta.url).toString();
    case "prism-python":
      return new URL("../../node_modules/prismjs/components/prism-python.min.js", import.meta.url).toString();
    case "prism-bash":
      return new URL("../../node_modules/prismjs/components/prism-bash.min.js", import.meta.url).toString();
    case "prism-json":
      return new URL("../../node_modules/prismjs/components/prism-json.min.js", import.meta.url).toString();
    case "prism-typescript":
      return new URL("../../node_modules/prismjs/components/prism-typescript.min.js", import.meta.url).toString();
    case "prism-yaml":
      return new URL("../../node_modules/prismjs/components/prism-yaml.min.js", import.meta.url).toString();
    case "prism-diff":
      return new URL("../../node_modules/prismjs/components/prism-diff.min.js", import.meta.url).toString();
    case "prism-sql":
      return new URL("../../node_modules/prismjs/components/prism-sql.min.js", import.meta.url).toString();
    case "papaparse":
      return new URL("../../node_modules/papaparse/papaparse.min.js", import.meta.url).toString();
    case "date-fns":
      return new URL("../../node_modules/date-fns/cdn.min.js", import.meta.url).toString();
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
