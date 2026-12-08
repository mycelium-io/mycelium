// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// Build the app icon on Apple's macOS template, then every size the app ships.
//
//   node scripts/app-icon.mjs
//
// macOS 26 puts an icon that isn't Apple's rounded-square shape on a gray
// plate. So the icon is the glyph (src-tauri/icons/source/glyph.png) on its own
// plate: a 1024 canvas, the plate a continuous-corner rounded square 824 wide
// inset 100, the glyph centered on it. This writes the plate as
// source/icon.svg, renders it at 1024, runs `tauri icon` on that and keeps the
// files tauri.conf.json bundles (the .icns, the .ico and the PNGs). The tray
// icon is its own, and isn't touched.
//
// To make another app's icon the same way, change PLATE and the glyph.
// Rendering uses the Playwright that shotkit vendors.

import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const HERE = path.dirname(fileURLToPath(import.meta.url));
const ICONS = path.resolve(HERE, "../src-tauri/icons");
const SOURCE = path.join(ICONS, "source");
const { chromium } = await import(path.resolve(HERE, "../../shotkit/node_modules/playwright/index.mjs"));

/** The plate: Mycelium's indigo, lit from the top like the website's glass. */
const PLATE = {
  stops: [
    [0, "#2b3a9e"],
    [0.55, "#16206a"],
    [1, "#0a0f3a"],
  ],
  rim: "rgba(160,190,255,0.22)",
};

/** Apple's grid on a 1024 canvas. */
const CANVAS = 1024;
const INSET = 100;
const SIZE = CANVAS - INSET * 2;
/** The glyph's own canvas has margins, so at 640 it fills about 55% of the plate. */
const GLYPH = { x: 192, y: 182, size: 640 };

/** A superellipse (n = 5), close to Apple's continuous corner, as a path. */
function squircle(x, y, size, n = 5, steps = 360) {
  const r = size / 2;
  const points = [];
  for (let i = 0; i < steps; i++) {
    const t = (i / steps) * Math.PI * 2;
    const c = Math.cos(t);
    const s = Math.sin(t);
    points.push([x + r + r * Math.sign(c) * Math.abs(c) ** (2 / n), y + r + r * Math.sign(s) * Math.abs(s) ** (2 / n)]);
  }
  return "M" + points.map((p) => p.map((v) => v.toFixed(2)).join(",")).join("L") + "Z";
}

function plateSvg(glyphHref) {
  const shape = squircle(INSET, INSET, SIZE);
  const stops = PLATE.stops.map(([at, color]) => `<stop offset="${at}" stop-color="${color}"/>`).join("");
  return `<svg xmlns="http://www.w3.org/2000/svg" width="${CANVAS}" height="${CANVAS}" viewBox="0 0 ${CANVAS} ${CANVAS}">
  <defs>
    <radialGradient id="plate" cx="0.5" cy="0.2" r="0.95">${stops}</radialGradient>
    <linearGradient id="sheen" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0.10"/><stop offset="0.45" stop-color="#fff" stop-opacity="0"/></linearGradient>
    <clipPath id="shape"><path d="${shape}"/></clipPath>
  </defs>
  <path d="${shape}" fill="url(#plate)"/>
  <path d="${shape}" fill="url(#sheen)"/>
  <g clip-path="url(#shape)"><image href="${glyphHref}" x="${GLYPH.x}" y="${GLYPH.y}" width="${GLYPH.size}" height="${GLYPH.size}"/></g>
  <path d="${shape}" fill="none" stroke="${PLATE.rim}" stroke-width="3"/>
</svg>
`;
}

// The SVG as a source anyone can open, beside the glyph it points at.
fs.writeFileSync(path.join(SOURCE, "icon.svg"), plateSvg("glyph.png"));

// The 1024 PNG, rendered with the glyph inlined so the page needs no file
// access. It's only the input to `tauri icon`, so it isn't kept.
const out = fs.mkdtempSync(path.join(os.tmpdir(), "mycelium-icon-"));
const glyph = "data:image/png;base64," + fs.readFileSync(path.join(SOURCE, "glyph.png")).toString("base64");
const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: CANVAS, height: CANVAS } });
await page.setContent(`<html><body style="margin:0">${plateSvg(glyph)}</body></html>`);
const png = path.join(out, "icon-1024.png");
await page.screenshot({ path: png, omitBackground: true, clip: { x: 0, y: 0, width: CANVAS, height: CANVAS } });
await browser.close();

// Every size, then only the ones the app bundles.
execFileSync("pnpm", ["tauri", "icon", png, "--output", out], { cwd: path.resolve(HERE, ".."), stdio: "inherit" });
const PNGS = ["32x32.png", "64x64.png", "128x128.png", "128x128@2x.png", "icon.png"];
for (const name of [...PNGS, "icon.icns", "icon.ico"]) {
  fs.copyFileSync(path.join(out, name), path.join(ICONS, name));
}
fs.rmSync(out, { recursive: true, force: true });

// Losslessly smaller, as CI asks of every committed PNG (scripts/check_file_sizes.py).
execFileSync("pnpm", ["optimize-png", ...PNGS.map((name) => path.join(ICONS, name))], {
  cwd: path.resolve(HERE, "../../mycelium-frontend"),
  stdio: "inherit",
});
console.log(`Wrote ${path.relative(process.cwd(), ICONS)}: the .icns, the .ico and the PNGs, from source/icon.svg`);
