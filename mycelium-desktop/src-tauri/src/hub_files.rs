// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 Mycelium Contributors

//! A hub file's place on this computer, for Copy path and Show in Finder.
//!
//! The page names a file by what it is (a room and a memory's key, or a room
//! and an upload's hash), never by a path, and the app works the path out from
//! the hub's data folder, which only the supervisor reports (`files_dir`, set
//! when the hub's files are on this computer). A path is only ever given for a
//! file that is there and inside that folder, so no name can reach outside it.

use std::path::{Path, PathBuf};

use serde::Deserialize;

/// A file the hub keeps, as the page names it.
#[derive(Debug, Deserialize)]
#[serde(tag = "kind", rename_all = "lowercase")]
pub enum HubFile {
    /// A memory: `rooms/<room>/<key>.md`.
    Memory { room: String, key: String },
    /// An upload's stored bytes: `rooms/<room>/uploads/.blobs/<sha256>`.
    Upload { room: String, sha256: String },
}

/// Why there's no path to give.
pub const REMOTE: &str = "The hub is on another computer, so this file has no path here.";
const MISSING: &str = "This file isn't on this computer's hub.";

/// Each part of a room name or a memory key: a plain name, never empty, `.`
/// or `..`, and nothing a path could read as a separator or a drive.
fn plain(part: &str) -> bool {
    !part.is_empty()
        && part != "."
        && part != ".."
        && !part.contains(['\\', ':', '\0'])
        && !part.starts_with('~')
}

fn relative(file: &HubFile) -> Option<PathBuf> {
    match file {
        HubFile::Memory { room, key } => {
            let key = key.trim_end_matches(".md");
            if !plain(room) || room.contains('/') || !key.split('/').all(plain) {
                return None;
            }
            let mut path = PathBuf::from("rooms").join(room);
            for part in key.split('/') {
                path.push(part);
            }
            path.set_file_name(format!("{}.md", path.file_name()?.to_string_lossy()));
            Some(path)
        }
        HubFile::Upload { room, sha256 } => {
            let hex = sha256.len() == 64 && sha256.bytes().all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase());
            if !plain(room) || room.contains('/') || !hex {
                return None;
            }
            Some(PathBuf::from("rooms").join(room).join("uploads").join(".blobs").join(sha256))
        }
    }
}

/// The file's path on this computer: inside `files_dir` once every link is
/// followed, and there. `files_dir` is `None` when the hub's files aren't here.
pub fn resolve(files_dir: Option<&Path>, file: &HubFile) -> Result<PathBuf, String> {
    let root = files_dir.ok_or(REMOTE)?;
    let rel = relative(file).ok_or(MISSING)?;
    let root = root.canonicalize().map_err(|_| MISSING)?;
    let path = root.join(rel).canonicalize().map_err(|_| MISSING)?;
    if !path.starts_with(&root) || !path.is_file() {
        return Err(MISSING.into());
    }
    Ok(path)
}

/// Why a path a message names can't be shown.
pub const NOT_HERE: &str = "There's no such file on this computer.";

/// A file or folder a message names, for Show in folder: absolute, or under
/// `~/`, and there once every link is followed. Unlike a hub file it can be
/// anywhere, since it's only ever shown in the file manager, never opened: the
/// text that names it may come from anyone in the room.
pub fn local(path: &str, home: &Path) -> Result<PathBuf, String> {
    if path.contains('\0') {
        return Err(NOT_HERE.into());
    }
    let full = match path.strip_prefix("~/") {
        Some(rest) => home.join(rest),
        None => PathBuf::from(path),
    };
    if !full.is_absolute() {
        return Err(NOT_HERE.into());
    }
    full.canonicalize().map_err(|_| NOT_HERE.into())
}

/// What the file manager is called here, for the action's name.
pub fn file_manager() -> &'static str {
    if cfg!(target_os = "macos") {
        "Finder"
    } else if cfg!(windows) {
        "Explorer"
    } else {
        "File Manager"
    }
}

/// Show `path` in the file manager, selected where the platform can.
pub fn reveal(path: &Path) -> std::io::Result<()> {
    #[cfg(target_os = "macos")]
    {
        crate::paths::command("open").arg("-R").arg(path).spawn().map(|_| ())
    }
    #[cfg(windows)]
    {
        let mut select = std::ffi::OsString::from("/select,");
        select.push(path);
        crate::paths::command("explorer").arg(select).spawn().map(|_| ())
    }
    #[cfg(not(any(target_os = "macos", windows)))]
    {
        // Most Linux file managers can't be told to select a file; open its
        // folder. A folder is opened itself. Either way what opens is a folder,
        // so the file manager answers, never whatever runs the file.
        let folder = if path.is_dir() { path } else { path.parent().unwrap_or(path) };
        crate::paths::open(folder.as_os_str())
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs;

    /// A fresh folder of its own, under the system's temporary folder.
    fn tempdir(name: &str) -> PathBuf {
        let dir = std::env::temp_dir().join(format!(
            "mycelium-hub-files-{name}-{}-{}",
            std::process::id(),
            std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).unwrap().as_nanos()
        ));
        fs::create_dir_all(&dir).unwrap();
        dir
    }

    /// A hub's data folder with one memory and one upload in a room.
    fn hub() -> PathBuf {
        let root = tempdir("hub").join("data");
        fs::create_dir_all(root.join("rooms/dependencies/work")).unwrap();
        fs::write(root.join("rooms/dependencies/work/add-search.md"), "x").unwrap();
        fs::create_dir_all(root.join("rooms/dependencies/uploads/.blobs")).unwrap();
        fs::write(root.join("rooms/dependencies/uploads/.blobs").join("a".repeat(64)), "x").unwrap();
        root
    }

    fn memory(room: &str, key: &str) -> HubFile {
        HubFile::Memory { room: room.into(), key: key.into() }
    }

    #[test]
    fn a_memory_and_an_upload_on_a_local_hub_have_their_paths() {
        let root = hub();
        let real = root.canonicalize().unwrap();
        assert_eq!(
            resolve(Some(&root), &memory("dependencies", "work/add-search")).unwrap(),
            real.join("rooms/dependencies/work/add-search.md")
        );
        let upload = HubFile::Upload { room: "dependencies".into(), sha256: "a".repeat(64) };
        assert_eq!(
            resolve(Some(&root), &upload).unwrap(),
            real.join("rooms/dependencies/uploads/.blobs").join("a".repeat(64))
        );
    }

    #[test]
    fn a_remote_hub_gives_no_path_and_says_why() {
        assert_eq!(resolve(None, &memory("dependencies", "work/add-search")).unwrap_err(), REMOTE);
    }

    #[test]
    fn no_name_reaches_outside_the_data_folder() {
        let root = hub();
        fs::write(root.parent().unwrap().join("secret.md"), "x").ok();
        for (room, key) in [
            ("dependencies", "../../secret"),
            ("..", "secret"),
            ("dependencies", "/etc/passwd"),
            ("dependencies", "work\\..\\..\\secret"),
            ("dependencies", "~/secret"),
            ("dependencies/../..", "secret"),
            ("dependencies", "work/missing"),
        ] {
            assert!(resolve(Some(&root), &memory(room, key)).is_err(), "{room} {key}");
        }
        let bad = HubFile::Upload { room: "dependencies".into(), sha256: "../../secret".into() };
        assert!(resolve(Some(&root), &bad).is_err());
    }

    #[cfg(unix)]
    #[test]
    fn a_link_out_of_the_data_folder_is_refused() {
        let root = hub();
        let outside = tempdir("outside");
        fs::write(outside.join("elsewhere.md"), "x").unwrap();
        std::os::unix::fs::symlink(outside.join("elsewhere.md"), root.join("rooms/dependencies/link.md")).unwrap();
        assert!(resolve(Some(&root), &memory("dependencies", "link")).is_err());
    }

    #[test]
    fn a_path_a_message_names_is_found_when_it_is_there() {
        let root = tempdir("local");
        fs::create_dir_all(root.join("build")).unwrap();
        fs::write(root.join("build/gallery.html"), "x").unwrap();
        let real = root.canonicalize().unwrap();
        let file = root.join("build/gallery.html");
        assert_eq!(local(file.to_str().unwrap(), Path::new("/")).unwrap(), real.join("build/gallery.html"));
        assert_eq!(local("~/build/gallery.html", &root).unwrap(), real.join("build/gallery.html"));
        assert_eq!(local("~/build", &root).unwrap(), real.join("build"));
    }

    #[test]
    fn a_relative_missing_or_odd_path_is_refused() {
        let root = tempdir("local-refused");
        for path in ["build/gallery.html", "~/nothing-here", "/no/such/file", "", "~", "/tmp\0/x"] {
            assert_eq!(local(path, &root), Err(NOT_HERE.to_string()), "{path:?}");
        }
    }
}
