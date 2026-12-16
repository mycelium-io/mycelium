// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

//! Where the main window may go: only the app's own pages. A link dropped from
//! a browser, or a link clicked without `target=_blank`, would otherwise load
//! that site in place of Mycelium, with no way back but quitting.
//!
//! The app's own pages are its bundled ones and the UI it started. A web
//! address anywhere else opens in the default browser instead, and any other
//! kind is refused. Frames inside the page (a diagram, a memory's view) load
//! as `about:srcdoc` and are always let through. The one time the window
//! leaves the app is signing in to a hub: the UI says so first
//! (`expect_sign_in`), and until the window is back on the UI, or the sign-in
//! is old, the identity provider's pages load in place.

use std::time::{Duration, Instant};

use tauri::Url;

/// What happens to an address the main window was asked to load.
#[derive(Debug, PartialEq, Eq)]
pub enum Verdict {
    /// Load it: it's the app's own, or a frame inside it.
    Load,
    /// Open it in the default browser, and stay where the window is.
    Browser,
    /// Do nothing.
    Refuse,
}

/// How long a sign-in may take before the window stops letting outside pages in.
pub const SIGN_IN_FOR: Duration = Duration::from_secs(10 * 60);

/// Whether `url` may load in the main window. `own` are the app's own pages'
/// origins (its bundled pages, the UI it started); `signing_in` says a sign-in
/// the UI started is under way.
pub fn verdict(url: &Url, own: &[Url], signing_in: bool) -> Verdict {
    match url.scheme() {
        // A frame's own document (`about:srcdoc`, `about:blank`).
        "about" => return Verdict::Load,
        "tauri" => return Verdict::Load,
        _ => {}
    }
    if own.iter().any(|o| o.origin() == url.origin()) {
        return Verdict::Load;
    }
    match url.scheme() {
        "http" | "https" if signing_in => Verdict::Load,
        "http" | "https" | "mailto" => Verdict::Browser,
        _ => Verdict::Refuse,
    }
}

/// A sign-in the UI started, until the window is back on the UI or it's old.
#[derive(Default)]
pub struct SignIn {
    since: Option<Instant>,
}

impl SignIn {
    pub fn start(&mut self) {
        self.since = Some(Instant::now());
    }

    /// Whether one is under way: started, and not yet older than [`SIGN_IN_FOR`].
    pub fn under_way(&mut self) -> bool {
        match self.since {
            Some(at) if at.elapsed() < SIGN_IN_FOR => true,
            _ => {
                self.since = None;
                false
            }
        }
    }

    /// The window is back on the app's own pages: the sign-in is over.
    pub fn end(&mut self) {
        self.since = None;
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn url(s: &str) -> Url {
        Url::parse(s).unwrap()
    }

    fn own() -> Vec<Url> {
        vec![url("tauri://localhost/"), url("http://127.0.0.1:3717/")]
    }

    #[test]
    fn the_apps_own_pages_and_frames_load() {
        for page in [
            "tauri://localhost/index.html",
            "http://127.0.0.1:3717/room/dependencies#token",
            "about:srcdoc",
            "about:blank",
        ] {
            assert_eq!(verdict(&url(page), &own(), false), Verdict::Load, "{page}");
        }
    }

    #[test]
    fn a_web_address_elsewhere_goes_to_the_browser() {
        for page in [
            "https://example.com/article",
            "http://127.0.0.1:5180/a/chair",
            "http://localhost:3717/room/dependencies",
            "mailto:someone@example.com",
        ] {
            assert_eq!(verdict(&url(page), &own(), false), Verdict::Browser, "{page}");
        }
    }

    #[test]
    fn any_other_kind_is_refused() {
        for page in ["file:///etc/passwd", "javascript:alert(1)", "data:text/html,hi", "ftp://example.com/x"] {
            assert_eq!(verdict(&url(page), &own(), false), Verdict::Refuse, "{page}");
        }
    }

    #[test]
    fn during_a_sign_in_the_identity_providers_pages_load() {
        assert_eq!(verdict(&url("https://sso.example.com/login"), &own(), true), Verdict::Load);
        // Still nothing that isn't a web address.
        assert_eq!(verdict(&url("file:///etc/passwd"), &own(), true), Verdict::Refuse);
    }

    #[test]
    fn a_sign_in_lasts_until_it_ends_or_gets_old() {
        let mut sign_in = SignIn::default();
        assert!(!sign_in.under_way());
        sign_in.start();
        assert!(sign_in.under_way());
        sign_in.end();
        assert!(!sign_in.under_way());
        sign_in.since = Some(Instant::now() - SIGN_IN_FOR - Duration::from_secs(1));
        assert!(!sign_in.under_way());
    }
}
