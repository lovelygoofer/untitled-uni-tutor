//! Lifetime of the bundled local backend (`backend/app/desktop.py`, #54).
//!
//! * Starts `backend/uut-backend(.exe)` from the app's resources with no console
//!   window. The data folder is passed in the environment, never an API key, and no
//!   secret is ever put on the command line.
//! * Reads its JSON progress lines from standard output; its log goes to
//!   `<data>/logs/backend.log`.
//! * Shows clear startup errors on the bundled startup page.
//! * Stops it by closing its standard input (it shuts down cleanly), then ends it if
//!   it is still running after a grace period. If this process dies, the pipe closes
//!   too, so the backend never outlives the app.

use std::fs::{self, File, OpenOptions};
use std::io::{BufRead, BufReader, Write};
use std::path::{Path, PathBuf};
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, Instant};

use serde::Serialize;
use tauri::{AppHandle, Manager, Url};

const DATA_DIR_NAME: &str = "UntitledUniTutor";
const DATA_DIR_ENV: &str = "UUT_DATA_DIR";
const STARTUP_TIMEOUT: Duration = Duration::from_secs(180);
const STOP_GRACE: Duration = Duration::from_secs(10);
const LOG_ROTATE_BYTES: u64 = 5 * 1024 * 1024;

#[derive(Clone, Serialize, Default)]
pub struct Status {
    /// "starting" | "migrating" | "ready" | "failed"
    pub state: String,
    pub message: String,
    pub url: Option<String>,
    pub data_dir: Option<String>,
    pub log_file: Option<String>,
}

#[derive(Default)]
pub struct Backend {
    status: Mutex<Status>,
    child: Mutex<Option<Child>>,
    stdin: Mutex<Option<ChildStdin>>,
    startup_url: Mutex<Option<Url>>,
    stopping: Mutex<bool>,
    generation: Mutex<u64>,
}

impl Backend {
    pub fn set_startup_url(&self, url: Url) {
        *self.startup_url.lock().unwrap() = Some(url);
    }

    fn set(&self, update: impl FnOnce(&mut Status)) {
        update(&mut self.status.lock().unwrap());
    }

    fn origin(&self) -> Option<Url> {
        let status = self.status.lock().unwrap();
        status.url.as_deref().and_then(|url| Url::parse(url).ok())
    }
}

#[tauri::command]
pub fn backend_status(state: tauri::State<'_, Backend>) -> Status {
    state.status.lock().unwrap().clone()
}

#[tauri::command]
pub fn retry_backend(app: AppHandle) {
    let failed = app.state::<Backend>().status.lock().unwrap().state == "failed";
    if failed {
        start(&app);
    }
}

/// The app's own bundled pages: `tauri://localhost` (Linux, macOS) or
/// `http(s)://tauri.localhost` (Windows). Known before any page has loaded.
fn is_app_page(url: &Url) -> bool {
    match url.scheme() {
        "tauri" => url.host_str() == Some("localhost"),
        "http" | "https" => url.host_str() == Some("tauri.localhost"),
        _ => false,
    }
}

/// Keep the window on the startup page and the local app; open other web links in
/// the user's browser instead of inside the app window.
pub fn allow_navigation(app: &AppHandle, url: &Url) -> bool {
    if is_app_page(url) {
        return true;
    }
    let backend = app.state::<Backend>();
    if let Some(origin) = backend.origin() {
        if url.scheme() == "http"
            && url.host_str() == Some("127.0.0.1")
            && url.port() == origin.port()
        {
            return true;
        }
    }
    open_externally(app, url);
    false
}

/// True for the app's own pages: the bundled startup page, or a page of the app served
/// by the running local backend outside `/api/` (API responses, including downloaded
/// course files, never count as app pages).
pub fn is_trusted_page(app: &AppHandle, url: &Url) -> bool {
    if is_app_page(url) {
        return true;
    }
    let Some(origin) = app.state::<Backend>().origin() else {
        return false;
    };
    url.scheme() == "http"
        && url.host_str() == Some("127.0.0.1")
        && url.port() == origin.port()
        && url.path() != "/api"
        && !url.path().starts_with("/api/")
}

/// Start the backend again if it was stopped (used when an update could not start
/// its installer after the backend had been stopped for it).
pub fn restart_if_stopped(app: &AppHandle) {
    let stopped = app.state::<Backend>().child.lock().unwrap().is_none();
    if stopped {
        start(app);
    }
}

/// Open a web link in the user's default browser (only http and https).
pub fn open_externally(_app: &AppHandle, url: &Url) {
    if matches!(url.scheme(), "https" | "http") {
        let _ = tauri_plugin_opener::open_url(url.as_str(), None::<&str>);
    }
}

fn data_dir(app: &AppHandle) -> Result<PathBuf, String> {
    if let Some(dir) = std::env::var_os(DATA_DIR_ENV).filter(|v| !v.is_empty()) {
        return Ok(PathBuf::from(dir));
    }
    app.path()
        .local_data_dir()
        .map(|dir| dir.join(DATA_DIR_NAME))
        .map_err(|e| format!("Could not find your local application data folder: {e}"))
}

fn backend_exe(app: &AppHandle) -> Result<PathBuf, String> {
    let name = if cfg!(windows) {
        "uut-backend.exe"
    } else {
        "uut-backend"
    };
    let dir = app
        .path()
        .resource_dir()
        .map_err(|e| format!("Could not find the app's files: {e}"))?;
    let exe = dir.join("backend").join(name);
    if exe.is_file() {
        Ok(exe)
    } else {
        Err(format!(
            "The app's backend is missing ({}). Reinstall Untitled Uni Tutor; your data is kept.",
            exe.display()
        ))
    }
}

fn open_log(data_dir: &Path) -> Result<(File, PathBuf), String> {
    let logs = data_dir.join("logs");
    fs::create_dir_all(&logs).map_err(|e| format!("Could not create {}: {e}", logs.display()))?;
    let log = logs.join("backend.log");
    if fs::metadata(&log)
        .map(|m| m.len() > LOG_ROTATE_BYTES)
        .unwrap_or(false)
    {
        let _ = fs::rename(&log, logs.join("backend.log.1"));
    }
    let file = OpenOptions::new()
        .create(true)
        .append(true)
        .open(&log)
        .map_err(|e| format!("Could not open {}: {e}", log.display()))?;
    Ok((file, log))
}

fn message_for_exit(code: Option<i32>) -> String {
    match code {
        Some(3) => "Untitled Uni Tutor is already running. Switch to its open window.".into(),
        Some(4) => "Your data was saved by a newer version of Untitled Uni Tutor. Install that \
                    version (or a later one) again; your data was not changed."
            .into(),
        Some(5) => "Your data could not be updated for this version. See the log for details; \
                    a copy from before the update is in the backups folder."
            .into(),
        _ => "The local backend stopped unexpectedly. See the log for details.".into(),
    }
}

pub fn start(app: &AppHandle) {
    let backend = app.state::<Backend>();
    *backend.stopping.lock().unwrap() = false;
    let generation = {
        let mut g = backend.generation.lock().unwrap();
        *g += 1;
        *g
    };
    backend.set(|s| {
        *s = Status {
            state: "starting".into(),
            message: "Starting Untitled Uni Tutor…".into(),
            ..Status::default()
        }
    });
    if let Err(message) = spawn(app, generation) {
        backend.set(|s| {
            s.state = "failed".into();
            s.message = message;
        });
    }
}

fn spawn(app: &AppHandle, generation: u64) -> Result<(), String> {
    let backend = app.state::<Backend>();
    let data = data_dir(app)?;
    fs::create_dir_all(&data).map_err(|e| format!("Could not create {}: {e}", data.display()))?;
    let (log, log_path) = open_log(&data)?;
    let mut stdout_log = log.try_clone().map_err(|e| e.to_string())?;
    backend.set(|s| {
        s.data_dir = Some(data.display().to_string());
        s.log_file = Some(log_path.display().to_string());
    });
    let exe = backend_exe(app)?;

    let mut command = Command::new(&exe);
    command
        .arg("--stdin-shutdown")
        .env(DATA_DIR_ENV, &data)
        .current_dir(&data)
        .stdin(Stdio::piped())
        .stdout(Stdio::piped())
        .stderr(Stdio::from(log));
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.creation_flags(CREATE_NO_WINDOW);
    }
    let mut child = command
        .spawn()
        .map_err(|e| format!("The local backend could not start: {e}"))?;
    let stdout = child.stdout.take().expect("stdout is piped");
    *backend.stdin.lock().unwrap() = child.stdin.take();
    *backend.child.lock().unwrap() = Some(child);

    // Progress lines from the backend.
    let reader_app = app.clone();
    thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            let _ = writeln!(stdout_log, "[desktop] {line}");
            let Ok(event) = serde_json::from_str::<serde_json::Value>(&line) else {
                continue;
            };
            let text = |key: &str| event.get(key).and_then(|v| v.as_str()).map(str::to_owned);
            let backend = reader_app.state::<Backend>();
            if *backend.generation.lock().unwrap() != generation {
                return;
            }
            match text("event").as_deref() {
                Some("migrating") => backend.set(|s| {
                    s.state = "migrating".into();
                    s.message =
                        "Updating your data for this version. A copy was saved first.".into();
                }),
                Some("ready") => backend.set(|s| {
                    s.state = "ready".into();
                    s.message = "Ready".into();
                    s.url = text("url");
                }),
                Some("error") => backend.set(|s| {
                    s.state = "failed".into();
                    s.message = text("message").unwrap_or_else(|| message_for_exit(None));
                }),
                _ => {}
            }
        }
        // Standard output closed: the backend has exited or is exiting.
        watch_exit(&reader_app, generation);
    });

    // Startup timeout.
    let timer_app = app.clone();
    thread::spawn(move || {
        let started = Instant::now();
        while started.elapsed() < STARTUP_TIMEOUT {
            thread::sleep(Duration::from_millis(250));
            let backend = timer_app.state::<Backend>();
            if *backend.generation.lock().unwrap() != generation {
                return;
            }
            let state = backend.status.lock().unwrap().state.clone();
            if state == "ready" || state == "failed" {
                return;
            }
        }
        let backend = timer_app.state::<Backend>();
        backend.set(|s| {
            s.state = "failed".into();
            s.message = "The local backend did not start in time. See the log for details.".into();
        });
        kill(&backend);
    });
    Ok(())
}

fn watch_exit(app: &AppHandle, generation: u64) {
    let backend = app.state::<Backend>();
    // Poll without holding the lock, so `stop` and `kill` are never blocked by it.
    let code = loop {
        {
            let mut guard = backend.child.lock().unwrap();
            match guard.as_mut().map(|c| c.try_wait()) {
                None => break None,
                Some(Ok(Some(status))) => {
                    *guard = None;
                    break status.code();
                }
                Some(Err(_)) => {
                    *guard = None;
                    break None;
                }
                Some(Ok(None)) => {}
            }
        }
        thread::sleep(Duration::from_millis(50));
    };
    if *backend.stopping.lock().unwrap() || *backend.generation.lock().unwrap() != generation {
        return;
    }
    let was_ready = {
        let mut status = backend.status.lock().unwrap();
        let was_ready = status.state == "ready";
        if status.state != "failed" || was_ready {
            status.state = "failed".into();
            status.message = message_for_exit(code);
        }
        was_ready
    };
    if was_ready {
        // The app page lost its backend: go back to the startup page, which explains.
        let startup = backend.startup_url.lock().unwrap().clone();
        if let (Some(window), Some(url)) = (app.get_webview_window("main"), startup) {
            let _ = window.navigate(url);
        }
    }
}

fn kill(backend: &Backend) {
    backend.stdin.lock().unwrap().take();
    if let Some(child) = backend.child.lock().unwrap().as_mut() {
        let _ = child.kill();
    }
}

/// Ask the backend to stop (close its standard input); end it after a grace period.
pub fn stop(app: &AppHandle) {
    let backend = app.state::<Backend>();
    *backend.stopping.lock().unwrap() = true;
    backend.stdin.lock().unwrap().take();
    let deadline = Instant::now() + STOP_GRACE;
    loop {
        {
            let mut guard = backend.child.lock().unwrap();
            match guard.as_mut() {
                None => return,
                Some(child) => match child.try_wait() {
                    Ok(Some(_)) | Err(_) => {
                        *guard = None;
                        return;
                    }
                    Ok(None) if Instant::now() >= deadline => {
                        let _ = child.kill();
                        let _ = child.wait();
                        *guard = None;
                        return;
                    }
                    Ok(None) => {}
                },
            }
        }
        thread::sleep(Duration::from_millis(100));
    }
}
