// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

"use client";

import { useEffect } from "react";
import { appCall, hasAppSettings } from "@/lib/desktop-app";
import { readWindowLook } from "@/lib/window-theme";

/**
 * Tells the desktop app what the page's theme resolves to, at load and on
 * every change (a theme picked in Settings, a custom theme's colors, the
 * computer flipping while on "system"), so the window's title bar and
 * background follow it. Draws nothing, and does nothing outside the app.
 */
export function WindowThemeSync() {
  useEffect(() => {
    if (!hasAppSettings()) return;
    let sent = "";
    let frame = 0;
    const send = () => {
      cancelAnimationFrame(frame);
      // After the theme's class and colors have taken effect.
      frame = requestAnimationFrame(() => {
        const look = readWindowLook();
        if (!look) return;
        const key = `${look.appearance} ${look.background}`;
        if (key === sent) return;
        sent = key;
        appCall("set_window_theme", { ...look }).catch(() => {
          sent = "";
        });
      });
    };
    send();
    const observer = new MutationObserver(send);
    observer.observe(document.documentElement, { attributes: true, attributeFilter: ["class", "style"] });
    const system = window.matchMedia("(prefers-color-scheme: dark)");
    system.addEventListener("change", send);
    return () => {
      cancelAnimationFrame(frame);
      observer.disconnect();
      system.removeEventListener("change", send);
    };
  }, []);
  return null;
}
