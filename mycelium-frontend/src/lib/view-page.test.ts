// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { afterEach, describe, expect, it, vi } from "vitest";
import {
  FRAME_MAX,
  PAGE_NARROW,
  PAGE_WIDE,
  helperSource,
  prismSetup,
  VIEW_CSP,
  VIEW_SANDBOX,
  assetsFor,
  buildMermaidDocument,
  buildMermaidRendererDocument,
  buildViewDocument,
  classicVegaInterpreter,
  DIAGRAM_CAP,
  DIAGRAM_MIN_SCALE,
  frameHeight,
  readDiagramMessage,
  readRendererMessage,
  readViewMessage,
  viewOf,
  type ViewTheme,
} from "./view-page";

const THEME: ViewTheme = {
  mode: "dark",
  colors: { bg: "#000", text: "#fff", accent: "#5cc7d2" },
  fonts: { sans: "system-ui", mono: "monospace" },
};

const BODY = "A chart of open tasks.\n\n```html\n<div id=\"chart\"></div>\n```\n";

describe("viewOf", () => {
  it("reads a view: html memory's page, description and libraries", () => {
    const spec = viewOf({ view: "html", uses: ["plot", "mermaid"] }, BODY);
    expect(spec).toEqual({
      html: '<div id="chart"></div>',
      description: "A chart of open tasks.",
      uses: ["plot", "mermaid"],
      unknown: [],
    });
  });

  it("takes uses as the comma-separated text `-m uses=a,b` writes", () => {
    expect(viewOf({ view: "html", uses: "preact, tailwind" }, BODY)?.uses).toEqual(["preact", "tailwind"]);
  });

  it("names the libraries the app doesn't have, and loads none of them", () => {
    const spec = viewOf({ view: "html", uses: "plot,three" }, BODY);
    expect(spec?.uses).toEqual(["plot"]);
    expect(spec?.unknown).toEqual(["three"]);
  });

  it("is nothing for an ordinary memory, or a view with no html fence", () => {
    expect(viewOf(null, BODY)).toBeNull();
    expect(viewOf({ status: "open" }, BODY)).toBeNull();
    expect(viewOf({ view: "html" }, "Just prose.\n\n```js\nx\n```")).toBeNull();
  });
});

describe("assetsFor", () => {
  it("loads Plot after D3, and D3 once", () => {
    expect(assetsFor(["plot", "d3", "mermaid"])).toEqual(["d3", "plot", "mermaid"]);
  });
});

describe("a page's code blocks", () => {
  // The setup runs in the page; here it runs against jsdom's document.
  const run = (wrap: boolean) => new Function(prismSetup(wrap))();
  afterEach(() => {
    document.body.innerHTML = "";
  });

  it("gives a page that uses Prism a wrap button on each code block, starting from the reader's setting", () => {
    expect(buildViewDocument({ html: "<pre><code>x</code></pre>", uses: ["prism"] }, THEME, {}, { codeWrap: false })).toContain(
      "const WRAP = false",
    );
    expect(buildViewDocument({ html: "<p>hi</p>", uses: [] }, THEME, {})).not.toContain("mycelium-wrap");
    document.body.innerHTML = '<pre class="language-js"><code>const a = 1;</code></pre>';
    run(false);
    const pre = document.querySelector("pre")!;
    const button = document.querySelector<HTMLButtonElement>(".mycelium-code > .mycelium-wrap")!;
    expect(pre.parentElement).toHaveClass("mycelium-code");
    expect(pre.hasAttribute("data-wrap")).toBe(false);
    expect(button.getAttribute("aria-pressed")).toBe("false");
    button.click();
    expect(pre.hasAttribute("data-wrap")).toBe(true);
    expect(button.getAttribute("aria-pressed")).toBe("true");
  });

  it("wraps by default, and gives code the page adds later its button too", async () => {
    run(true);
    const later = document.createElement("div");
    later.innerHTML = "<pre><code>added later</code></pre>";
    document.body.appendChild(later);
    await new Promise((r) => setTimeout(r, 0));
    const pre = document.querySelector("pre")!;
    expect(pre.parentElement).toHaveClass("mycelium-code");
    expect(pre.hasAttribute("data-wrap")).toBe(true);
    expect(document.querySelectorAll(".mycelium-wrap")).toHaveLength(1);
  });
});

describe("buildViewDocument", () => {
  const doc = buildViewDocument({ html: "<p>hi</p>", uses: ["plot"] }, THEME, {
    d3: "window.d3 = {};",
    plot: "window.Plot = {}; // </script><script>alert(1)</script>",
  });

  it("puts the CSP first, before any script", () => {
    const csp = doc.indexOf("Content-Security-Policy");
    expect(csp).toBeGreaterThan(0);
    expect(csp).toBeLessThan(doc.indexOf("<script"));
    expect(VIEW_CSP).toContain("default-src 'none'");
    expect(VIEW_CSP).toContain("connect-src 'none'");
    expect(VIEW_CSP).not.toMatch(/https?:/);
  });

  it("inlines a library so nothing in it can close its script", () => {
    expect(doc).toContain("window.d3 = {};");
    expect(doc).not.toContain("</script><script>alert(1)");
  });

  it("gives the page the theme and the helper before its libraries", () => {
    expect(doc).toContain("--color-accent: #5cc7d2;");
    expect(doc.indexOf("window.mycelium")).toBeLessThan(doc.indexOf("window.d3"));
  });

  it("never lets the frame share the app's origin", () => {
    expect(VIEW_SANDBOX).toBe("allow-scripts");
  });
});

describe("readViewMessage", () => {
  it("reads the three messages a page can send", () => {
    expect(readViewMessage({ type: "mycelium:ready" })).toEqual({ type: "mycelium:ready" });
    expect(readViewMessage({ type: "mycelium:size", height: 320 })).toEqual({ type: "mycelium:size", height: 320 });
    expect(readViewMessage({ type: "mycelium:open", key: " work/x " })).toEqual({ type: "mycelium:open", key: "work/x" });
  });

  it("ignores anything else", () => {
    expect(readViewMessage("mycelium:ready")).toBeNull();
    expect(readViewMessage({ type: "mycelium:size", height: "9999" })).toBeNull();
    expect(readViewMessage({ type: "mycelium:open", key: "" })).toBeNull();
    expect(readViewMessage({ type: "mycelium:write", key: "work/x" })).toBeNull();
  });
});

describe("classicVegaInterpreter", () => {
  it("makes the installed interpreter a classic script that adds itself to vega", async () => {
    const { readFileSync } = await import("node:fs");
    const path = await import("node:path");
    const installed = path.resolve(__dirname, "../../node_modules/vega-interpreter/build/vega-interpreter.js");
    const script = classicVegaInterpreter(readFileSync(installed, "utf8"));
    expect(script).not.toMatch(/^\s*(import|export)\b/m);
    expect(script).toContain("= window.vega;");
    expect(script).toContain("window.vega.expressionInterpreter = expression;");
  });

  it("refuses a module whose lines have changed", () => {
    expect(() => classicVegaInterpreter("import * as u from 'vega-util';")).toThrow(/changed/);
  });
});

describe("buildMermaidRendererDocument", () => {
  const doc = buildMermaidRendererDocument(THEME, "window.mermaid = {};");

  it("holds the page's one Mermaid under the page's rules, and draws strict", () => {
    expect(doc.indexOf("Content-Security-Policy")).toBeLessThan(doc.indexOf("<script"));
    expect(doc).toContain(VIEW_CSP);
    expect(doc).toContain('securityLevel: "strict"');
    expect(doc).toContain("window.mermaid = {};");
    expect(doc).toContain("(webkit)?RTC");
    expect(doc).not.toMatch(/https?:/);
  });

  it("answers a render request from the app alone, matched to it, one at a time", () => {
    expect(doc).toContain("e.source !== host");
    expect(doc).toContain('e.data.type !== "mycelium:render"');
    expect(doc).toContain('type: "mycelium:rendered", id, svg: drawn.svg');
    expect(doc).toContain('type: "mycelium:render-error", id');
    expect(doc).toContain("queue = queue.then(");
  });

  it("colors every kind's series from the theme's lanes, and casts no shadow", () => {
    const lanes = { "lane-1": "#111111", "lane-2": "#222222" };
    const doc = buildMermaidRendererDocument({ ...THEME, colors: { ...THEME.colors, ...lanes } }, "");
    expect(doc).toContain('"pie1":"#111111"');
    expect(doc).toContain('"pie2":"#222222"');
    expect(doc).toContain('"pie3":"#111111"');
    expect(doc).toContain('"cScale1":"#222222"');
    expect(doc).toContain('"git0":"#111111"');
    expect(doc).toContain('"plotColorPalette":"#111111,#222222"');
    expect(doc).toContain("filter: none !important");
  });

  it("falls back to the accent and state colors for a theme without lanes", () => {
    expect(buildMermaidRendererDocument(THEME, "")).toContain('"pie1":"#5cc7d2"');
  });
});

describe("readRendererMessage", () => {
  it("reads a drawing, a failure and the frame being ready, and nothing else", () => {
    expect(readRendererMessage({ type: "mycelium:rendered", id: "d1", svg: "<svg/>" })).toEqual({
      type: "mycelium:rendered",
      id: "d1",
      svg: "<svg/>",
    });
    expect(readRendererMessage({ type: "mycelium:render-error", id: "d1" })).toEqual({ type: "mycelium:render-error", id: "d1" });
    expect(readRendererMessage({ type: "mycelium:renderer-ready" })).toEqual({ type: "mycelium:renderer-ready" });
    expect(readRendererMessage({ type: "mycelium:rendered", id: 1, svg: "<svg/>" })).toBeNull();
    expect(readRendererMessage({ type: "mycelium:rendered", id: "d1" })).toBeNull();
    expect(readRendererMessage({ type: "mycelium:diagram-size", width: 1, height: 1 })).toBeNull();
  });
});

describe("buildMermaidDocument", () => {
  const doc = buildMermaidDocument('<svg viewBox="0 0 10 10"></svg></script>', THEME);

  it("shows the drawn SVG under the page's rules, with no Mermaid in it", () => {
    expect(doc.indexOf("Content-Security-Policy")).toBeLessThan(doc.indexOf("<script"));
    expect(doc).toContain(VIEW_CSP);
    expect(doc).toContain("viewBox");
    // The SVG tried to close the script tag. It can't.
    expect(doc).toContain("<\\/script>");
    expect(doc.match(/<script>/g)).toHaveLength(1);
    expect(doc).not.toContain("mermaid.");
    expect(doc).not.toMatch(/https?:/);
  });

  it("says when there's nothing to draw, and can be opened large", () => {
    expect(doc).toContain('type: "mycelium:diagram-error"');
    expect(doc).toContain('type: "mycelium:expand"');
    expect(doc).toContain('type: "mycelium:close"');
    expect(doc).toContain("wheel");
    expect(doc).toContain("svg.viewBox.baseVal");
    expect(doc).toContain("svg.getBoundingClientRect");
    expect(doc).toContain('touchAction = value');
    expect(doc).toContain("(webkit)?RTC");
  });
});

describe("a diagram frame", () => {
  it("draws at the diagram's own size, shrinks only so far, and caps its height", () => {
    const doc = buildMermaidDocument("<svg></svg>", THEME, DIAGRAM_CAP.memory);
    expect(doc).toContain(`const MAX_H = ${DIAGRAM_CAP.memory};`);
    expect(doc).toContain(`const MIN_SCALE = ${DIAGRAM_MIN_SCALE};`);
    expect(doc).toContain("Math.min(1, W / nw)");
    expect(doc).toContain('type: "mycelium:diagram-size"');
    // A message's cap unless told otherwise.
    expect(buildMermaidDocument("<svg></svg>", THEME)).toContain(`const MAX_H = ${DIAGRAM_CAP.message};`);
  });

  it("reads a size, a failure and a request to expand, and nothing else", () => {
    expect(readDiagramMessage({ type: "mycelium:diagram-size", width: 300, height: 120, cropX: true, cropY: false })).toEqual(
      { type: "mycelium:diagram-size", width: 300, height: 120, cropX: true, cropY: false },
    );
    expect(readDiagramMessage({ type: "mycelium:diagram-size", width: -1, height: 120 })).toBeNull();
    // A page's size message isn't a diagram's.
    expect(readDiagramMessage({ type: "mycelium:size", height: 220 })).toBeNull();
    expect(readDiagramMessage({ type: "mycelium:diagram-error" })).toEqual({ type: "mycelium:diagram-error" });
    expect(readDiagramMessage({ type: "mycelium:expand" })).toEqual({ type: "mycelium:expand" });
    expect(readDiagramMessage({ type: "mycelium:close" })).toEqual({ type: "mycelium:close" });
    expect(readDiagramMessage({ type: "mycelium:open", key: "work/x" })).toBeNull();
    expect(readDiagramMessage({ type: "mycelium:size", height: "20" })).toBeNull();
  });
});

describe("a page's own scrollbar", () => {
  it("is hidden while the page fits its frame, and shown once the page is past the frame's cap", () => {
    // The helper runs in the page; here it runs against jsdom's document.
    const g = globalThis as { ResizeObserver?: unknown };
    const had = g.ResizeObserver;
    g.ResizeObserver ??= class {
      observe() {}
      disconnect() {}
    };
    const rect = vi.spyOn(document.documentElement, "getBoundingClientRect").mockReturnValue({ height: 600 } as DOMRect);
    try {
      new Function(helperSource(THEME))();
      const size = () => (window as unknown as { mycelium: { size: () => void } }).mycelium.size();
      // Hidden from the start, before anything is measured.
      expect(document.documentElement.style.overflowY).toBe("hidden");
      // A page that fits never shows a scrollbar, even in the moment its
      // frame is still shorter, so nothing narrows and rewraps.
      size();
      expect(document.documentElement.style.overflowY).toBe("hidden");
      rect.mockReturnValue({ height: FRAME_MAX + 400 } as DOMRect);
      size();
      expect(document.documentElement.style.overflowY).toBe("auto");
    } finally {
      rect.mockRestore();
      document.documentElement.style.overflowY = "";
      g.ResizeObserver = had;
    }
  });
});

describe("a page's width class", () => {
  it("names how wide the frame is on <html>, and follows it as the frame resizes", () => {
    const g = globalThis as { ResizeObserver?: unknown };
    const had = g.ResizeObserver;
    g.ResizeObserver ??= class {
      observe() {}
      disconnect() {}
    };
    const html = document.documentElement;
    html.classList.add("dark");
    let width = PAGE_NARROW + 100;
    const clientWidth = vi.spyOn(html, "clientWidth", "get").mockImplementation(() => width);
    try {
      new Function(helperSource(THEME))();
      expect(html.classList.contains("medium")).toBe(true);
      width = PAGE_WIDE + 200;
      window.dispatchEvent(new Event("resize"));
      expect(html.classList.contains("wide")).toBe(true);
      expect(html.classList.contains("medium")).toBe(false);
      width = PAGE_NARROW - 100;
      window.dispatchEvent(new Event("resize"));
      expect(html.classList.contains("narrow")).toBe(true);
      // The theme's own class on <html> stays.
      expect(html.classList.contains("dark")).toBe(true);
    } finally {
      clientWidth.mockRestore();
      html.classList.remove("narrow", "medium", "wide", "dark");
      html.style.overflowY = "";
      g.ResizeObserver = had;
    }
  });
});

describe("frameHeight", () => {
  it("holds the frame between a line and a long page", () => {
    expect(frameHeight(0)).toBe(48);
    expect(frameHeight(300.4)).toBe(300);
    expect(frameHeight(1e9)).toBe(2400);
  });
});
