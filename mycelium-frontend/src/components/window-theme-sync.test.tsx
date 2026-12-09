// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

// The desktop app's title bar follows the page's theme: the page tells the app
// what it resolves to, at load and on every change, and nothing outside the app.

import { render, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { WindowThemeSync } from "@/components/window-theme-sync";
import { hexColor, readWindowLook } from "@/lib/window-theme";

/** The theme's class on <html>, and the page color it draws. */
function paint(themeClass: string, background: string) {
  document.documentElement.className = themeClass;
  document.body.style.backgroundColor = background;
}

beforeEach(() => {
  vi.stubGlobal("matchMedia", () => ({ addEventListener: () => {}, removeEventListener: () => {} }));
  vi.stubGlobal("requestAnimationFrame", (f: FrameRequestCallback) => setTimeout(() => f(0), 0));
  vi.stubGlobal("cancelAnimationFrame", (id: number) => clearTimeout(id));
});
afterEach(() => {
  vi.unstubAllGlobals();
  document.documentElement.removeAttribute("style");
  document.documentElement.className = "";
  document.body.removeAttribute("style");
});

describe("the window's look", () => {
  it("reads light or dark from the theme, and the page color from what the page draws", () => {
    paint("dark", "rgb(12, 14, 17)");
    expect(readWindowLook()).toEqual({ appearance: "dark", background: "#0c0e11" });
    paint("light", "rgb(255, 255, 255)");
    expect(readWindowLook()).toEqual({ appearance: "light", background: "#ffffff" });
    paint("theme-dracula", "rgb(40, 42, 54)");
    expect(readWindowLook()?.appearance).toBe("dark");
    paint("theme-custom theme-custom-dark", "rgb(1, 2, 3)");
    expect(readWindowLook()?.appearance).toBe("dark");
  });

  it("reads a light theme next-themes marks color-scheme dark as light", () => {
    paint("theme-solarized-light", "rgb(253, 246, 227)");
    document.documentElement.style.colorScheme = "dark";
    expect(readWindowLook()).toEqual({ appearance: "light", background: "#fdf6e3" });
  });

  it("turns a CSS color into #rrggbb, and refuses a see-through one", () => {
    expect(hexColor("rgb(255, 255, 255)")).toBe("#ffffff");
    expect(hexColor("rgba(9, 106, 123, 1)")).toBe("#096a7b");
    expect(hexColor("rgba(0, 0, 0, 0)")).toBeNull();
    expect(hexColor("transparent")).toBeNull();
  });

  it("tells the app at load and again when the theme changes", async () => {
    const invoke = vi.fn(async () => null);
    vi.stubGlobal("__TAURI_INTERNALS__", { invoke });
    paint("dark", "rgb(12, 14, 17)");
    render(<WindowThemeSync />);
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("set_window_theme", { appearance: "dark", background: "#0c0e11" }),
    );

    // Picking a light theme in Settings changes the class on <html>.
    paint("light", "rgb(255, 255, 255)");
    await waitFor(() =>
      expect(invoke).toHaveBeenCalledWith("set_window_theme", { appearance: "light", background: "#ffffff" }),
    );
    expect(invoke).toHaveBeenCalledTimes(2);
  });

  it("says nothing outside the desktop app", async () => {
    paint("dark", "rgb(12, 14, 17)");
    const { container } = render(<WindowThemeSync />);
    await new Promise((r) => setTimeout(r, 5));
    expect(container).toBeEmptyDOMElement();
  });
});
