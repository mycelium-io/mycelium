// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

//! The window's look: a light or dark title bar, and the color behind the page.
//!
//! The room UI says what its theme resolves to whenever that changes
//! (`set_window_theme`), and the app draws the title bar and the window's
//! background to match. The last one said is written down
//! (`~/.mycelium/window-theme.json`), so the next launch opens in it with no
//! dark flash on a light theme. Before the UI has ever said, the window follows
//! the computer's appearance. The app's own pages (the wait while Mycelium
//! starts, the update window) are marked `light` before they paint, so they
//! match too. The agents terminal stays dark: what it shows is a terminal.

use std::path::PathBuf;

use serde::{Deserialize, Serialize};
use tauri::{Theme, WebviewWindow};

use crate::paths::home;

/// The title bar's appearance, and the color behind the page.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize, Deserialize)]
pub struct WindowTheme {
    pub dark: bool,
    pub background: [u8; 3],
}

/// Mycelium dark's page color: the window before anything is known on a dark computer.
pub const DARK_BG: [u8; 3] = [12, 14, 17];
/// Mycelium light's.
pub const LIGHT_BG: [u8; 3] = [255, 255, 255];

impl WindowTheme {
    /// Read from what the page sends: `light` or `dark`, and a `#rrggbb` color.
    pub fn parse(appearance: &str, background: &str) -> Result<WindowTheme, String> {
        let dark = match appearance {
            "light" => false,
            "dark" => true,
            _ => return Err("The appearance is light or dark.".into()),
        };
        let hex = background.strip_prefix('#').filter(|h| h.len() == 6 && h.bytes().all(|b| b.is_ascii_hexdigit()));
        let hex = hex.ok_or("The background is a color like #ffffff.")?;
        let byte = |i: usize| u8::from_str_radix(&hex[i..i + 2], 16).map_err(|e| e.to_string());
        Ok(WindowTheme { dark, background: [byte(0)?, byte(2)?, byte(4)?] })
    }

    /// The computer's own appearance, with Mycelium's page color for it.
    pub fn system(dark: bool) -> WindowTheme {
        WindowTheme { dark, background: if dark { DARK_BG } else { LIGHT_BG } }
    }

    fn theme(self) -> Theme {
        if self.dark {
            Theme::Dark
        } else {
            Theme::Light
        }
    }

    fn color(self) -> tauri::webview::Color {
        let [r, g, b] = self.background;
        tauri::webview::Color(r, g, b, 255)
    }

    /// Draw `window`'s title bar and background this way.
    pub fn apply(self, window: &WebviewWindow) {
        let _ = window.set_theme(Some(self.theme()));
        let _ = window.set_background_color(Some(self.color()));
    }

    /// For a window being built: its title bar and background from the start.
    pub fn build<'a, R: tauri::Runtime, M: tauri::Manager<R>>(
        self,
        builder: tauri::WebviewWindowBuilder<'a, R, M>,
    ) -> tauri::WebviewWindowBuilder<'a, R, M> {
        builder.theme(Some(self.theme())).background_color(self.color())
    }
}

/// `~/.mycelium/window-theme.json`.
fn file() -> PathBuf {
    home().join(".mycelium").join("window-theme.json")
}

/// The look the UI last asked for; `None` before it ever has.
pub fn load() -> Option<WindowTheme> {
    serde_json::from_str(&std::fs::read_to_string(file()).ok()?).ok()
}

pub fn save(theme: WindowTheme) -> Result<(), String> {
    let path = file();
    if let Some(dir) = path.parent() {
        std::fs::create_dir_all(dir).map_err(|e| e.to_string())?;
    }
    std::fs::write(&path, serde_json::to_string(&theme).map_err(|e| e.to_string())?).map_err(|e| e.to_string())
}

/// Marks the app's own pages `light` before they paint, when the last look was
/// light. It touches only the app's bundled pages, never the room UI, whose
/// theme is its own.
pub fn page_script(theme: Option<WindowTheme>) -> String {
    let light = theme.is_some_and(|t| !t.dark);
    format!(
        "(function(){{var own=location.protocol==='tauri:'||location.hostname==='tauri.localhost';\
         if(own&&{light})document.documentElement.classList.add('light');}})();"
    )
}

/// Before the UI has ever said, only the window's background follows the
/// computer; the title bar is left to the system, so it keeps following it.
pub fn follow_system(window: &WebviewWindow) {
    let dark = window.theme().map(|t| t == Theme::Dark).unwrap_or(true);
    let _ = window.set_background_color(Some(WindowTheme::system(dark).color()));
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_page_says_light_or_dark_and_a_hex_color() {
        assert_eq!(
            WindowTheme::parse("light", "#eff1f5").unwrap(),
            WindowTheme { dark: false, background: [0xef, 0xf1, 0xf5] }
        );
        assert_eq!(WindowTheme::parse("dark", "#0C0E11").unwrap(), WindowTheme { dark: true, background: DARK_BG });
    }

    #[test]
    fn anything_else_is_refused() {
        for (appearance, background) in [
            ("system", "#ffffff"),
            ("", "#ffffff"),
            ("light", "ffffff"),
            ("light", "#fff"),
            ("light", "#gggggg"),
            ("light", "rgb(1, 2, 3)"),
            ("light", "#ffffff; x"),
        ] {
            assert!(WindowTheme::parse(appearance, background).is_err(), "{appearance} {background}");
        }
    }

    #[test]
    fn the_app_pages_are_marked_light_only_after_a_light_theme() {
        assert!(page_script(Some(WindowTheme::system(false))).contains("&&true)"));
        assert!(page_script(Some(WindowTheme::system(true))).contains("&&false)"));
        assert!(page_script(None).contains("&&false)"));
    }
}
