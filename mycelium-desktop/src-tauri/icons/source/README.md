# App icon source

The app icon is the glyph (`glyph.png`, the glass "m") on its own plate,
drawn to Apple's macOS template: a 1024 canvas, the plate a continuous-corner
rounded square 824 wide, inset 100, with the glyph centered on it. `icon.svg`
is that plate, written by the script below.

macOS 26 puts any app icon that isn't that rounded-square shape on a gray
plate of its own. An icon whose corners are transparent, like the bare "m" the
app used to ship, gets one. Drawing our own plate is what keeps it off.

## Rebuilding the icons

```bash
cd mycelium-desktop
node scripts/app-icon.mjs
```

It writes `icon.svg`, renders it at 1024, runs `tauri icon` on that, and keeps
the files `tauri.conf.json` bundles: `icon.icns`, `icon.ico` and the PNGs. It
compresses the PNGs the way CI expects. The tray icon (`tray-template.png`) is
separate and isn't touched.

## Another app's icon

To give another app the same treatment, copy `scripts/app-icon.mjs`, change
`PLATE` (the plate's colors) and point it at that app's glyph. Keep the canvas,
the inset and the corner shape: those are what macOS checks for.
