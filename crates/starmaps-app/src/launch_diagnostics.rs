//! Small, local diagnostics for Finder/Dock launches, whose stderr is hidden.
use std::{
    fs::File,
    io::Write,
    path::Path,
    sync::{Mutex, OnceLock},
    time::{Instant, SystemTime, UNIX_EPOCH},
};
struct Log {
    file: Mutex<File>,
    started: Instant,
}
static LOG: OnceLock<Option<Log>> = OnceLock::new();
pub fn start() {
    let exe = std::env::current_exe().ok();
    let bundled = exe.as_ref().is_some_and(|p| {
        p.ancestors()
            .any(|a| a.extension().is_some_and(|s| s == "app"))
    });
    if !bundled {
        return;
    }
    LOG.get_or_init(|| {
        let home = std::env::var_os("HOME")?;
        let folder = std::path::PathBuf::from(home).join("Library/Logs/Starmaps");
        std::fs::create_dir_all(&folder).ok()?;
        let stamp = SystemTime::now().duration_since(UNIX_EPOCH).ok()?.as_secs();
        let file = std::fs::OpenOptions::new()
            .create(true)
            .append(true)
            .open(folder.join(format!("launch-{stamp}-{}.jsonl", std::process::id())))
            .ok()?;
        Some(Log {
            file: Mutex::new(file),
            started: Instant::now(),
        })
    });
    event("launch", None);
    event("working_directory", std::env::current_dir().ok().as_deref());
    event("executable", exe.as_deref());
}
pub fn event(phase: &str, path: Option<&Path>) {
    let Some(Some(log)) = LOG.get() else {
        return;
    };
    if let Ok(mut file) = log.file.lock() {
        let record = serde_json::json!({"pid":std::process::id(),"elapsed_ms":log.started.elapsed().as_millis(),"phase":phase,"path":path});
        let _ = writeln!(file, "{record}");
    }
}
