use std::path::{Path, PathBuf};

pub fn media_settings() -> Option<PathBuf> {
    std::path::absolute(data_dir()?.join("media-inputs.json")).ok()
}

pub fn data_dir() -> Option<PathBuf> {
    if let Some(p) = std::env::var_os("MYME_DATA_DIR") {
        return Some(PathBuf::from(p));
    }
    #[cfg(target_os = "macos")]
    {
        std::env::var_os("HOME").map(|h| PathBuf::from(h).join("Library/Application Support/MyMe"))
    }
    #[cfg(target_os = "windows")]
    {
        std::env::var_os("LOCALAPPDATA").map(|h| PathBuf::from(h).join("MyMe"))
    }
    #[cfg(not(any(target_os = "macos", target_os = "windows")))]
    {
        std::env::var_os("XDG_DATA_HOME")
            .map(PathBuf::from)
            .or_else(|| std::env::var_os("HOME").map(|h| PathBuf::from(h).join(".local/share")))
            .map(|p| p.join("MyMe"))
    }
}

pub fn root() -> Option<PathBuf> {
    if let Some(p) = std::env::var_os("MYME_HOME") {
        let p = PathBuf::from(p);
        if p.join("engine/worker.py").is_file() {
            return Some(p);
        }
    }
    let exe = std::env::current_exe().ok()?;
    if let Some(contents) = exe.parent().and_then(Path::parent) {
        let resources = contents.join("Resources");
        if resources.join("engine/worker.py").is_file() {
            return Some(resources);
        }
    }
    for path in exe.ancestors() {
        if path.join("engine/worker.py").is_file() {
            return Some(path.to_path_buf());
        }
    }
    let local = std::env::current_dir().ok()?;
    local.join("engine/worker.py").is_file().then_some(local)
}
pub fn python(root: &Path) -> Option<PathBuf> {
    if let Some(p) = std::env::var_os("MYME_PYTHON") {
        return Some(PathBuf::from(p));
    }
    #[cfg(target_os = "windows")]
    let rel = "Scripts/python.exe";
    #[cfg(not(target_os = "windows"))]
    let rel = "bin/python";
    let mut candidates = Vec::new();
    let data = std::env::var_os("MYME_DATA_DIR")
        .map(PathBuf::from)
        .or_else(crate::paths::data_dir);
    if let Some(p) = data {
        candidates.push(p.join("private/venv").join(rel));
    }
    candidates.push(root.join("engine/.venv").join(rel));
    candidates.into_iter().find(|p| p.is_file())
}
