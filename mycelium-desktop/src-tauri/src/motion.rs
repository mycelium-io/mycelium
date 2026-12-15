// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

//! Holds the page's endless animations still when WebKitGTK draws the window on
//! the CPU.
//!
//! `run` turns WebKitGTK's DMA-BUF renderer off on Linux, so the window is
//! painted in software and each frame is copied into this process. There a
//! pulse, a halo or the light sweeping across "… is responding" repaints on
//! every frame for as long as an agent works: a whole core in the web process
//! and much of another here, on a large, fast display. The page is marked
//! before it paints (`contracts/reduce-motion.json`), and it stops those
//! animations as it does when motion is reduced. A spinner keeps turning.

// Only Linux draws in software; elsewhere this is here for its tests.
#![cfg_attr(not(target_os = "linux"), allow(dead_code))]

/// The attribute set on `<html>`.
pub const ATTR: &str = "data-reduce-motion";

/// Whether WebKitGTK draws in software, from its two switches: either one set
/// to anything but `0` turns its GPU path off.
pub fn software_drawn(dmabuf_off: Option<&str>, compositing_off: Option<&str>) -> bool {
    [dmabuf_off, compositing_off].into_iter().flatten().any(|v| v != "0")
}

/// Whether this process's window draws in software. Read after `run` has set
/// its default.
#[cfg(target_os = "linux")]
pub fn software_drawn_now() -> bool {
    let dmabuf = std::env::var("WEBKIT_DISABLE_DMABUF_RENDERER").ok();
    let compositing = std::env::var("WEBKIT_DISABLE_COMPOSITING_MODE").ok();
    software_drawn(dmabuf.as_deref(), compositing.as_deref())
}

/// Marks every page the window loads, the room UI included, before it paints.
pub fn page_script() -> String {
    format!("document.documentElement.setAttribute('{ATTR}','');")
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn marks_the_page_with_the_contracts_attribute() {
        let contract: serde_json::Value =
            serde_json::from_str(include_str!("../../../contracts/reduce-motion.json")).unwrap();
        assert_eq!(contract["attr"], ATTR);
        assert!(page_script().contains(&format!("'{ATTR}'")));
    }

    #[test]
    fn software_when_either_switch_turns_the_gpu_off() {
        assert!(software_drawn(Some("1"), None));
        assert!(software_drawn(None, Some("1")));
        assert!(software_drawn(Some("0"), Some("1")));
        assert!(!software_drawn(Some("0"), None));
        assert!(!software_drawn(Some("0"), Some("0")));
        assert!(!software_drawn(None, None));
    }
}
