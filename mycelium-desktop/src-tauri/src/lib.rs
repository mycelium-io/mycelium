// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

//! Mycelium for macOS, Linux and Windows: a thin shell over `mycelium desktop serve`.
//!
//! The shell starts the supervisor, shows its progress on a local page, then
//! points the main window at the room UI it serves (or at the remote hub).
//! Around that: a tray with what is running, first-run choices, `mycelium://`
//! links, and a window with the agents' terminals. Every command here refuses
//! a page that isn't the app's own, except `this_machine` and
//! `choose_agent_folder`, which answer the app's own hub UI alone (the Add
//! member window's folder dialog); another hub's pages get nothing.

mod close;
mod download;
mod downloads;
mod hub_check;
mod hub_files;
mod motion;
mod navigation;
mod window_theme;
mod paths;
mod session;
mod settings;
mod signature;
mod supervisor;
mod terminal;
mod updates;
mod usage;
mod versions;
mod zoom;

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Mutex;

use serde::Serialize;
use serde_json::Value;
use tauri::menu::{Menu, MenuItem, PredefinedMenuItem, Submenu};
use tauri::tray::TrayIconBuilder;
use tauri::webview::{PermissionKind, PermissionResponse};
use tauri::{
    AppHandle, Emitter, Manager, RunEvent, Url, Webview, WebviewUrl, WebviewWindowBuilder,
    WindowEvent, Wry,
};
use tauri_plugin_autostart::{MacosLauncher, ManagerExt as _};
use tauri_plugin_deep_link::DeepLinkExt;
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};

use settings::{Mode, Settings};
use supervisor::Supervisor;
use terminal::Terminal;

/// What copy calls this machine.
const MACHINE: &str = if cfg!(target_os = "macos") { "Mac" } else { "computer" };

#[derive(Default)]
struct Shell {
    /// Where the app's own pages are served from (a dev server, or the bundle).
    local_base: Mutex<Option<Url>>,
    tray: Mutex<Option<TrayItems>>,
    /// A pane the next terminal window should show.
    pending_pane: Mutex<Option<String>>,
    /// The UI's address in the last status, so the window follows it when
    /// the UI comes back on another port.
    ui_url: Mutex<Option<Url>>,
    /// A sign-in the UI started, while the window is on the identity
    /// provider's pages (`navigation`).
    sign_in: Mutex<navigation::SignIn>,
}

struct TrayItems {
    /// One line on whether Mycelium is working; opens the health check.
    status: MenuItem<Wry>,
    /// "Check for Updates…", which says how a download is going while one is.
    updates: MenuItem<Wry>,
    /// The tray menu itself, so the experiences folder can come and go.
    menu: Menu<Wry>,
    /// The experiences added on this Mac, one item each; in the menu only
    /// while there is at least one.
    experiences: Submenu<Wry>,
    experiences_shown: bool,
    /// Whether the status line last said running or joined.
    up: bool,
}

/// What the menu bar's update item says: `Some` while an update downloads
/// (and the item can't start another), `None` to put it back.
pub(crate) fn set_update_status(app: &AppHandle, status: Option<&str>) {
    if let Some(items) = app.state::<Shell>().tray.lock().unwrap().as_ref() {
        let _ = items.updates.set_text(status.unwrap_or("Check for Updates…"));
        let _ = items.updates.set_enabled(status.is_none());
    }
}

/// The menu bar's update item, once an update is downloaded and waiting: it
/// installs it and restarts (`updates::check` sees it's ready).
pub(crate) fn set_update_ready(app: &AppHandle) {
    if let Some(items) = app.state::<Shell>().tray.lock().unwrap().as_ref() {
        let _ = items.updates.set_text("Restart to Update");
        let _ = items.updates.set_enabled(true);
    }
}

// ── pages ───────────────────────────────────────────────────────────────────

/// Where Tauri serves the app's own pages: the dev server, or the bundle.
/// Known from the platform rather than read off the window, whose URL isn't
/// settled when it is built (WebView2 navigates after `build()` returns).
fn app_base(app: &AppHandle) -> Option<Url> {
    if tauri::is_dev() {
        return app.config().build.dev_url.clone();
    }
    // Windows serves a custom protocol as http://<scheme>.localhost.
    let base = if cfg!(windows) { "http://tauri.localhost/" } else { "tauri://localhost/" };
    Url::parse(base).ok()
}

fn local_url(app: &AppHandle, page: &str) -> Option<Url> {
    let base = app.state::<Shell>().local_base.lock().unwrap().clone()?;
    base.join(page).ok()
}

/// The microphone goes only to the app's own UI. Any other page the window
/// reaches, once macOS has let the app use the mic, could record without
/// anyone pressing the mic. The camera and anything else not handled here
/// keep WebKit's own prompt.
fn media_permission(app: &AppHandle, webview: &Webview, kind: PermissionKind) -> PermissionResponse {
    if !matches!(kind, PermissionKind::Microphone) {
        return PermissionResponse::Default;
    }
    if shows_own_ui(app, webview) {
        PermissionResponse::Allow
    } else {
        PermissionResponse::Deny
    }
}

/// Whether `webview` shows the app's own UI: the UI server this app runs on
/// this machine, in either mode (a joined hub is reached through it), while
/// that server is the one answering. Compared by exact origin, so no other
/// page on this machine counts, nor whatever answers on the UI's port while
/// that server is down.
fn shows_own_ui(app: &AppHandle, webview: &Webview) -> bool {
    let status = app.state::<Supervisor>().status();
    let own_ui = status
        .as_ref()
        .filter(|s| supervisor::ready(s))
        .and_then(|s| s.get("ui_url").and_then(Value::as_str))
        .and_then(|u| Url::parse(u).ok());
    matches!((webview.url(), own_ui), (Ok(page), Some(ui)) if page.origin() == ui.origin())
}

/// What the main window's UI may call (`capabilities/own-hub-ui.json`, pinned
/// by `mycelium-cli/tests/test_desktop_commands.py`), and only while it's the UI
/// this app started: which machine this is, the folder dialog, an agent's
/// screen, and the app's own Settings pages. Those Settings commands answer the
/// app's bundled pages too, for first run, so they call
/// `local_only(..).or_else(|_| own_ui_only(..))`, written out in each one.
fn own_ui_only(app: &AppHandle, webview: &Webview) -> Result<(), String> {
    if shows_own_ui(app, webview) {
        Ok(())
    } else {
        Err("Not available to this page.".into())
    }
}

/// Commands answer only the app's own pages, never a hub's page loaded in the window.
fn local_only(app: &AppHandle, webview: &Webview) -> Result<(), String> {
    let url = webview.url().map_err(|e| e.to_string())?;
    let base = app.state::<Shell>().local_base.lock().unwrap().clone();
    let ours = url.scheme() == "tauri" || base.is_some_and(|b| b.origin() == url.origin());
    if ours {
        Ok(())
    } else {
        Err("Not available to this page.".into())
    }
}

/// A yes on this machine, in the app's own dialog, for a change to what the
/// app is (which hub it uses, where agents may start, the model and its key,
/// the version it runs) asked for by the main window's UI. That page also shows
/// what other people wrote on a hub, so such a change never rests on the page
/// alone; the dialog is the app's, and no page can answer it. The app's own
/// bundled pages (first run) need no second yes.
async fn confirmed_here(app: &AppHandle, webview: &Webview, title: String, message: String, yes: &str) -> Result<(), String> {
    if local_only(app, webview).is_ok() {
        return Ok(());
    }
    let (app, yes) = (app.clone(), yes.to_string());
    let answered = tauri::async_runtime::spawn_blocking(move || {
        app.dialog()
            .message(message)
            .title(title)
            .kind(MessageDialogKind::Warning)
            .buttons(MessageDialogButtons::OkCancelCustom(yes, "Cancel".into()))
            .blocking_show()
    })
    .await
    .map_err(|e| e.to_string())?;
    if answered {
        Ok(())
    } else {
        Err(CANCELLED.into())
    }
}

/// What a command answers when the person said no on the machine.
const CANCELLED: &str = "Cancelled on this machine.";

/// Whether the main window may load `url` (`navigation::verdict`): the app's
/// own pages load, a web address elsewhere opens in the default browser, and
/// anything else is refused, so nothing can take the window off Mycelium.
fn may_load(app: &AppHandle, url: &Url) -> bool {
    let shell = app.state::<Shell>();
    let ui = shell.ui_url.lock().unwrap().clone();
    let own: Vec<Url> = [shell.local_base.lock().unwrap().clone(), ui.clone()].into_iter().flatten().collect();
    let mut sign_in = shell.sign_in.lock().unwrap();
    // Back on the UI: a sign-in under way is over.
    if ui.is_some_and(|u| u.origin() == url.origin()) {
        sign_in.end();
    }
    match navigation::verdict(url, &own, sign_in.under_way()) {
        navigation::Verdict::Load => true,
        navigation::Verdict::Browser => {
            eprintln!("[mycelium] opened in the browser instead: {}", url.origin().ascii_serialization());
            let _ = paths::open(url.as_str().as_ref());
            false
        }
        navigation::Verdict::Refuse => {
            eprintln!("[mycelium] refused a page for the window: {}", url.scheme());
            false
        }
    }
}

fn show_main(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.show();
        let _ = window.unminimize();
        let _ = window.set_focus();
    }
}

fn navigate_main(app: &AppHandle, url: Url) {
    eprintln!("[mycelium] window: {}", url.as_str().split('#').next().unwrap_or_default());
    let url = with_launch_token(app, url);
    if let Some(window) = app.get_webview_window("main") {
        let _ = window.navigate(url);
    }
    show_main(app);
}

/// `url` carrying this launch's token in its fragment when it's a page of the
/// UI server this app started: the server asks every request for it, and a
/// fragment never reaches a server, a log or the disk. The page keeps it for
/// its own requests. In both modes, since a joined hub is reached through this
/// UI too. Any other page gets nothing.
fn with_launch_token(app: &AppHandle, mut url: Url) -> Url {
    let status = app.state::<Supervisor>().status();
    let ours = status
        .as_ref()
        .filter(|s| supervisor::ready(s))
        .and_then(|s| s.get("ui_url"))
        .and_then(Value::as_str)
        .and_then(|ui| Url::parse(ui).ok())
        .is_some_and(|ui| ui.origin() == url.origin());
    if ours {
        let token = app.state::<Supervisor>().launch_token().to_string();
        url.set_fragment(Some(&format!("mycelium-ui={token}")));
    }
    url
}

/// A page of the room UI for this Mac, once the supervisor says where the UI is.
fn show_page(app: &AppHandle, path: &str) {
    let status = app.state::<Supervisor>().status();
    let Some(ui) = status.as_ref().and_then(|s| s.get("ui_url")).and_then(Value::as_str) else {
        show_main(app);
        return;
    };
    let Ok(mut url) = Url::parse(&format!("{}{path}", ui.trim_end_matches('/'))) else { return };
    if let Some(runner) = status.as_ref().and_then(|s| s.get("runner_id")).and_then(Value::as_str) {
        url.query_pairs_mut().append_pair("machine", runner);
    }
    navigate_main(app, url);
}

/// Settings… (⌘,): the app's one Settings, at its General page.
fn open_settings(app: &AppHandle) {
    open_settings_page(app, "general", "onboarding");
}

/// A page of Settings (`/settings/<page>`), which has the app's own pages
/// (Hub and Connection, Model, Version, the health check…) beside the hub's.
/// Before the UI answers (first run, or a start that failed) there's no
/// Settings to show, so the app's bundled `fallback` view instead: where a hub
/// is chosen, or the health check, which work without one.
fn open_settings_page(app: &AppHandle, page: &str, fallback: &str) {
    // `ui_url` is in the status from the start, before the UI answers, so ask
    // whether there's something to show yet rather than whether it has an address.
    let up = app.state::<Supervisor>().status().as_ref().is_some_and(supervisor::ready);
    if up && settings::load().is_some() {
        show_page(app, &format!("/settings/{page}"));
    } else {
        show_local(app, fallback);
    }
}

fn show_local(app: &AppHandle, view: &str) {
    if let Some(url) = local_url(app, &format!("index.html?view={view}")) {
        navigate_main(app, url);
    }
}

fn open_terminal_window(app: &AppHandle, pane: Option<String>) {
    if let Some(window) = app.get_webview_window("terminal") {
        let _ = window.show();
        let _ = window.set_focus();
        if let Some(pane) = pane {
            std::thread::spawn(move || terminal::focus_pane(&pane));
        }
        return;
    }
    *app.state::<Shell>().pending_pane.lock().unwrap() = pane;
    let app = app.clone();
    build_window_aside(move || {
        // Opened by a click just before this one.
        if let Some(window) = app.get_webview_window("terminal") {
            let _ = window.set_focus();
            return;
        }
        let built = WebviewWindowBuilder::new(&app, "terminal", WebviewUrl::App("terminal.html".into()))
            .title("Agents")
            .inner_size(1100.0, 700.0)
            .min_inner_size(560.0, 320.0)
            .background_color(tauri::webview::Color(12, 14, 17, 255))
            // A dark title bar, to match the app, whatever the system appearance.
            .theme(Some(tauri::Theme::Dark))
            .build();
        if let Err(e) = built {
            eprintln!("[mycelium] could not open the agents terminal: {e}");
        }
    });
}

/// Builds a window on a thread of its own. The Agents and update windows are
/// opened from menu events and from links the window follows, all on the main
/// thread. On Windows, building a WebView2 window there deadlocks: the new
/// webview waits on the message loop its caller is holding, and the window
/// stays a gray box that can't be closed (Tauri's "Known issues" for
/// `WebviewWindowBuilder::new`). From another thread, Tauri creates it on the
/// main thread once that's free, on every platform. Builds take turns, so a
/// second click that comes before the first window exists finds it, rather
/// than building another with the same label.
pub(crate) fn build_window_aside(build: impl FnOnce() + Send + 'static) {
    static BUILDING: Mutex<()> = Mutex::new(());
    std::thread::spawn(move || {
        let _turn = BUILDING.lock().unwrap_or_else(|e| e.into_inner());
        build();
    });
}

// ── supervisor events ───────────────────────────────────────────────────────

pub(crate) fn on_status(app: &AppHandle, generation: u64, status: &Value) {
    let _ = app.emit_to("main", "status", status.clone());
    update_tray(app, status);
    if !supervisor::ready(status) {
        return;
    }
    follow_ui(app, status);
    ask_about_integrations(app);
    let sup = app.state::<Supervisor>();
    let Some(path) = sup.take_ready(generation) else { return };
    let Some(ui) = status.get("ui_url").and_then(Value::as_str) else { return };
    let target = format!("{}{}", ui.trim_end_matches('/'), path.unwrap_or_default());
    if let Ok(mut url) = Url::parse(&target) {
        // Tells the page which machine is this one, so it offers only this
        // Mac for starting agents and never lists anyone else's.
        if let Some(runner) = status.get("runner_id").and_then(Value::as_str) {
            let others: Vec<(String, String)> = url
                .query_pairs()
                .filter(|(k, _)| k != "machine")
                .map(|(k, v)| (k.into_owned(), v.into_owned()))
                .collect();
            url.query_pairs_mut().clear().extend_pairs(others).append_pair("machine", runner);
        }
        navigate_main(app, url);
    }
}

/// When the UI came back on another port (its old one was taken while it was
/// down), move a window still showing the old address to the same page at the
/// new one, so it isn't left on whatever now answers there. In both modes,
/// since the app runs its own UI in both.
fn follow_ui(app: &AppHandle, status: &Value) {
    let Some(now) = status.get("ui_url").and_then(Value::as_str).and_then(|u| Url::parse(u).ok()) else {
        return;
    };
    let before = app.state::<Shell>().ui_url.lock().unwrap().replace(now.clone());
    let Some(before) = before.filter(|b| b.origin() != now.origin()) else { return };
    let Some(shown) = app.get_webview_window("main").and_then(|w| w.url().ok()) else { return };
    if shown.origin() != before.origin() {
        return;
    }
    let mut next = now;
    next.set_path(shown.path());
    next.set_query(shown.query());
    navigate_main(app, next);
}

/// `mycelium machine integrations` with `args`: herdr's integrations for the
/// agent CLIs on this Mac, and the person's answer about them.
fn machine_integrations(args: &[&str]) -> Option<std::process::Output> {
    let bin = paths::resolve("mycelium")?;
    paths::command(bin)
        .args(["machine", "integrations"])
        .args(args)
        .env("PATH", paths::shell_path())
        .output()
        .ok()
}

/// Once a launch, when Mycelium is up: if nobody has answered yet and an agent
/// CLI here lacks herdr's integration, ask. With it, herdr brings agents back
/// in their own conversation after its server restarts; installing it edits
/// that CLI's settings, so it's only done on a yes. Either answer is kept, so
/// this asks once. First run asks in the wizard instead.
fn ask_about_integrations(app: &AppHandle) {
    static ASKED: AtomicBool = AtomicBool::new(false);
    if ASKED.swap(true, Ordering::SeqCst) {
        return;
    }
    let app = app.clone();
    std::thread::spawn(move || {
        let Some(out) = machine_integrations(&["--json"]) else { return };
        let Ok(state) = serde_json::from_slice::<Value>(&out.stdout) else { return };
        let missing: Vec<&str> = state
            .get("missing")
            .and_then(Value::as_array)
            .map(|a| a.iter().filter_map(Value::as_str).collect())
            .unwrap_or_default();
        if !state.get("answer").is_some_and(Value::is_null) || missing.is_empty() {
            return;
        }
        let install = app
            .dialog()
            .message(format!(
                "When herdr restarts, the agents running in it stop. With herdr's integration \
                 for {} installed, herdr brings each one back in its own conversation.\n\n\
                 Installing adds a hook to that agent program's own settings. You can change \
                 this later with `mycelium machine integrations`.",
                missing.join(", ")
            ))
            .title("Bring your agents back after herdr restarts?")
            .buttons(MessageDialogButtons::OkCancelCustom("Install".into(), "No thanks".into()))
            .blocking_show();
        let answer: &[&str] = if install { &["--install", "--yes"] } else { &["--decline"] };
        if !machine_integrations(answer).is_some_and(|o| o.status.success()) {
            eprintln!("[mycelium] couldn't save the answer about herdr's integrations");
        }
    });
}

/// The first run's answer about herdr's integrations: install them, or don't
/// and don't ask again.
#[tauri::command]
async fn herdr_integrations(app: AppHandle, webview: Webview, install: bool) -> Result<(), String> {
    local_only(&app, &webview)?;
    let args: &'static [&'static str] = if install { &["--install", "--yes"] } else { &["--decline"] };
    let out = tauri::async_runtime::spawn_blocking(move || machine_integrations(args))
        .await
        .map_err(|e| e.to_string())?
        .ok_or("The mycelium program isn't available.")?;
    if out.status.success() {
        Ok(())
    } else {
        Err(String::from_utf8_lossy(&out.stdout).trim().to_string())
    }
}

/// A launch a hub asked this Mac's runner for, put to the person as a dialog.
///
/// The answer is a file in the runner's folder, which nothing that reaches
/// this Mac over the network can write, so only a yes given here starts it.
pub(crate) fn on_request(app: &AppHandle, event: &Value) {
    let request = event.get("request").cloned().unwrap_or_default();
    let id = request.get("id").and_then(Value::as_str).unwrap_or("").to_string();
    let Some(folder) = event.get("folder").and_then(Value::as_str) else { return };
    // The id becomes a file name: only the hex the hub makes.
    if id.is_empty() || !id.chars().all(|c| c.is_ascii_hexdigit()) {
        return;
    }
    let text = |key: &str| request.get(key).and_then(Value::as_str).unwrap_or("").to_string();
    let (title, message) = (text("title"), text("message"));
    // A launch says Start; the supervisor's own questions name their buttons.
    let label = |key: &str, default: &str| Some(text(key)).filter(|s| !s.is_empty()).unwrap_or(default.into());
    let (yes_label, no_label) = (label("yes", "Start"), label("no", "Decline"));
    let folder = std::path::PathBuf::from(folder);
    let app = app.clone();
    std::thread::spawn(move || {
        let yes = app
            .dialog()
            .message(message)
            .title(title)
            .kind(MessageDialogKind::Warning)
            .buttons(MessageDialogButtons::OkCancelCustom(yes_label, no_label))
            .blocking_show();
        let answer = folder.join(format!("{id}.{}", if yes { "yes" } else { "no" }));
        if let Err(e) = std::fs::write(&answer, "") {
            eprintln!("[mycelium] couldn't answer {id}: {e}");
        }
    });
}

pub(crate) fn on_log(app: &AppHandle, line: &Value) {
    let _ = app.emit_to("main", "log", line.clone());
}

pub(crate) fn on_error(app: &AppHandle, error: &Value) {
    let _ = app.emit_to("main", "supervisor-error", error.clone());
}

// ── tray ────────────────────────────────────────────────────────────────────

/// The menu bar's one status line: running, starting, or something stopped.
/// Which part stopped, and why, is the health check's to say.
fn status_line(status: &Value) -> String {
    let state = |name: &str| {
        status
            .pointer(&format!("/components/{name}/state"))
            .and_then(Value::as_str)
            .unwrap_or("")
            .to_string()
    };
    if status.get("mode").and_then(Value::as_str) == Some("client") {
        // Joined someone else's hub: the runner's connection is the whole story.
        let host = status
            .get("api_url")
            .and_then(Value::as_str)
            .and_then(|u| Url::parse(u).ok())
            .and_then(|u| u.host_str().map(str::to_string))
            .unwrap_or_else(|| "a hub".into());
        return if state("runner") == "running" {
            format!("● Joined {host}")
        } else {
            format!("○ Joining {host}…")
        };
    }
    let parts: Vec<String> = ["herdr", "hub", "ui", "runner"].iter().map(|p| state(p)).collect();
    // A hub the app didn't start, on its port: running, but not on its own.
    let other_hub = status.get("existing_hub").is_some_and(|h| !h.is_null());
    // herdr from before the app was updated: its terminals can lose folders.
    let stale_herdr = status.get("stale_herdr").is_some_and(|h| !h.is_null());
    // A program the supervisor started that stopped answering (the hub).
    let hung = status.get("hung").and_then(Value::as_str);
    if let Some(name) = hung {
        format!("○ The {name} stopped responding")
    } else if parts.iter().any(|s| s == "failed" || s == "stopped") {
        "○ Something stopped: open Health check".into()
    } else if parts.iter().all(|s| s == "running" || s == "disabled") {
        if stale_herdr {
            "● herdr needs a restart: open Health check".into()
        } else if other_hub {
            "● Running on another hub: open Health check".into()
        } else {
            "● Mycelium is running".into()
        }
    } else {
        "○ Starting…".into()
    }
}

fn update_tray(app: &AppHandle, status: &Value) {
    let line = status_line(status);
    let up_now = {
        let shell = app.state::<Shell>();
        let mut guard = shell.tray.lock().unwrap();
        let Some(items) = guard.as_mut() else { return };
        let _ = items.status.set_text(&line);
        // Once it's running or joined, the experiences can be read: a team's
        // hub's only answer once the runner reaches it.
        let up = line.starts_with('●');
        let became = up && !items.up;
        items.up = up;
        became
    };
    if up_now {
        refresh_experiences(app.clone());
    }
}

/// Where the experiences folder goes: after Open Mycelium and Agents.
const EXPERIENCES_AT: usize = 4;

fn build_tray(app: &AppHandle) -> tauri::Result<()> {
    // Clickable, so a line that says something stopped leads to why.
    let status = MenuItem::with_id(app, "status", "○ Starting…", true, None::<&str>)?;
    let open = MenuItem::with_id(app, "open", "Open Mycelium", true, Some("CmdOrCtrl+O"))?;
    let agents = Submenu::with_id_and_items(
        app,
        "agents",
        "Agents",
        true,
        &[
            &MenuItem::with_id(app, "machines", "Your agents…", true, None::<&str>)?,
            &MenuItem::with_id(app, "terminal", "Agents terminal", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            // Bedtime and morning, one click each: every agent you own.
            &MenuItem::with_id(app, "agents:pause", "Pause my agents", true, None::<&str>)?,
            &MenuItem::with_id(app, "agents:resume", "Resume my agents", true, None::<&str>)?,
        ],
    )?;
    let experiences = Submenu::with_id(app, "experiences", "Experiences", true)?;
    let settings = MenuItem::with_id(app, "settings", "Settings…", true, Some("CmdOrCtrl+,"))?;
    let switch = MenuItem::with_id(app, "switch", "Hub and Connection…", true, None::<&str>)?;
    let health = MenuItem::with_id(app, "doctor", "Health check…", true, None::<&str>)?;
    // Where to look when something won't start: the app's own log, and the
    // runner's, which says why an agent didn't. And the window's own console,
    // for a page that misbehaves while it's open.
    let logs = Submenu::with_id_and_items(
        app,
        "logs",
        "Logs",
        true,
        &[
            &MenuItem::with_id(app, "log:desktop", "App log", true, None::<&str>)?,
            &MenuItem::with_id(app, "log:runner", "Agent starts (runner log)", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            // Both logs' folders, with the runner's older logs beside it.
            &MenuItem::with_id(app, "log:folder", "Open the Mycelium folder", true, None::<&str>)?,
            &PredefinedMenuItem::separator(app)?,
            &MenuItem::with_id(app, DEVTOOLS, "Developer Console", true, None::<&str>)?,
        ],
    )?;
    let updates = MenuItem::with_id(app, "updates", "Check for Updates…", true, None::<&str>)?;
    let quit_item = MenuItem::with_id(app, "quit", "Quit Mycelium", true, Some("CmdOrCtrl+Q"))?;
    let menu = Menu::with_items(
        app,
        &[
            &status,
            &PredefinedMenuItem::separator(app)?,
            &open,
            &agents,
            // The experiences folder goes here while one is added.
            &PredefinedMenuItem::separator(app)?,
            &settings,
            &switch,
            &health,
            &logs,
            &updates,
            &PredefinedMenuItem::separator(app)?,
            &quit_item,
        ],
    )?;
    let mut tray = TrayIconBuilder::with_id("mycelium")
        .tooltip("Mycelium")
        .menu(&menu)
        .show_menu_on_left_click(true);
    // A template image: one colour with transparency, which macOS tints to
    // match the menu bar (white on dark, black on light) like its own icons.
    // Other platforms don't tint, so they get the app's own icon.
    if cfg!(target_os = "macos") {
        let template = tauri::image::Image::from_bytes(include_bytes!("../icons/tray-template.png"))?;
        tray = tray.icon(template).icon_as_template(true);
    } else {
        tray = tray.icon(tauri::image::Image::from_bytes(include_bytes!("../icons/32x32.png"))?);
    }
    tray.build(app)?;
    *app.state::<Shell>().tray.lock().unwrap() = Some(TrayItems {
        status,
        updates,
        menu,
        experiences,
        experiences_shown: false,
        up: false,
    });
    refresh_experiences(app.clone());
    Ok(())
}

/// The id prefix of an experience's menu item; the rest is where it opens.
const EXPERIENCE_ITEM: &str = "experience:";

/// Put the experiences added on this Mac in the menu bar, under Open Mycelium,
/// or take the folder away when there are none. Reads them in the background.
fn refresh_experiences(app: AppHandle) {
    tauri::async_runtime::spawn(async move {
        // Joined to a team's hub, the experiences are the hub's, read from it;
        // on this Mac, the ones added here.
        let list = match settings::load() {
            Some(s) if s.mode == Mode::Client => match hub_settings_cli(s.hub_url).await {
                Ok(v) => v.get("experiences").cloned().unwrap_or(Value::Null),
                Err(_) => return,
            },
            _ => match experiences_cli(vec![]).await {
                Ok(v) => v,
                Err(_) => return,
            },
        };
        let added: Vec<(String, String)> = list
            .as_array()
            .into_iter()
            .flatten()
            // The hub's list holds only what it has; this Mac's says which are added.
            .filter(|x| x.get("added").and_then(Value::as_bool) != Some(false))
            .filter_map(|x| {
                let title = x.get("title")?.as_str()?.to_string();
                let open = x.get("open")?.as_str()?.to_string();
                Some((title, open))
            })
            .collect();
        let handle = app.clone();
        let _ = app.run_on_main_thread(move || {
            let shell = handle.state::<Shell>();
            let mut tray = shell.tray.lock().unwrap();
            let Some(items) = tray.as_mut() else { return };
            while let Ok(Some(old)) = items.experiences.remove_at(0) {
                drop(old);
            }
            for (title, open) in &added {
                if let Ok(item) =
                    MenuItem::with_id(&handle, format!("{EXPERIENCE_ITEM}{open}"), title, true, None::<&str>)
                {
                    let _ = items.experiences.append(&item);
                }
            }
            if added.is_empty() && items.experiences_shown {
                if items.menu.remove(&items.experiences).is_ok() {
                    items.experiences_shown = false;
                }
            } else if !added.is_empty()
                && !items.experiences_shown
                && items.menu.insert(&items.experiences, EXPERIENCES_AT).is_ok()
            {
                items.experiences_shown = true;
            }
        });
    });
}

/// Start at login on or off. Returns what it ended up as.
fn set_autostart_to(app: &AppHandle, on: bool) -> bool {
    let launcher = app.autolaunch();
    let _ = if on { launcher.enable() } else { launcher.disable() };
    launcher.is_enabled().unwrap_or(on)
}

/// Whether Mycelium starts at login, for Settings' This Mac section.
#[tauri::command]
fn get_autostart(app: AppHandle, webview: Webview) -> Result<bool, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    Ok(app.autolaunch().is_enabled().unwrap_or(false))
}

#[tauri::command]
fn set_autostart(app: AppHandle, webview: Webview, on: bool) -> Result<bool, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    Ok(set_autostart_to(&app, on))
}

/// Stop what the app runs (herdr and its agents carry on).
pub(crate) fn shut_down(app: &AppHandle) {
    app.state::<Supervisor>().stop();
    terminal::close(app);
}

fn quit(app: &AppHandle) {
    shut_down(app);
    app.exit(0);
}

/// Every menu item's click, the tray's and the app menu's. Tauri hands each
/// menu event to the app-wide handler whichever menu it came from, so this is
/// the only handler: a second one on the tray would run a shared item (Check
/// for Updates…) twice.
fn on_menu_event(app: &AppHandle, event: tauri::menu::MenuEvent) {
    match event.id().as_ref() {
        "open" => show_main(app),
        "terminal" => open_terminal_window(app, None),
        "machines" => show_page(app, "/machines"),
        "agents:pause" => control_my_agents(app, "pause"),
        "agents:resume" => control_my_agents(app, "resume"),
        "settings" => open_settings(app),
        "switch" => open_settings_page(app, "connection", "onboarding"),
        "status" | "doctor" => open_settings_page(app, "health", "doctor"),
        "updates" => updates::check(app.clone(), updates::Check::Asked),
        "log:desktop" => open_log_from_menu(app, &desktop_log()),
        "log:runner" => open_log_from_menu(app, &runner_log()),
        "log:folder" => {
            let folder = paths::home().join(".mycelium");
            if let Err(e) = paths::open(folder.as_os_str()) {
                app.dialog().message(e.to_string()).title("Logs").show(|_| {});
            }
        }
        "quit" => quit(app),
        DEVTOOLS => open_devtools(app),
        ZEN => toggle_zen(app),
        #[cfg(target_os = "macos")]
        "close:tab" => close_tab(app),
        "close:window" => {
            if let Some(window) = focused_window(app) {
                let _ = window.close();
            }
        }
        // An experience's item carries the path it opens on.
        id => {
            if let Some(step) = zoom::Step::from_id(id) {
                zoom::apply(app, step);
            } else if let Some(path) = id.strip_prefix(EXPERIENCE_ITEM) {
                show_page(app, path);
            }
        }
    }
}

/// The window in front, if one of the app's is.
fn focused_window(app: &AppHandle) -> Option<tauri::WebviewWindow> {
    app.webview_windows().into_values().find(|w| w.is_focused().unwrap_or(false))
}

/// The menus' Developer Console item.
const DEVTOOLS: &str = "devtools";

/// The View menu's Zen Mode item.
const ZEN: &str = "view:zen";

/// Zen Mode: the main window's room goes to just its chat, or back. The page
/// does it (`lib/zen.ts`), on the event this fires there; a page with no room
/// open takes no notice.
fn toggle_zen(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        show_main(app);
        let _ = window.eval(r#"window.dispatchEvent(new Event("mycelium:zen"));"#);
    }
}

/// The web inspector (console, network, the live stream) for the window in
/// front, or the main one when none is (from the tray). Only a person opens
/// it, from a menu or its key: a page can't, and nothing in the UI offers it.
fn open_devtools(app: &AppHandle) {
    let window = focused_window(app).or_else(|| app.get_webview_window("main"));
    if let Some(window) = window {
        if window.label() == "main" {
            show_main(app);
        }
        window.open_devtools();
    }
}

/// Close Tab (⌘W): in the main window, the page's front tab, or the window
/// when there's none left (`close.rs`); any other window just closes.
#[cfg(target_os = "macos")]
fn close_tab(app: &AppHandle) {
    match focused_window(app) {
        Some(window) if window.label() == "main" => {
            let _ = window.eval(close::menu_script());
        }
        Some(window) => {
            let _ = window.close();
        }
        None => {}
    }
}

/// The macOS app menu, with Check for Updates… and Settings… (⌘,) where a
/// Mac app keeps them. Windows and Linux get no menu bar: the tray menu has
/// everything, and a native menu bar there is a bare strip over the app.
#[cfg(target_os = "macos")]
fn app_menu(app: &AppHandle) -> tauri::Result<Menu<Wry>> {
    let menu = Menu::default(app)?;
    if let Some(first) = menu.items()?.into_iter().next() {
        if let Some(app_submenu) = first.as_submenu() {
            let updates =
                MenuItem::with_id(app, "updates", "Check for Updates…", true, None::<&str>)?;
            let settings = MenuItem::with_id(app, "settings", "Settings…", true, Some("CmdOrCtrl+,"))?;
            let switch = MenuItem::with_id(app, "switch", "Hub and Connection…", true, None::<&str>)?;
            // After "About Mycelium" and its separator.
            app_submenu.insert(&updates, 2)?;
            app_submenu.insert(&settings, 3)?;
            app_submenu.insert(&switch, 4)?;
            app_submenu.insert(&PredefinedMenuItem::separator(app)?, 5)?;
        }
    }
    // Zoom, at the top of View, where a browser keeps it.
    let zoom_in = MenuItem::with_id(app, "zoom:in", "Zoom In", true, Some("CmdOrCtrl+="))?;
    let zoom_out = MenuItem::with_id(app, "zoom:out", "Zoom Out", true, Some("CmdOrCtrl+-"))?;
    let actual = MenuItem::with_id(app, "zoom:reset", "Actual Size", true, Some("CmdOrCtrl+0"))?;
    let view = menu
        .items()?
        .into_iter()
        .filter_map(|item| item.as_submenu().cloned())
        .find(|sub| sub.text().is_ok_and(|t| t == "View"));
    // Zen Mode, after zoom: the room as just its chat, and back. No key here:
    // the page's own (⌥Z) works where it's meant to, and a menu key would take
    // ⌥Z from every text field too.
    let zen = MenuItem::with_id(app, ZEN, "Zen Mode", true, None::<&str>)?;
    match view {
        Some(view) => {
            view.insert(&actual, 0)?;
            view.insert(&zoom_in, 1)?;
            view.insert(&zoom_out, 2)?;
            view.insert(&PredefinedMenuItem::separator(app)?, 3)?;
            view.insert(&zen, 4)?;
            view.insert(&PredefinedMenuItem::separator(app)?, 5)?;
        }
        None => {
            let separator = PredefinedMenuItem::separator(app)?;
            let view = Submenu::with_items(
                app,
                "View",
                true,
                &[&actual, &zoom_in, &zoom_out, &separator, &zen],
            )?;
            menu.append(&view)?;
        }
    }
    // The web inspector, at the bottom of View with a browser's key (⌥⌘I).
    if let Some(view) = menu
        .items()?
        .into_iter()
        .filter_map(|item| item.as_submenu().cloned())
        .find(|sub| sub.text().is_ok_and(|t| t == "View"))
    {
        view.append(&PredefinedMenuItem::separator(app)?)?;
        view.append(&MenuItem::with_id(app, DEVTOOLS, "Developer Console", true, Some("Alt+CmdOrCtrl+I"))?)?;
    }
    // ⌘W closes the room's front tab (`close.rs`): the first Close Window
    // becomes Close Tab with the key, and any other keeps its name without it.
    let mut tab_placed = false;
    for sub in menu.items()?.into_iter().filter_map(|item| item.as_submenu().cloned()) {
        for (at, item) in sub.items()?.iter().enumerate() {
            let closes = item.as_predefined_menuitem().is_some_and(|p| p.text().is_ok_and(|t| t == "Close Window"));
            if !closes {
                continue;
            }
            sub.remove(item)?;
            let replacement = if tab_placed {
                MenuItem::with_id(app, "close:window", "Close Window", true, None::<&str>)?
            } else {
                tab_placed = true;
                MenuItem::with_id(app, "close:tab", "Close Tab", true, Some("CmdOrCtrl+W"))?
            };
            sub.insert(&replacement, at)?;
        }
    }
    Ok(menu)
}

// ── links ───────────────────────────────────────────────────────────────────

fn same_hub(a: &str, b: &str) -> bool {
    a.trim_end_matches('/').eq_ignore_ascii_case(b.trim_end_matches('/'))
}

/// A link to the app itself (`mycelium://terminal`, `…/update`, `…/join`).
fn is_app_link(url: &Url) -> bool {
    url.scheme() == "mycelium"
}

fn handle_link(app: &AppHandle, link: &Url) {
    if !is_app_link(link) {
        return;
    }
    let param = |name: &str| {
        link.query_pairs().find(|(k, _)| k == name).map(|(_, v)| v.to_string())
    };
    match link.host_str() {
        Some("terminal") => open_terminal_window(app, param("pane").filter(|p| !p.is_empty())),
        Some("settings") => open_settings_page(app, "connection", "onboarding"),
        // The room UI's "update available": Check for Updates…, which asks
        // before anything downloads, so a page can't restart the app.
        Some("update") => updates::check(app.clone(), updates::Check::Asked),
        Some("join") => {
            let Some(hub) = param("hub") else { return };
            let path = param("room").filter(|r| !r.is_empty()).map(|room| {
                format!("/room/{}", url::form_urlencoded::byte_serialize(room.as_bytes()).collect::<String>())
            });
            join(app.clone(), hub, path);
        }
        _ => {}
    }
}

fn join(app: AppHandle, hub: String, path: Option<String>) {
    let current = settings::load();
    let already = current
        .as_ref()
        .is_some_and(|s| s.mode == Mode::Client && s.hub_url.as_deref().is_some_and(|h| same_hub(h, &hub)));
    if already {
        let sup = app.state::<Supervisor>();
        let ui = sup
            .status()
            .and_then(|s| s.get("ui_url").and_then(Value::as_str).map(String::from))
            .unwrap_or_else(|| hub.clone());
        let target = format!("{}{}", ui.trim_end_matches('/'), path.unwrap_or_default());
        if let Ok(url) = Url::parse(&target) {
            navigate_main(&app, url);
        }
        return;
    }
    // A dialog that waits for an answer must not block the main thread.
    std::thread::spawn(move || {
        let leaving = match &current {
            Some(s) if s.mode == Mode::Hub => format!(" This {MACHINE} will stop running its own hub."),
            Some(s) => format!(" This {MACHINE} will leave {}.", s.hub_url.clone().unwrap_or_default()),
            None => String::new(),
        };
        let yes = app
            .dialog()
            .message(format!("Connect this {MACHINE} to the hub at {hub}?{leaving}"))
            .title("Join a hub")
            .buttons(MessageDialogButtons::OkCancelCustom("Join".into(), "Cancel".into()))
            .blocking_show();
        if !yes {
            return;
        }
        let roots = current.map(|s| s.roots).unwrap_or_default();
        let next =
            Settings { mode: Mode::Client, hub_url: Some(hub), roots, share_usage: false, voice: false, voice_model: Default::default() };
        match next.validate() {
            Ok(next) => {
                if settings::save(&next).is_ok() {
                    paths::link_bundled();
                    app.state::<Supervisor>().set_pending_path(path);
                    show_local(&app, "loading");
                    supervisor::restart(&app, next);
                }
            }
            Err(message) => {
                app.dialog().message(message).title("Join a hub").blocking_show();
            }
        }
    });
}

// ── commands (the app's own pages only) ─────────────────────────────────────

#[derive(Serialize)]
#[serde(rename_all = "camelCase")]
struct Snapshot {
    settings: Option<Settings>,
    status: Option<Value>,
    last_error: Option<String>,
    mycelium: paths::Found,
    herdr: paths::Found,
    home: String,
}

#[tauri::command]
fn get_state(app: AppHandle, webview: Webview) -> Result<Snapshot, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let sup = app.state::<Supervisor>();
    Ok(Snapshot {
        settings: settings::load(),
        status: sup.status(),
        last_error: sup.last_error(),
        mycelium: paths::found("mycelium"),
        herdr: paths::found("herdr"),
        home: paths::home().to_string_lossy().to_string(),
    })
}

/// What `mycelium runner scan --json` finds: the agent CLIs here, and herdr.
#[tauri::command]
async fn scan_agents(app: AppHandle, webview: Webview) -> Result<Value, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let bin = paths::resolve("mycelium").ok_or("The mycelium program isn't available.")?;
    let out = tauri::async_runtime::spawn_blocking(move || {
        paths::command(bin)
            .args(["runner", "scan", "--json"])
            .env("PATH", paths::shell_path())
            .output()
    })
    .await
    .map_err(|e| e.to_string())?
    .map_err(|e| e.to_string())?;
    if !out.status.success() {
        return Err(format!("Couldn't scan this {MACHINE} for agent CLIs."));
    }
    serde_json::from_slice(&out.stdout).map_err(|_| "The scan returned something unreadable.".into())
}

/// `mycelium doctor --mode desktop`, as JSON: every check of what the app runs.
#[tauri::command]
async fn run_doctor(app: AppHandle, webview: Webview) -> Result<Value, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let bin = paths::resolve("mycelium").ok_or("The mycelium program isn't available.")?;
    let out = tauri::async_runtime::spawn_blocking(move || {
        paths::command(bin)
            .args(["--json", "doctor", "--mode", "desktop"])
            .env("PATH", paths::shell_path())
            .output()
    })
    .await
    .map_err(|e| e.to_string())?
    .map_err(|e| e.to_string())?;
    serde_json::from_slice(&out.stdout).map_err(|_| {
        let err = String::from_utf8_lossy(&out.stderr);
        format!("The health check didn't finish. {}", err.lines().last().unwrap_or_default())
    })
}

/// `mycelium desktop model`: the model the hub's own agents use. The key is
/// never in the answer, only whether one is saved and its last four characters.
#[tauri::command]
async fn get_model(app: AppHandle, webview: Webview) -> Result<Value, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    model_cli(None).await
}

/// `mycelium desktop model --set`, with the new settings on its stdin: a key
/// passed as an argument would show in the process list. A field left out
/// keeps its saved value.
#[tauri::command]
async fn save_model(app: AppHandle, webview: Webview, model: Value) -> Result<Value, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    if !model.is_object() {
        return Err("The model settings must be an object.".into());
    }
    // Said in full, since a new address is where the saved key would go.
    let text = |key: &str| model.get(key).and_then(Value::as_str).filter(|s| !s.is_empty()).map(str::to_string);
    let mut said = format!("Model: {}", text("model").unwrap_or_else(|| "unchanged".into()));
    if let Some(address) = text("base_url") {
        said.push_str(&format!("\nAddress: {address}"));
    }
    if model.get("api_key").is_some() {
        said.push_str("\nA new API key");
    }
    confirmed_here(
        &app,
        &webview,
        "Change the model Mycelium's agents use?".into(),
        format!("{said}\n\nMycelium restarts to use it."),
        "Change",
    )
    .await?;
    model_cli(Some(model.to_string())).await
}

async fn model_cli(input: Option<String>) -> Result<Value, String> {
    use std::io::Write as _;
    use std::process::Stdio;

    let bin = paths::resolve("mycelium").ok_or("The mycelium program isn't available.")?;
    let out = tauri::async_runtime::spawn_blocking(move || {
        let mut cmd = paths::command(bin);
        cmd.args(["desktop", "model"])
            .env("PATH", paths::shell_path())
            .stdin(Stdio::piped())
            .stdout(Stdio::piped())
            .stderr(Stdio::piped());
        if input.is_some() {
            cmd.arg("--set");
        }
        let mut child = cmd.spawn()?;
        if let (Some(text), Some(mut stdin)) = (input, child.stdin.take()) {
            stdin.write_all(text.as_bytes())?;
        }
        child.wait_with_output()
    })
    .await
    .map_err(|e| e.to_string())?
    .map_err(|e| e.to_string())?;
    if !out.status.success() {
        let err = String::from_utf8_lossy(&out.stderr);
        return Err(err.lines().last().unwrap_or("Couldn't save the model settings.").trim().to_string());
    }
    serde_json::from_slice(&out.stdout).map_err(|_| "The model settings came back unreadable.".into())
}

/// `mycelium desktop experiences`: the ready-made rooms this Mac has, and the
/// ones it could add.
#[tauri::command]
async fn get_experiences(app: AppHandle, webview: Webview) -> Result<Value, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    experiences_cli(vec![]).await
}

/// Add an experience's content from a file the person picks: the macOS file
/// picker, then `mycelium desktop experiences --add`. `None` when they cancel.
#[tauri::command]
async fn add_experience(app: AppHandle, webview: Webview, id: String) -> Result<Option<Value>, String> {
    // The file comes from the app's own picker, chosen by the person.
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let dialog = app
        .dialog()
        .file()
        .set_title("Add an experience")
        .add_filter("Experience", &["zip"]);
    let picked = tauri::async_runtime::spawn_blocking(move || dialog.blocking_pick_file())
        .await
        .map_err(|e| e.to_string())?;
    let Some(path) = picked.and_then(|p| p.into_path().ok()) else {
        return Ok(None);
    };
    let path = path.to_string_lossy().to_string();
    let list = experiences_cli(vec!["--add".into(), id, path]).await?;
    refresh_experiences(app);
    Ok(Some(list))
}

/// `mycelium desktop experiences --remove`. Rooms it made stay.
#[tauri::command]
async fn remove_experience(app: AppHandle, webview: Webview, id: String) -> Result<Value, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let list = experiences_cli(vec!["--remove".into(), id]).await?;
    refresh_experiences(app);
    Ok(list)
}

async fn experiences_cli(args: Vec<String>) -> Result<Value, String> {
    let bin = paths::resolve("mycelium").ok_or("The mycelium program isn't available.")?;
    let out = tauri::async_runtime::spawn_blocking(move || {
        paths::command(bin)
            .args(["desktop", "experiences"])
            .args(&args)
            .env("PATH", paths::shell_path())
            .env("NO_COLOR", "1")
            .output()
    })
    .await
    .map_err(|e| e.to_string())?
    .map_err(|e| e.to_string())?;
    if !out.status.success() {
        let err = String::from_utf8_lossy(&out.stderr);
        return Err(err.lines().last().unwrap_or("Couldn't change the experiences.").trim().to_string());
    }
    serde_json::from_slice(&out.stdout).map_err(|_| "The experiences came back unreadable.".into())
}

/// Why the address entered to join a team's hub isn't one, or null when a
/// Mycelium hub answers there, so the place step says so where it's typed.
#[tauri::command]
async fn check_hub(app: AppHandle, webview: Webview, url: String) -> Result<Option<String>, String> {
    local_only(&app, &webview)?;
    Ok(hub_check::problem(&url, MACHINE).await)
}

/// What the hub is set up with, read-only: `mycelium hub settings --json`
/// against the team's hub (or this Mac's). No key is ever in the answer.
#[tauri::command]
async fn get_hub_settings(app: AppHandle, webview: Webview) -> Result<Value, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let hub = settings::load().filter(|s| s.mode == Mode::Client).and_then(|s| s.hub_url);
    hub_settings_cli(hub).await
}

async fn hub_settings_cli(hub: Option<String>) -> Result<Value, String> {
    let bin = paths::resolve("mycelium").ok_or("The mycelium program isn't available.")?;
    let out = tauri::async_runtime::spawn_blocking(move || {
        let mut cmd = paths::command(bin);
        cmd.args(["hub", "settings", "--json"])
            .env("PATH", paths::shell_path())
            .env("NO_COLOR", "1");
        if let Some(hub) = hub {
            cmd.args(["--hub", &hub]);
        }
        cmd.output()
    })
    .await
    .map_err(|e| e.to_string())?
    .map_err(|e| e.to_string())?;
    if !out.status.success() {
        let err = String::from_utf8_lossy(&out.stderr);
        return Err(err.lines().last().unwrap_or("Couldn't ask the hub.").trim().to_string());
    }
    serde_json::from_slice(&out.stdout).map_err(|_| "The hub's answer was unreadable.".into())
}

/// Pause or resume every agent the person on this machine owns:
/// `mycelium agent <verb> --all` against the hub the app is using. It acts as
/// the machine's person, and the hub lets an agent's owner alone do it. Only a
/// failure is said, since the status rail shows the paused agents.
fn control_my_agents(app: &AppHandle, verb: &'static str) {
    let api = app
        .state::<Supervisor>()
        .status()
        .and_then(|s| s.get("api_url").and_then(Value::as_str).map(str::to_string));
    let app = app.clone();
    tauri::async_runtime::spawn(async move {
        let title = if verb == "pause" { "Pause my agents" } else { "Resume my agents" };
        let Some(bin) = paths::resolve("mycelium") else {
            app.dialog().message("The mycelium program isn't available.").title(title).show(|_| {});
            return;
        };
        let out = tauri::async_runtime::spawn_blocking(move || {
            let mut cmd = paths::command(bin);
            cmd.args(["agent", verb, "--all"])
                .env("PATH", paths::shell_path())
                .env("NO_COLOR", "1");
            if let Some(api) = api {
                cmd.env("MYCELIUM_API_URL", api);
            }
            cmd.output()
        })
        .await;
        let failed = match out {
            Ok(Ok(out)) if out.status.success() => return,
            Ok(Ok(out)) => {
                let said = [String::from_utf8_lossy(&out.stdout), String::from_utf8_lossy(&out.stderr)].concat();
                said.lines().rev().find(|l| !l.trim().is_empty()).unwrap_or("It failed.").trim().to_string()
            }
            Ok(Err(e)) => e.to_string(),
            Err(e) => e.to_string(),
        };
        app.dialog().message(failed).title(title).show(|_| {});
    });
}

/// Open an experience: the room UI, at the path the experience opens on.
#[tauri::command]
fn open_experience(app: AppHandle, webview: Webview, path: String) -> Result<(), String> {
    local_only(&app, &webview)?;
    if !path.starts_with('/') || path.starts_with("//") {
        return Err("An experience opens on a path in the room UI.".into());
    }
    let status = app.state::<Supervisor>().status().ok_or("Mycelium is still starting.")?;
    let ui = status.get("ui_url").and_then(Value::as_str).ok_or("Mycelium is still starting.")?;
    let url = Url::parse(ui).and_then(|u| u.join(&path)).map_err(|e| e.to_string())?;
    navigate_main(&app, url);
    Ok(())
}

/// The supervisor's log: what the app started, and why something stopped.
fn desktop_log() -> std::path::PathBuf {
    paths::home().join(".mycelium").join("logs").join("desktop.log")
}

/// The runner's log: every agent a room asked this machine to start, and
/// whether it started, waited for a yes, or failed and why.
fn runner_log() -> std::path::PathBuf {
    paths::home().join(".mycelium").join("runner").join("runner.log")
}

/// Open a log in whatever this machine opens it with (Console, on a Mac).
fn open_log_file(log: &std::path::Path) -> Result<(), String> {
    if !log.exists() {
        return Err("There's no log yet. It starts when Mycelium does.".into());
    }
    paths::open(log.as_os_str()).map_err(|e| e.to_string())
}

/// A log opened from the menu bar, which has no page to show an error on.
fn open_log_from_menu(app: &AppHandle, log: &std::path::Path) {
    if let Err(e) = open_log_file(log) {
        app.dialog().message(e).title("Logs").show(|_| {});
    }
}

/// Open the supervisor's log (`~/.mycelium/logs/desktop.log`).
#[tauri::command]
fn open_log(app: AppHandle, webview: Webview) -> Result<(), String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    open_log_file(&desktop_log())
}

/// The person's own widgets as the supervisor last ran them, from
/// `[statusline]` in this computer's config file: each one's settings and its
/// last run. The page reads them and nothing else: it can't name a command,
/// and only that file says what runs. `None` until the supervisor has said.
#[tauri::command]
fn widgets(app: AppHandle, webview: Webview) -> Result<Option<Value>, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    Ok(app.state::<Supervisor>().widgets())
}

/// The person's own links, from `[links]` in this computer's config file:
/// each scheme with the address a `scheme:id` in a message opens. Read here,
/// never from a room or the hub. `None` until the supervisor has said.
#[tauri::command]
fn links(app: AppHandle, webview: Webview) -> Result<Option<Value>, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    Ok(app.state::<Supervisor>().links())
}

/// The UI is about to sign in to its hub, which takes the window to the
/// identity provider's pages and back. Until it's back on the UI, or the
/// sign-in is old, those pages load in the window (`navigation`); every other
/// time, an address off the app opens in the browser.
#[tauri::command]
fn expect_sign_in(app: AppHandle, webview: Webview) -> Result<(), String> {
    own_ui_only(&app, &webview)?;
    app.state::<Shell>().sign_in.lock().unwrap().start();
    Ok(())
}

/// What the room UI's theme resolves to: `light` or `dark`, and its page color
/// as `#rrggbb`. The title bar and the window's background follow it, and so
/// does the update window, and it's written down for the next launch. Only the
/// app's own UI may say it.
#[tauri::command]
fn set_window_theme(app: AppHandle, webview: Webview, appearance: String, background: String) -> Result<(), String> {
    own_ui_only(&app, &webview)?;
    let theme = window_theme::WindowTheme::parse(&appearance, &background)?;
    if let Some(window) = app.get_webview_window("main") {
        theme.apply(&window);
    }
    if window_theme::load() != Some(theme) {
        window_theme::save(theme)?;
    }
    Ok(())
}

/// `mycelium desktop link <scheme> <address>`: save a `[links]` entry. The app
/// offers it for an address a message's context brought, so the address came
/// from someone in a room: the person sees it in full and says yes here, in a
/// dialog no page can answer. The CLI checks the entry the way `[links]` is
/// read, and the supervisor sends the new links once the file changes.
#[tauri::command]
async fn save_link(app: AppHandle, webview: Webview, scheme: String, address: String) -> Result<Value, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    if scheme.len() > 32 || address.len() > 2048 {
        return Err("That link is too long to save.".into());
    }
    confirmed_here(
        &app,
        &webview,
        format!("Use this address for {scheme} links?"),
        format!("{address}\n\n{scheme} references in messages open here. It's saved to [links] in config.toml."),
        "Use it",
    )
    .await?;
    let bin = paths::resolve("mycelium").ok_or("The mycelium program isn't available.")?;
    let out = tauri::async_runtime::spawn_blocking(move || {
        paths::command(bin)
            .args(["desktop", "link", &scheme, &address])
            .env("PATH", paths::shell_path())
            .output()
    })
    .await
    .map_err(|e| e.to_string())?
    .map_err(|e| e.to_string())?;
    if !out.status.success() {
        let err = String::from_utf8_lossy(&out.stderr);
        return Err(err.lines().last().unwrap_or("Couldn't save the link.").trim().to_string());
    }
    serde_json::from_slice(&out.stdout).map_err(|_| "The saved link came back unreadable.".into())
}

/// The data folder of the hub the app uses, when its files are on this
/// computer (the supervisor's `files_dir`); `None` otherwise.
fn files_dir(app: &AppHandle) -> Option<std::path::PathBuf> {
    let status = app.state::<Supervisor>().status()?;
    status.get("files_dir").and_then(Value::as_str).map(std::path::PathBuf::from)
}

/// Whether the hub's files are on this computer, and what its file manager is
/// called, so the page can offer Copy path and Show in Finder, or say why not.
#[tauri::command]
fn hub_files(app: AppHandle, webview: Webview) -> Result<Value, String> {
    own_ui_only(&app, &webview)?;
    Ok(serde_json::json!({ "local": files_dir(&app).is_some(), "file_manager": hub_files::file_manager() }))
}

/// A hub file's path on this computer, named by room and key or hash; never
/// one outside the hub's data folder, and none when the hub is elsewhere.
#[tauri::command]
fn hub_file_path(app: AppHandle, webview: Webview, file: hub_files::HubFile) -> Result<String, String> {
    own_ui_only(&app, &webview)?;
    let path = hub_files::resolve(files_dir(&app).as_deref(), &file)?;
    Ok(path.to_string_lossy().into_owned())
}

/// Show a hub file in the file manager, under the same check as its path.
#[tauri::command]
fn reveal_hub_file(app: AppHandle, webview: Webview, file: hub_files::HubFile) -> Result<(), String> {
    own_ui_only(&app, &webview)?;
    let path = hub_files::resolve(files_dir(&app).as_deref(), &file)?;
    hub_files::reveal(&path).map_err(|e| e.to_string())
}

/// Show a file or folder a message names in the file manager. Only shown,
/// never opened, so a path anyone in the room wrote can run nothing here.
#[tauri::command]
fn reveal_path(app: AppHandle, webview: Webview, path: String) -> Result<(), String> {
    own_ui_only(&app, &webview)?;
    let path = hub_files::local(&path, &paths::home())?;
    hub_files::reveal(&path).map_err(|e| e.to_string())
}

/// Open this computer's config file (`~/.mycelium/config.toml`), where the
/// widgets are, in the person's text editor.
#[tauri::command]
fn open_widgets_config(app: AppHandle, webview: Webview) -> Result<(), String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let config = paths::home().join(".mycelium").join("config.toml");
    if !config.exists() {
        return Err("There's no config file yet. It's made when Mycelium first starts.".into());
    }
    #[cfg(target_os = "macos")]
    {
        // `-t` opens it in the default text editor, whatever owns `.toml`.
        paths::command("open").arg("-t").arg(&config).spawn().map(|_| ()).map_err(|e| e.to_string())
    }
    #[cfg(not(target_os = "macos"))]
    {
        paths::open(config.as_os_str()).map_err(|e| e.to_string())
    }
}

/// Back to the room UI from one of the app's own pages, once it is up.
#[tauri::command]
fn open_room(app: AppHandle, webview: Webview) -> Result<(), String> {
    local_only(&app, &webview)?;
    let status = app.state::<Supervisor>().status().ok_or("Mycelium is still starting.")?;
    let ui = status.get("ui_url").and_then(Value::as_str).ok_or("Mycelium is still starting.")?;
    let url = Url::parse(ui).map_err(|e| e.to_string())?;
    navigate_main(&app, url);
    Ok(())
}

/// The macOS folder picker, opened at `start`. `None` when the person cancels.
#[tauri::command]
async fn pick_folder(
    app: AppHandle,
    webview: Webview,
    start: Option<String>,
) -> Result<Option<String>, String> {
    use tauri_plugin_dialog::DialogExt;
    // The folder comes from the app's own picker; saving it is `start`'s to confirm.
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let mut dialog = app
        .dialog()
        .file()
        .set_title("Folder agents may start in")
        .set_can_create_directories(true);
    if let Some(start) = start.filter(|s| !s.is_empty()) {
        dialog = dialog.set_directory(start);
    }
    let picked = tauri::async_runtime::spawn_blocking(move || dialog.blocking_pick_folder())
        .await
        .map_err(|e| e.to_string())?;
    Ok(picked
        .and_then(|p| p.into_path().ok())
        .map(|p| p.to_string_lossy().to_string()))
}

/// What an agent's terminal on this machine shows right now, for the app's own
/// hub UI to draw live. Streamed from this machine: it never goes to the hub,
/// and another hub's pages, which client mode shows, get nothing. The page
/// names an agent, never a pane, so no other terminal can be read.
#[tauri::command]
async fn agent_screen(
    app: AppHandle,
    webview: Webview,
    room: String,
    handle: String,
) -> Result<terminal::Screen, String> {
    own_ui_only(&app, &webview)?;
    tauri::async_runtime::spawn_blocking(move || terminal::screen(&room, &handle))
        .await
        .map_err(|e| e.to_string())?
}

/// An agent's session on this machine, as the runner here converted it from
/// the agent CLI's own file, for the app's own hub UI to draw beside its
/// terminal. The same rule as `agent_screen`: it never goes to the hub,
/// another hub's pages get nothing, and the page names an agent, never a file.
#[tauri::command]
async fn agent_session(
    app: AppHandle,
    webview: Webview,
    room: String,
    handle: String,
) -> Result<Value, String> {
    own_ui_only(&app, &webview)?;
    tauri::async_runtime::spawn_blocking(move || session::session(&room, &handle))
        .await
        .map_err(|e| e.to_string())?
}

/// What each agent on this machine uses (memory, CPU, processes), as the
/// runner here last wrote it, for the Agents pane. The same rule as
/// `agent_screen`: it never goes to the hub, and another hub's pages get
/// nothing.
#[tauri::command]
async fn agent_usage(app: AppHandle, webview: Webview) -> Result<Value, String> {
    own_ui_only(&app, &webview)?;
    tauri::async_runtime::spawn_blocking(usage::usage).await.map_err(|e| e.to_string())?
}

/// The `limit` entries of an agent's session before the entry `before`, for
/// the rendered view's scroll-up, converted on this machine by the local
/// `mycelium` program. The same rule as `agent_session`.
#[tauri::command]
async fn agent_session_page(
    app: AppHandle,
    webview: Webview,
    room: String,
    handle: String,
    before: String,
    limit: u32,
) -> Result<Value, String> {
    own_ui_only(&app, &webview)?;
    tauri::async_runtime::spawn_blocking(move || session::page(&room, &handle, &before, limit))
        .await
        .map_err(|e| e.to_string())?
}

/// This machine's earlier agent sessions with their titles, for the app's own
/// hub UI to offer one to bring into a room. Titles are the person's own
/// words, so like a screen they're read here and never go to the hub, and
/// another hub's pages get nothing.
#[tauri::command]
async fn earlier_sessions(app: AppHandle, webview: Webview) -> Result<Value, String> {
    own_ui_only(&app, &webview)?;
    tauri::async_runtime::spawn_blocking(session::earlier)
        .await
        .map_err(|e| e.to_string())?
}

/// This machine's runner id, for the app's own hub UI: the machine `choose_agent_folder`
/// picks on, so the page offers the dialog only for an agent starting here.
#[tauri::command]
fn this_machine(app: AppHandle, webview: Webview) -> Result<Option<String>, String> {
    own_ui_only(&app, &webview)?;
    let status = app.state::<Supervisor>().status();
    Ok(status
        .as_ref()
        .and_then(|s| s.get("runner_id").and_then(Value::as_str))
        .map(str::to_string))
}

/// The system's folder picker, for where a new agent works, opened at `start`.
/// Only for the app's own hub UI; `None` when the person cancels. The page
/// checks the folder is one agents may start in, and the runner checks again.
#[tauri::command]
async fn choose_agent_folder(
    app: AppHandle,
    webview: Webview,
    start: Option<String>,
) -> Result<Option<String>, String> {
    use tauri_plugin_dialog::DialogExt;
    own_ui_only(&app, &webview)?;
    let mut dialog = app
        .dialog()
        .file()
        .set_title("Folder the agent works in")
        .set_can_create_directories(true);
    if let Some(start) = start.filter(|s| !s.is_empty()) {
        dialog = dialog.set_directory(start);
    }
    let picked = tauri::async_runtime::spawn_blocking(move || dialog.blocking_pick_folder())
        .await
        .map_err(|e| e.to_string())?;
    Ok(picked
        .and_then(|p| p.into_path().ok())
        .map(|p| p.to_string_lossy().to_string()))
}

/// Save the first-run choice, or a change from Settings, and start (again).
/// Returns what happened to PATH.
#[tauri::command]
async fn start(app: AppHandle, webview: Webview, settings: Settings) -> Result<paths::PathSetup, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let settings = settings.validate()?;
    // A new hub to join is checked here too, whichever page asked, so no way
    // of saving it skips the check the place step makes.
    if let (Mode::Client, Some(hub)) = (&settings.mode, &settings.hub_url) {
        let saved = settings::load().and_then(|s| s.hub_url);
        if saved.as_deref() != Some(hub.as_str()) {
            if let Some(problem) = hub_check::problem(hub, MACHINE).await {
                return Err(problem);
            }
        }
    }
    if let Some(question) = settings::load().and_then(|saved| changed_trust(&saved, &settings)) {
        confirmed_here(&app, &webview, question.0, question.1, "Change").await?;
    }
    let from_room_ui = local_only(&app, &webview).is_err();
    settings::save(&settings)?;
    let setup = paths::link_bundled();
    app.state::<Supervisor>().set_pending_path(None);
    supervisor::restart(&app, settings);
    // The UI that asked restarts with everything else: show how starting goes.
    if from_room_ui {
        show_local(&app, "loading");
    }
    Ok(setup)
}

/// The question to put on this machine when `next` changes which hub the app
/// uses or where agents may start, which a page alone mustn't decide (see
/// `confirmed_here`); None for any other change (voice, usage stats).
fn changed_trust(saved: &Settings, next: &Settings) -> Option<(String, String)> {
    let restart = "Mycelium restarts to use it.";
    if saved.mode != next.mode || saved.hub_url != next.hub_url {
        let what = match (&next.mode, &next.hub_url) {
            (Mode::Client, Some(hub)) => format!("Use the hub at {hub}?"),
            _ => format!("Run rooms on this {MACHINE} again?"),
        };
        let then = match next.mode {
            Mode::Client => format!(
                "This {MACHINE}'s rooms are kept, but the app shows the other hub's, and its runner starts agents here for it.\n\n{restart}"
            ),
            Mode::Hub => format!("The app stops using the other hub.\n\n{restart}"),
        };
        return Some((what, then));
    }
    if saved.roots != next.roots {
        return Some((
            "Change where agents may start?".into(),
            format!("Agents started from Mycelium will be able to work in:\n{}\n\n{restart}", next.roots.join("\n")),
        ));
    }
    None
}

/// What's in the downloads list, for the title bar's button on its first
/// look; it's told again whenever the list changes (`downloads::announce`).
#[tauri::command]
fn downloads(app: AppHandle, webview: Webview) -> Result<Vec<downloads::Item>, String> {
    own_ui_only(&app, &webview)?;
    Ok(downloads::list())
}

/// Stop a download the app is fetching.
#[tauri::command]
fn download_cancel(app: AppHandle, webview: Webview, id: u64) -> Result<(), String> {
    own_ui_only(&app, &webview)?;
    downloads::cancel(&app, id)
}

/// Try a failed download again: a file is fetched again, the update checked
/// again (the person already said yes, so it carries on without asking).
#[tauri::command]
fn download_retry(app: AppHandle, webview: Webview, id: u64) -> Result<(), String> {
    own_ui_only(&app, &webview)?;
    downloads::retry(&app, id)
}

/// Show a finished download in the file manager.
#[tauri::command]
fn download_reveal(app: AppHandle, webview: Webview, id: u64) -> Result<(), String> {
    own_ui_only(&app, &webview)?;
    hub_files::reveal(&downloads::saved_path(id)?).map_err(|e| e.to_string())
}

/// Clear the finished and failed rows from the downloads list.
#[tauri::command]
fn downloads_clear(app: AppHandle, webview: Webview) -> Result<(), String> {
    own_ui_only(&app, &webview)?;
    downloads::clear(&app);
    Ok(())
}

/// Restart to update: install the update that's waiting, and restart into it.
#[tauri::command]
fn restart_to_update(app: AppHandle, webview: Webview) -> Result<(), String> {
    own_ui_only(&app, &webview)?;
    if !updates::is_ready() {
        return Err("There's no update waiting to install.".into());
    }
    updates::restart(app);
    Ok(())
}

/// Settings' Version section: the version running, the channel, and the
/// releases it can switch to (release candidates too, with `with_rc`).
#[derive(serde::Serialize)]
#[serde(rename_all = "camelCase")]
struct VersionsView {
    current: String,
    release_candidates: bool,
    releases: Vec<versions::Release>,
    /// Why the list is one kept from earlier, when GitHub couldn't be asked.
    note: Option<String>,
}

#[tauri::command]
async fn app_versions(
    app: AppHandle,
    webview: Webview,
    with_rc: bool,
) -> Result<VersionsView, String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let listed = versions::releases(with_rc).await?;
    Ok(VersionsView {
        current: app.package_info().version.to_string(),
        release_candidates: versions::channel() == versions::Channel::ReleaseCandidates,
        releases: listed.releases,
        note: listed.note,
    })
}

/// Whether updates offer release candidates too. Saved at once; no restart.
#[tauri::command]
fn set_update_channel(app: AppHandle, webview: Webview, release_candidates: bool) -> Result<(), String> {
    // Only which updates are offered: each one still asks before it installs.
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    versions::set_channel(if release_candidates {
        versions::Channel::ReleaseCandidates
    } else {
        versions::Channel::Stable
    })
}

/// Install the release tagged `tag`, older or newer, chosen in Settings.
#[tauri::command]
async fn switch_version(app: AppHandle, webview: Webview, tag: String) -> Result<(), String> {
    local_only(&app, &webview).or_else(|_| own_ui_only(&app, &webview))?;
    let now = app.package_info().version.to_string();
    confirmed_here(
        &app,
        &webview,
        format!("Switch Mycelium to {}?", tag.trim_start_matches('v')),
        format!("You have {now}. Mycelium downloads that release and restarts in it."),
        "Switch",
    )
    .await?;
    updates::switch(app, &tag).await
}

#[tauri::command]
fn terminal_open(
    app: AppHandle,
    webview: Webview,
    pane: Option<String>,
    cols: u16,
    rows: u16,
) -> Result<(), String> {
    local_only(&app, &webview)?;
    let pending = app.state::<Shell>().pending_pane.lock().unwrap().take();
    terminal::open(&app, pane.or(pending), cols, rows)
}

#[tauri::command]
fn terminal_write(app: AppHandle, webview: Webview, data: String) -> Result<(), String> {
    local_only(&app, &webview)?;
    terminal::write(&app, &data)
}

#[tauri::command]
fn terminal_resize(app: AppHandle, webview: Webview, cols: u16, rows: u16) -> Result<(), String> {
    local_only(&app, &webview)?;
    terminal::resize(&app, cols, rows)
}

#[tauri::command]
fn terminal_close(app: AppHandle, webview: Webview) -> Result<(), String> {
    local_only(&app, &webview)?;
    terminal::close(&app);
    Ok(())
}

/// The agents herdr is running, so the window can say when there are none
/// and when one is waiting for you. Runs in the background: herdr answers
/// over a socket, and the window asks again while it's open.
#[tauri::command]
async fn terminal_agents(
    app: AppHandle,
    webview: Webview,
) -> Result<Vec<terminal::Agent>, String> {
    local_only(&app, &webview)?;
    tauri::async_runtime::spawn_blocking(terminal::agents).await.map_err(|e| e.to_string())
}

// ── the app ─────────────────────────────────────────────────────────────────

/// The webview's own user agent on this platform, which the pages read to
/// name the machine and its keys.
#[cfg(target_os = "macos")]
const WEBVIEW_UA: &str =
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko)";
#[cfg(windows)]
const WEBVIEW_UA: &str =
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko)";
#[cfg(target_os = "linux")]
const WEBVIEW_UA: &str =
    "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/605.1.15 (KHTML, like Gecko)";

/// The main window. Its user agent ends in `MyceliumDesktop/<version>`, which
/// is how the room UI knows to offer links only the app can open (the
/// agents terminal, through `mycelium://terminal`).
fn main_window(app: &AppHandle) -> tauri::Result<tauri::WebviewWindow> {
    let ua = format!("{WEBVIEW_UA} MyceliumDesktop/{}", app.package_info().version);
    let builder = WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()));
    // A Mac has the menu bar's shortcuts; elsewhere scripts catch the keys.
    #[cfg(not(target_os = "macos"))]
    let builder = builder
        .initialization_script(zoom::keys_script())
        .initialization_script(close::keys_script());
    // A window WebKit draws on the CPU holds the page's endless animations still.
    #[cfg(target_os = "linux")]
    let builder = if motion::software_drawn_now() {
        builder.initialization_script(motion::page_script())
    } else {
        builder
    };
    // The title bar and background in the theme the UI last had, so a light
    // theme opens light; the computer's appearance before it ever said.
    let saved = window_theme::load();
    let builder = builder.initialization_script(window_theme::page_script(saved));
    let builder = match saved {
        Some(theme) => theme.build(builder),
        None => builder,
    };
    builder
        .title("Mycelium")
        .inner_size(1320.0, 860.0)
        .min_inner_size(720.0, 520.0)
        .user_agent(&ua)
        // Tauri's own drop handler (for files dropped from Finder) takes every
        // drag in the window, so the page's HTML5 drag and drop (board cards,
        // room folders, panels) never sees a drop. The UI listens for none of
        // Tauri's drop events, so the page gets them all.
        .disable_drag_drop_handler()
        .on_permission_request({
            let app = app.clone();
            move |webview, kind| media_permission(&app, &webview, kind)
        })
        // Every file the page saves goes through the app's downloads list.
        .on_download({
            let app = app.clone();
            move |_webview, event| downloads::on_download(&app, event)
        })
        // Every page load starts the page over, so it is told again whether
        // an update is available and what's in the downloads list, and put
        // back at the window's zoom.
        .on_page_load(|window, payload| {
            if payload.event() == tauri::webview::PageLoadEvent::Finished {
                updates::announce(&window);
                downloads::announce(&window);
                zoom::restore(window.app_handle());
            }
        })
        // The keyboard scripts' zoom steps, and ⌘W with no tab left to close,
        // arrive as navigations to an address that never resolves; each is
        // carried out and cancelled.
        .on_navigation({
            let app = app.clone();
            move |url| {
                // A `mycelium://` link the page follows (Open its terminal,
                // the Agents terminal, Update) is the app's own: handled here,
                // the same as one macOS hands over, and never loaded. Left to
                // WebKit it fails as an unsupported address, and handing it to
                // macOS can reach another copy of the app registered for the
                // scheme (a mounted disk image, an old build).
                if is_app_link(url) {
                    let app = app.clone();
                    let link = url.clone();
                    let _ = app.clone().run_on_main_thread(move || handle_link(&app, &link));
                    return false;
                }
                if close::is_close_address(url) {
                    let app = app.clone();
                    let _ = app.clone().run_on_main_thread(move || {
                        if let Some(window) = app.get_webview_window("main") {
                            let _ = window.close();
                        }
                    });
                    return false;
                }
                if !zoom::is_zoom_address(url) {
                    return may_load(&app, url);
                }
                if let Some(step) = zoom::from_navigation(url) {
                    let app = app.clone();
                    let _ = app.clone().run_on_main_thread(move || zoom::apply(&app, step));
                }
                false
            }
        })
        // A link the UI opens in a new tab (one out of the app, from chat or a
        // memory) goes to the default browser: the app never opens a second
        // web window of its own, and only web and mail links are passed on.
        .on_new_window(|url, _features| {
            if matches!(url.scheme(), "http" | "https" | "mailto") {
                let _ = paths::open(url.as_str().as_ref());
            }
            tauri::webview::NewWindowResponse::Deny
        })
        .build()
        .inspect(|window| {
            if saved.is_none() {
                window_theme::follow_system(window);
            }
        })
}

pub fn run() {
    // WebKitGTK's DMA-BUF renderer draws a blank window on some GPUs (NVIDIA's
    // driver among them) and in VMs; the person can still turn it back on.
    #[cfg(target_os = "linux")]
    if std::env::var_os("WEBKIT_DISABLE_DMABUF_RENDERER").is_none() {
        std::env::set_var("WEBKIT_DISABLE_DMABUF_RENDERER", "1");
    }
    let builder = tauri::Builder::default()
        // First, so a second launch (or a link opened while running) lands here.
        .plugin(tauri_plugin_single_instance::init(|app, _argv, _cwd| show_main(app)))
        .plugin(tauri_plugin_deep_link::init())
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_autostart::init(MacosLauncher::LaunchAgent, None))
        .plugin(tauri_plugin_updater::Builder::new().build());
    #[cfg(target_os = "macos")]
    let builder = builder.menu(app_menu);
    let app = builder
        // The tray's items, and on a Mac the menu bar's.
        .on_menu_event(on_menu_event)
        .manage(Shell::default())
        .manage(Supervisor::default())
        .manage(Terminal::default())
        .manage(zoom::Zoom::default())
        .invoke_handler(tauri::generate_handler![
            get_state,
            scan_agents,
            pick_folder,
            this_machine,
            choose_agent_folder,
            agent_screen,
            agent_session,
            agent_session_page,
            agent_usage,
            earlier_sessions,
            run_doctor,
            check_hub,
            herdr_integrations,
            get_model,
            save_model,
            get_experiences,
            get_hub_settings,
            add_experience,
            remove_experience,
            open_experience,
            get_autostart,
            set_autostart,
            open_room,
            open_log,
            widgets,
            open_widgets_config,
            links,
            save_link,
            set_window_theme,
            expect_sign_in,
            hub_files,
            hub_file_path,
            reveal_hub_file,
            reveal_path,
            start,
            downloads,
            download_cancel,
            download_retry,
            download_reveal,
            downloads_clear,
            restart_to_update,
            terminal_open,
            terminal_write,
            terminal_resize,
            terminal_close,
            terminal_agents,
            app_versions,
            set_update_channel,
            switch_version
        ])
        .setup(|app| {
            let handle = app.handle().clone();
            #[cfg(windows)]
            paths::clear_moved_aside();
            *app.state::<Shell>().local_base.lock().unwrap() = app_base(&handle);
            main_window(&handle)?;
            zoom::restore(&handle);
            build_tray(&handle)?;

            // macOS and the Windows installer register mycelium:// links with
            // the system; an AppImage has no installer, so it registers itself.
            #[cfg(target_os = "linux")]
            if let Err(e) = app.deep_link().register_all() {
                eprintln!("[mycelium] could not register mycelium:// links: {e}");
            }
            let links = handle.clone();
            app.deep_link().on_open_url(move |event| {
                for url in event.urls() {
                    handle_link(&links, &url);
                }
            });
            if let Ok(Some(urls)) = app.deep_link().get_current() {
                for url in urls {
                    handle_link(&handle, &url);
                }
            }

            if let Some(saved) = settings::load().and_then(|s| s.validate().ok()) {
                paths::link_bundled();
                supervisor::restart(&handle, saved);
            }
            // A look for an update once the app has settled, which asks only
            // if there is one; then a silent look every few hours, which the
            // room UI shows. Not in development, where every release is newer.
            if !cfg!(debug_assertions) {
                let later = handle.clone();
                std::thread::spawn(move || {
                    std::thread::sleep(std::time::Duration::from_secs(10));
                    updates::check(later.clone(), updates::Check::Launch);
                    loop {
                        std::thread::sleep(std::time::Duration::from_secs(6 * 60 * 60));
                        updates::check(later.clone(), updates::Check::Quiet);
                    }
                });
            }
            Ok(())
        })
        .on_window_event(|window, event| match (window.label(), event) {
            // Closing the main window hides it; the tray keeps the app and its agents.
            ("main", WindowEvent::CloseRequested { api, .. }) => {
                api.prevent_close();
                let _ = window.hide();
            }
            ("terminal", WindowEvent::Destroyed) => terminal::close(window.app_handle()),
            _ => {}
        })
        .build(tauri::generate_context!())
        .expect("error while building Mycelium");

    app.run(|app, event| match event {
        RunEvent::ExitRequested { api, code, .. } if code.is_none() => api.prevent_exit(),
        RunEvent::Exit => {
            app.state::<Supervisor>().stop();
            terminal::close(app);
        }
        #[cfg(target_os = "macos")]
        RunEvent::Reopen { .. } => show_main(app),
        _ => {}
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    fn saved() -> Settings {
        Settings {
            mode: Mode::Hub,
            hub_url: None,
            roots: vec!["/Users/you/code".into()],
            share_usage: false,
            voice: false,
            voice_model: Default::default(),
        }
    }

    #[test]
    fn a_save_from_settings_asks_on_the_machine_only_for_what_changes_trust() {
        // Voice and usage stats: nothing to ask.
        let quiet = Settings { voice: true, share_usage: true, ..saved() };
        assert!(changed_trust(&saved(), &quiet).is_none());
        // Another hub: named in the question.
        let elsewhere = Settings { mode: Mode::Client, hub_url: Some("https://hub.example.com".into()), ..saved() };
        let (title, _) = changed_trust(&saved(), &elsewhere).expect("asks");
        assert!(title.contains("https://hub.example.com"));
        // Wider folders for agents: listed in the question.
        let wider = Settings { roots: vec!["/".into()], ..saved() };
        let (_, message) = changed_trust(&saved(), &wider).expect("asks");
        assert!(message.contains("\n/\n"));
    }

    #[test]
    fn the_window_keeps_its_own_links_and_lets_pages_load() {
        for link in ["mycelium://terminal?pane=w3%3Ap1", "mycelium://terminal", "mycelium://update"] {
            assert!(is_app_link(&Url::parse(link).unwrap()), "{link}");
        }
        for page in ["http://127.0.0.1:3717/room/x", "https://example.com/", "tauri://localhost/terminal.html"] {
            assert!(!is_app_link(&Url::parse(page).unwrap()), "{page}");
        }
    }
}
