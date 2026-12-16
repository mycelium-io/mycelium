// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

//! Everything the app saves, in one list: files from a room, and its own update.
//!
//! The room UI draws the list behind a button in its title bar. The app tells
//! the page what's in it the way it tells it about an update (`announce`), and
//! the page asks for Cancel, Retry, Show in Finder, Clear and Restart to update
//! through commands only the app's own UI may call.
//!
//! A file the page saves comes here as the web view's download. One from the
//! app's own UI (a room's upload) is fetched by the app itself, so the list can
//! show its progress, cancel it and try it again; the web view's own download
//! of it is cancelled. Anything else (a zip the page builds, a settings
//! export) is the web view's to save, and the list shows it from start to
//! finish. Either way it lands in the Downloads folder under a name nothing
//! there has yet. When one finishes on a Mac, the Downloads stack in the Dock
//! bounces, the way it does for a browser's download.

use std::collections::HashMap;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::Mutex;

use futures_util::StreamExt;
use serde::Serialize;
use tauri::{AppHandle, Manager, Url, WebviewWindow};

/// What a row is.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Kind {
    File,
    Image,
    Update,
}

/// Where a row stands.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum State {
    Active,
    Done,
    Failed,
    /// An update, downloaded and checked, waiting for Restart to update.
    Ready,
}

/// Who is saving it, which decides what can be done with it.
#[derive(Clone, Debug)]
enum Source {
    /// The app fetches it from its own UI: it can be cancelled and tried again.
    Fetch(Url),
    /// The web view saves it: shown, but not cancelled or tried again.
    WebView,
    /// The app's update: tried again by checking again.
    Update,
}

/// One row of the list.
#[derive(Clone, Debug, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct Item {
    pub id: u64,
    pub kind: Kind,
    pub name: String,
    pub state: State,
    pub received: u64,
    pub total: Option<u64>,
    pub error: Option<String>,
    pub can_cancel: bool,
    pub can_retry: bool,
    #[serde(skip)]
    path: Option<PathBuf>,
    /// While the app fetches it, the `.download` file it's being written to.
    #[serde(skip)]
    part: Option<PathBuf>,
    #[serde(skip)]
    source: Source,
}

static ITEMS: Mutex<Vec<Item>> = Mutex::new(Vec::new());
static NEXT_ID: AtomicU64 = AtomicU64::new(1);
static FETCHES: Mutex<Option<HashMap<u64, tauri::async_runtime::JoinHandle<()>>>> = Mutex::new(None);

fn next_id() -> u64 {
    NEXT_ID.fetch_add(1, Ordering::SeqCst)
}

/// A file's kind, by its name.
fn kind_of(name: &str) -> Kind {
    let lower = name.to_ascii_lowercase();
    let image = [".png", ".jpg", ".jpeg", ".gif", ".webp", ".avif", ".svg", ".heic"];
    if image.iter().any(|ext| lower.ends_with(ext)) {
        Kind::Image
    } else {
        Kind::File
    }
}

/// A name to save under: only the last part of what was given, with nothing a
/// path could read as a folder, and never empty.
pub fn safe_name(name: &str) -> String {
    let last = name.rsplit(['/', '\\']).next().unwrap_or("").trim();
    let cleaned: String = last.chars().filter(|c| !c.is_control() && *c != ':').collect();
    let cleaned = cleaned.trim_start_matches('.').trim();
    if cleaned.is_empty() {
        "download".into()
    } else {
        cleaned.to_string()
    }
}

/// `dir/name`, or `name (1)`, `name (2)`… before the extension, whichever
/// nothing in `dir` has yet.
pub fn unique_path(dir: &Path, name: &str) -> PathBuf {
    let first = dir.join(name);
    if !first.exists() {
        return first;
    }
    let (stem, ext) = match name.rfind('.').filter(|i| *i > 0) {
        Some(i) => (&name[..i], &name[i..]),
        None => (name, ""),
    };
    (1..)
        .map(|n| dir.join(format!("{stem} ({n}){ext}")))
        .find(|p| !p.exists())
        .unwrap_or(first)
}

/// The file name a `Content-Disposition` header gives, preferring the
/// `filename*=UTF-8''…` form the hub sends.
pub fn disposition_name(header: &str) -> Option<String> {
    let mut plain = None;
    for part in header.split(';').map(str::trim) {
        if let Some(value) = part.strip_prefix("filename*=") {
            let encoded = value.splitn(3, '\'').nth(2).unwrap_or(value);
            return Some(percent_decode(encoded));
        }
        if let Some(value) = part.strip_prefix("filename=") {
            plain = Some(value.trim_matches('"').to_string());
        }
    }
    plain
}

fn percent_decode(text: &str) -> String {
    let bytes = text.as_bytes();
    let mut out = Vec::with_capacity(bytes.len());
    let mut i = 0;
    while i < bytes.len() {
        if bytes[i] == b'%' && i + 2 < bytes.len() {
            if let Ok(b) = u8::from_str_radix(&text[i + 1..i + 3], 16) {
                out.push(b);
                i += 3;
                continue;
            }
        }
        out.push(bytes[i]);
        i += 1;
    }
    String::from_utf8_lossy(&out).into_owned()
}

/// A name for a URL before its answer names it: the last part of its path.
fn url_name(url: &Url) -> String {
    // An upload's address ends `/<name>/raw`: the name is the part before.
    let last = url.path_segments().and_then(|mut s| s.rfind(|p| !p.is_empty() && *p != "raw"));
    safe_name(&percent_decode(last.unwrap_or("download")))
}

fn downloads_dir(app: &AppHandle) -> PathBuf {
    app.path().download_dir().unwrap_or_else(|_| crate::paths::home().join("Downloads"))
}

/// Change the row `id`, then tell the page.
fn update_row(app: &AppHandle, id: u64, change: impl FnOnce(&mut Item)) {
    if let Some(item) = ITEMS.lock().unwrap().iter_mut().find(|i| i.id == id) {
        change(item);
    }
    push(app);
}

/// The list as the page draws it.
pub fn list() -> Vec<Item> {
    ITEMS.lock().unwrap().clone()
}

/// Tell the page in `window` what's in the list. Called again on every page
/// load, since a load starts the page over.
pub fn announce(window: &WebviewWindow) {
    let items = serde_json::to_string(&list()).unwrap_or_else(|_| "[]".into());
    let _ = window.eval(format!(
        "window.__myceliumDownloads = {items}; \
         window.dispatchEvent(new CustomEvent('mycelium:downloads', {{ detail: window.__myceliumDownloads }}));"
    ));
}

fn push(app: &AppHandle) {
    if let Some(window) = app.get_webview_window("main") {
        announce(&window);
    }
}

// ── files ───────────────────────────────────────────────────────────────────

/// The main window's download handler. A file from the app's own UI is
/// fetched by the app instead (`false` cancels the web view's); anything else
/// the web view saves into the Downloads folder, and the list follows it.
pub fn on_download(app: &AppHandle, event: tauri::webview::DownloadEvent<'_>) -> bool {
    match event {
        tauri::webview::DownloadEvent::Requested { url, destination } => {
            if own_ui(app, &url) {
                fetch(app, url, None);
                return false;
            }
            let name = safe_name(&destination.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default());
            let path = unique_path(&downloads_dir(app), &name);
            *destination = path.clone();
            let id = next_id();
            ITEMS.lock().unwrap().insert(
                0,
                Item {
                    id,
                    kind: kind_of(&name),
                    name,
                    state: State::Active,
                    received: 0,
                    total: None,
                    error: None,
                    can_cancel: false,
                    can_retry: false,
                    path: Some(path),
                    part: None,
                    source: Source::WebView,
                },
            );
            push(app);
            true
        }
        tauri::webview::DownloadEvent::Finished { path, success, .. } => {
            let found = {
                let items = ITEMS.lock().unwrap();
                items
                    .iter()
                    .find(|i| matches!(i.source, Source::WebView) && i.state == State::Active && (path.is_none() || i.path == path))
                    .map(|i| (i.id, i.path.clone()))
            };
            if let Some((id, saved)) = found {
                let size = saved.as_deref().and_then(|p| std::fs::metadata(p).ok()).map(|m| m.len());
                update_row(app, id, |i| {
                    i.state = if success { State::Done } else { State::Failed };
                    i.error = (!success).then(|| "it couldn't be saved".to_string());
                    i.received = size.unwrap_or(0);
                    i.total = size;
                });
                if success {
                    if let Some(saved) = saved {
                        finished(&saved);
                    }
                }
            }
            true
        }
        _ => true,
    }
}

/// Whether `url` is the app's own UI, which the app can fetch itself.
fn own_ui(app: &AppHandle, url: &Url) -> bool {
    let ui = app.state::<crate::Shell>().ui_url.lock().unwrap().clone();
    matches!(url.scheme(), "http" | "https") && ui.is_some_and(|u| u.origin() == url.origin())
}

/// Fetch `url` into the Downloads folder as row `id` (a new row when `None`),
/// with its progress in the list.
fn fetch(app: &AppHandle, url: Url, id: Option<u64>) {
    let id = id.unwrap_or_else(|| {
        let id = next_id();
        let name = url_name(&url);
        ITEMS.lock().unwrap().insert(
            0,
            Item {
                id,
                kind: kind_of(&name),
                name,
                state: State::Active,
                received: 0,
                total: None,
                error: None,
                can_cancel: true,
                can_retry: false,
                path: None,
                part: None,
                source: Source::Fetch(url.clone()),
            },
        );
        id
    });
    update_row(app, id, |i| {
        i.state = State::Active;
        i.error = None;
        i.received = 0;
        i.can_cancel = true;
        i.can_retry = false;
    });
    let handle = app.clone();
    let task = tauri::async_runtime::spawn(async move {
        let result = fetch_into(&handle, id, &url).await;
        let mut saved = None;
        update_row(&handle, id, |i| match &result {
            Ok(path) => {
                i.state = State::Done;
                i.name = path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
                i.path = Some(path.clone());
                i.can_cancel = false;
                saved = Some(path.clone());
            }
            Err(why) => {
                i.state = State::Failed;
                i.error = Some(why.clone());
                i.can_cancel = false;
                i.can_retry = true;
            }
        });
        if let Some(saved) = saved {
            finished(&saved);
        }
        FETCHES.lock().unwrap().get_or_insert_with(HashMap::new).remove(&id);
    });
    FETCHES.lock().unwrap().get_or_insert_with(HashMap::new).insert(id, task);
}

/// The download itself: into a `.download` file beside where it'll land, moved
/// into place once it's whole.
async fn fetch_into(app: &AppHandle, id: u64, url: &Url) -> Result<PathBuf, String> {
    let client = crate::download::client(None, true)?;
    let token = app.state::<crate::supervisor::Supervisor>().launch_token().to_string();
    let response = client
        .get(url.clone())
        .header("x-mycelium-ui", token)
        .send()
        .await
        .map_err(|_| "the hub didn't answer".to_string())?;
    if !response.status().is_success() {
        return Err(format!("the hub said {}", response.status().as_u16()));
    }
    let name = response
        .headers()
        .get(reqwest::header::CONTENT_DISPOSITION)
        .and_then(|v| v.to_str().ok())
        .and_then(disposition_name)
        .map(|n| safe_name(&n))
        .unwrap_or_else(|| url_name(url));
    let total = response.content_length().filter(|t| *t > 0);
    update_row(app, id, |i| {
        i.kind = kind_of(&name);
        i.name = name.clone();
        i.total = total;
    });
    let dir = downloads_dir(app);
    let target = unique_path(&dir, &name);
    let part = target.with_file_name(format!("{}.download", target.file_name().unwrap_or_default().to_string_lossy()));
    let mut file = std::fs::File::create(&part).map_err(|e| format!("couldn't save it: {e}"))?;
    let marked = part.clone();
    update_row(app, id, move |i| i.part = Some(marked));
    let mut stream = response.bytes_stream();
    let mut received = 0u64;
    let mut shown = 0u64;
    while let Some(chunk) = stream.next().await {
        let chunk = match chunk {
            Ok(chunk) => chunk,
            Err(_) => {
                let _ = std::fs::remove_file(&part);
                return Err("the connection dropped".into());
            }
        };
        if let Err(e) = file.write_all(&chunk) {
            let _ = std::fs::remove_file(&part);
            return Err(format!("couldn't save it: {e}"));
        }
        received += chunk.len() as u64;
        // Tell the page about every percent, or every megabyte with no size.
        let mark = total.map_or(received >> 20, |t| received * 100 / t);
        if mark != shown {
            shown = mark;
            update_row(app, id, |i| i.received = received);
        }
    }
    drop(file);
    let target = unique_path(&dir, &name);
    std::fs::rename(&part, &target).map_err(|e| format!("couldn't save it: {e}"))?;
    update_row(app, id, |i| {
        i.received = received;
        i.total = Some(received);
        i.part = None;
    });
    Ok(target)
}

/// A file that has just landed in Downloads: marked as downloaded, the way a
/// browser marks it, and, on a Mac, the Dock's Downloads stack told, so it
/// bounces and shows the file.
fn finished(path: &Path) {
    #[cfg(target_os = "macos")]
    {
        let secs = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_secs())
            .unwrap_or(0);
        let _ = crate::paths::command("xattr")
            .args(["-w", "com.apple.quarantine", &format!("0081;{secs:x};Mycelium;")])
            .arg(path)
            .status();
        let literal = serde_json::to_string(&path.to_string_lossy()).unwrap_or_default();
        let script = format!(
            "ObjC.import('Foundation'); \
             $.NSDistributedNotificationCenter.defaultCenter\
             .postNotificationNameObject('com.apple.DownloadFileFinished', {literal});"
        );
        let _ = crate::paths::command("osascript").args(["-l", "JavaScript", "-e", &script]).spawn();
    }
    #[cfg(not(target_os = "macos"))]
    let _ = path;
}

// ── what the page asks ──────────────────────────────────────────────────────

/// Stop a download the app is fetching, and drop its row.
pub fn cancel(app: &AppHandle, id: u64) -> Result<(), String> {
    let fetching = matches!(row(id)?.source, Source::Fetch(_));
    if !fetching {
        return Err("This download can't be stopped.".into());
    }
    if let Some(task) = FETCHES.lock().unwrap().get_or_insert_with(HashMap::new).remove(&id) {
        task.abort();
    }
    // What it had saved so far, beside where it would have landed.
    if let Some(part) = row(id)?.part {
        let _ = std::fs::remove_file(part);
    }
    ITEMS.lock().unwrap().retain(|i| i.id != id);
    push(app);
    Ok(())
}

/// Try a failed row again: a file is fetched again, the update checked again.
pub fn retry(app: &AppHandle, id: u64) -> Result<(), String> {
    match row(id)?.source {
        Source::Fetch(url) => {
            fetch(app, url, Some(id));
            Ok(())
        }
        Source::Update => {
            crate::updates::check(app.clone(), crate::updates::Check::Retry);
            Ok(())
        }
        Source::WebView => Err("Save it from the page again.".into()),
    }
}

/// Where a finished file is, for Show in Finder.
pub fn saved_path(id: u64) -> Result<PathBuf, String> {
    let item = row(id)?;
    let path = item.path.filter(|_| item.state == State::Done).ok_or("It hasn't finished downloading.")?;
    if !path.exists() {
        return Err("It's no longer in Downloads.".into());
    }
    Ok(path)
}

/// Drop the finished and failed rows. A download still going, and an update
/// waiting to install, stay.
pub fn clear(app: &AppHandle) {
    ITEMS
        .lock()
        .unwrap()
        .retain(|i| i.state == State::Active || i.state == State::Ready || (i.kind == Kind::Update && i.state == State::Failed));
    push(app);
}

fn row(id: u64) -> Result<Item, String> {
    ITEMS.lock().unwrap().iter().find(|i| i.id == id).cloned().ok_or_else(|| "That download is gone.".into())
}

// ── the update ──────────────────────────────────────────────────────────────

/// The update's row, made the first time it's needed.
fn update_id(version: &str) -> u64 {
    let mut items = ITEMS.lock().unwrap();
    if let Some(item) = items.iter_mut().find(|i| i.kind == Kind::Update) {
        item.name = format!("Mycelium {version}");
        return item.id;
    }
    let id = next_id();
    items.insert(
        0,
        Item {
            id,
            kind: Kind::Update,
            name: format!("Mycelium {version}"),
            state: State::Active,
            received: 0,
            total: None,
            error: None,
            can_cancel: false,
            can_retry: false,
            path: None,
            part: None,
            source: Source::Update,
        },
    );
    id
}

/// How the update's download is going.
pub fn update_progress(app: &AppHandle, version: &str, received: u64, total: Option<u64>) {
    let id = update_id(version);
    update_row(app, id, |i| {
        i.state = State::Active;
        i.error = None;
        i.received = received;
        i.total = total;
        i.can_retry = false;
    });
}

/// The update's download stopped: `why`, with Retry.
pub fn update_failed(app: &AppHandle, version: &str, why: &str) {
    let id = update_id(version);
    update_row(app, id, |i| {
        i.state = State::Failed;
        i.error = Some(why.to_string());
        i.can_retry = true;
    });
}

/// The update is downloaded and checked: Restart to update.
pub fn update_ready(app: &AppHandle, version: &str) {
    let id = update_id(version);
    update_row(app, id, |i| {
        i.state = State::Ready;
        i.error = None;
        i.received = i.total.unwrap_or(i.received);
    });
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_name_to_save_under_never_reaches_a_folder() {
        assert_eq!(safe_name("report.pdf"), "report.pdf");
        assert_eq!(safe_name("../../etc/passwd"), "passwd");
        assert_eq!(safe_name("C:\\Users\\x\\a.png"), "a.png");
        assert_eq!(safe_name(".hidden"), "hidden");
        assert_eq!(safe_name(""), "download");
        assert_eq!(safe_name("a:b.txt"), "ab.txt");
    }

    #[test]
    fn a_taken_name_gets_a_number_before_its_extension() {
        let dir = std::env::temp_dir().join(format!("mycelium-downloads-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        std::fs::write(dir.join("a.png"), "x").unwrap();
        std::fs::write(dir.join("a (1).png"), "x").unwrap();
        assert_eq!(unique_path(&dir, "a.png"), dir.join("a (2).png"));
        assert_eq!(unique_path(&dir, "b.png"), dir.join("b.png"));
        std::fs::write(dir.join("notes"), "x").unwrap();
        assert_eq!(unique_path(&dir, "notes"), dir.join("notes (1)"));
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn the_hubs_file_name_is_read_from_its_answer() {
        assert_eq!(
            disposition_name("attachment; filename*=UTF-8''checkout%20flow.png").as_deref(),
            Some("checkout flow.png")
        );
        assert_eq!(disposition_name("inline; filename=\"plan.pdf\"").as_deref(), Some("plan.pdf"));
        assert_eq!(disposition_name("attachment").as_deref(), None);
    }

    #[test]
    fn an_images_kind_is_told_by_its_name() {
        assert_eq!(kind_of("shot.PNG"), Kind::Image);
        assert_eq!(kind_of("plan.pdf"), Kind::File);
    }
}
