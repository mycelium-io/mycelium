// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

import { describe, expect, it } from "vitest";
import {
  VIEW_CSP,
  VIEW_SANDBOX,
  assetsFor,
  buildViewDocument,
  classicVegaInterpreter,
  frameHeight,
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

describe("frameHeight", () => {
  it("holds the frame between a line and a long page", () => {
    expect(frameHeight(0)).toBe(48);
    expect(frameHeight(300.4)).toBe(300);
    expect(frameHeight(1e9)).toBe(2400);
  });
});
