//! Automatic updates for the desktop app.
//!
//! * Uses the official Tauri updater plugin. Release metadata (`latest.json`) comes from
//!   the endpoint built into this copy of the app (normally the project's latest GitHub
//!   Release). Every downloaded installer is checked against the public key built into
//!   the app before anything runs; an update that doesn't verify is discarded.
//! * Builds made without an updater key (development, pull-request CI) don't check for
//!   updates at all, and say so in Settings.
//! * Checks quietly in the background a little after startup and twice a day while
//!   the app is open. A failed check never interrupts the user; Settings explains it.
//! * Nothing is downloaded or installed until the user chooses "Download and install".
//!   Installing stops the local backend cleanly first (so the database is closed), then
//!   hands over to the installer, which replaces only the program files. The user's data
//!   folder (`%LOCALAPPDATA%\UntitledUniTutor`) is never touched by an update.
//! * After the restart, the app reports whether the update was installed.

use std::fs;
use std::path::PathBuf;
use std::sync::Mutex;
use std::thread;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use serde::{Deserialize, Serialize};
use tauri::{AppHandle, Manager, Url, Webview};
use tauri_plugin_updater::{Update, UpdaterExt};

use crate::backend;

const FIRST_CHECK_DELAY: Duration = Duration::from_secs(20);
const CHECK_INTERVAL: Duration = Duration::from_secs(12 * 60 * 60);
const CHECK_TIMEOUT: Duration = Duration::from_secs(30);
/// A download that receives nothing for this long is treated as interrupted.
const DOWNLOAD_STALL_TIMEOUT: Duration = Duration::from_secs(60);
const POSTPONE_FOR: Duration = Duration::from_secs(3 * 24 * 60 * 60);
const PREFERENCES_FILE: &str = "updates.json";

/// What the app page shows. Field names are camelCase for JavaScript.
#[derive(Clone, Serialize, Default, Debug)]
#[serde(rename_all = "camelCase")]
pub struct UpdateStatus {
    /// `disabled`, `idle`, `checking`, `upToDate`, `available`, `downloading`,
    /// `installing` or `error`.
    pub state: String,
    pub current_version: String,
    pub available_version: Option<String>,
    pub notes: Option<String>,
    pub published: Option<String>,
    pub downloaded: u64,
    pub total: Option<u64>,
    pub error: Option<UpdateError>,
    /// Unix seconds of the last finished check (successful or not).
    pub last_checked: Option<u64>,
    /// The user chose "Later" for the available version; the banner stays hidden.
    pub postponed: bool,
    /// Result of an update started before the last restart, until the user dismisses it.
    pub outcome: Option<UpdateOutcome>,
}

#[derive(Clone, Serialize, Debug)]
#[serde(rename_all = "camelCase")]
pub struct UpdateError {
    /// `check`, `download`, `verify` or `install`.
    pub stage: String,
    pub message: String,
    /// The check was automatic: show it in Settings only, never as an interruption.
    pub background: bool,
}

#[derive(Clone, Serialize, Deserialize, Debug, PartialEq)]
#[serde(rename_all = "camelCase")]
pub struct UpdateOutcome {
    /// `updated` or `notInstalled`.
    pub kind: String,
    pub from: String,
    pub to: String,
}

/// Remembered across restarts in the app's config folder (not the data folder).
#[derive(Serialize, Deserialize, Default, Debug)]
#[serde(rename_all = "camelCase")]
struct Preferences {
    postponed_version: Option<String>,
    postponed_until: Option<u64>,
    /// Set just before the installer starts; read once on the next launch.
    pending_from: Option<String>,
    pending_to: Option<String>,
}

#[derive(Default)]
pub struct Updater {
    status: Mutex<UpdateStatus>,
    update: Mutex<Option<Update>>,
    busy: Mutex<bool>,
}

impl Updater {
    fn set(&self, change: impl FnOnce(&mut UpdateStatus)) {
        change(&mut self.status.lock().unwrap());
    }

    fn snapshot(&self) -> UpdateStatus {
        self.status.lock().unwrap().clone()
    }

    /// Claim the single update job; false if a check or install is already running.
    fn claim(&self) -> bool {
        let mut busy = self.busy.lock().unwrap();
        if *busy {
            return false;
        }
        *busy = true;
        true
    }

    fn release(&self) {
        *self.busy.lock().unwrap() = false;
    }
}

/// True when this build was made with an updater key and endpoint.
pub fn configured(app: &AppHandle) -> bool {
    app.config().plugins.0.contains_key("updater")
}

fn now() -> u64 {
    SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|d| d.as_secs())
        .unwrap_or(0)
}

fn preferences_path(app: &AppHandle) -> Option<PathBuf> {
    app.path()
        .app_config_dir()
        .ok()
        .map(|dir| dir.join(PREFERENCES_FILE))
}

fn load_preferences(app: &AppHandle) -> Preferences {
    preferences_path(app)
        .and_then(|path| fs::read_to_string(path).ok())
        .and_then(|text| serde_json::from_str(&text).ok())
        .unwrap_or_default()
}

fn save_preferences(app: &AppHandle, preferences: &Preferences) {
    let Some(path) = preferences_path(app) else {
        return;
    };
    if let Some(parent) = path.parent() {
        let _ = fs::create_dir_all(parent);
    }
    if let Ok(text) = serde_json::to_string_pretty(preferences) {
        let temporary = path.with_extension("json.tmp");
        if fs::write(&temporary, text).is_ok() {
            let _ = fs::rename(&temporary, &path);
        }
    }
}

fn is_postponed(preferences: &Preferences, version: &str) -> bool {
    preferences.postponed_version.as_deref() == Some(version)
        && preferences
            .postponed_until
            .is_some_and(|until| until > now())
}

/// Set up state at launch: work out whether an update started before the restart was
/// installed, then schedule the background checks.
pub fn init(app: &AppHandle) {
    let current = app.package_info().version.to_string();
    let updater = app.state::<Updater>();
    let enabled = configured(app);
    let mut preferences = load_preferences(app);
    let outcome = match (
        preferences.pending_from.take(),
        preferences.pending_to.take(),
    ) {
        (Some(from), Some(to)) => {
            save_preferences(app, &preferences);
            let kind = if current == to {
                "updated"
            } else {
                "notInstalled"
            };
            Some(UpdateOutcome {
                kind: kind.into(),
                from,
                to,
            })
        }
        _ => None,
    };
    updater.set(|s| {
        *s = UpdateStatus {
            state: if enabled { "idle" } else { "disabled" }.into(),
            current_version: current,
            outcome,
            ..UpdateStatus::default()
        }
    });
    if !enabled {
        return;
    }
    let app = app.clone();
    thread::spawn(move || {
        thread::sleep(FIRST_CHECK_DELAY);
        loop {
            tauri::async_runtime::block_on(check(&app, true));
            thread::sleep(CHECK_INTERVAL);
        }
    });
}

/// A short, user-facing reason for a failed check or download. Details go to the log.
fn describe(error: &tauri_plugin_updater::Error) -> (String, String) {
    use tauri_plugin_updater::Error as E;
    match error {
        E::Minisign(_)
        | E::Base64(_)
        | E::SignatureUtf8(_)
        | E::SignedVersionMismatch { .. }
        | E::MissingSignedVersion => (
            "verify".into(),
            "The downloaded update could not be verified, so it was not installed. \
             Nothing on this computer was changed."
                .into(),
        ),
        E::ReleaseNotFound => (
            "check".into(),
            "The update service has no release information right now. \
             You can keep using the app as normal."
                .into(),
        ),
        E::Reqwest(e) if e.is_decode() => (
            "check".into(),
            "The update service sent information this version can't read. \
             You can keep using the app as normal; try again later."
                .into(),
        ),
        E::Serialization(_) | E::Semver(_) | E::TargetNotFound(_) | E::TargetsNotFound(_) => (
            "check".into(),
            "The update service sent information this version can't read. \
             You can keep using the app as normal; try again later."
                .into(),
        ),
        _ => (
            "check".into(),
            "Couldn't reach the update service. Check your internet connection; \
             you can keep using the app as normal."
                .into(),
        ),
    }
}

fn build_updater(app: &AppHandle) -> Result<tauri_plugin_updater::Updater, String> {
    let stop_handle = app.clone();
    app.updater_builder()
        .timeout(CHECK_TIMEOUT)
        .configure_client(|client| client.read_timeout(DOWNLOAD_STALL_TIMEOUT))
        // Windows closes this app to run the installer: stop the backend first so the
        // database is closed cleanly and no program file is in use.
        .on_before_exit(move || backend::stop(&stop_handle))
        .build()
        .map_err(|e| e.to_string())
}

/// Claim the update job for a check and show "checking"; false if updates are off or
/// a check or installation is already running.
fn begin_check(app: &AppHandle) -> bool {
    let updater_state = app.state::<Updater>();
    if updater_state.snapshot().state == "disabled" || !updater_state.claim() {
        return false;
    }
    updater_state.set(|s| {
        s.state = "checking".into();
        s.error = None;
    });
    true
}

/// Look for a newer published version. `background` checks never raise an interruption.
pub async fn check(app: &AppHandle, background: bool) {
    if begin_check(app) {
        run_check(app, background).await;
    }
}

async fn run_check(app: &AppHandle, background: bool) {
    let updater_state = app.state::<Updater>();
    let result = match build_updater(app) {
        Ok(updater) => updater.check().await.map_err(|e| {
            eprintln!("[updater] check failed: {e}");
            let (stage, message) = describe(&e);
            UpdateError {
                stage,
                message,
                background,
            }
        }),
        Err(e) => {
            eprintln!("[updater] not available: {e}");
            Err(UpdateError {
                stage: "check".into(),
                message: "Updates aren't available in this copy of the app.".into(),
                background,
            })
        }
    };
    let preferences = load_preferences(app);
    match result {
        Ok(Some(update)) => {
            let version = update.version.clone();
            let postponed = is_postponed(&preferences, &version);
            updater_state.set(|s| {
                s.state = "available".into();
                s.available_version = Some(version);
                s.notes = update.body.clone().filter(|n| !n.trim().is_empty());
                s.published = update.date.map(|d| d.to_string());
                s.postponed = postponed;
                s.downloaded = 0;
                s.total = None;
            });
            *updater_state.update.lock().unwrap() = Some(update);
        }
        Ok(None) => {
            updater_state.set(|s| {
                s.state = "upToDate".into();
                s.available_version = None;
                s.notes = None;
                s.published = None;
                s.postponed = false;
            });
            *updater_state.update.lock().unwrap() = None;
        }
        Err(error) => {
            // Keep showing an update found earlier; only record why this check failed.
            updater_state.set(|s| {
                s.state = if s.available_version.is_some() {
                    "available".into()
                } else {
                    "error".into()
                };
                s.error = Some(error);
            });
        }
    }
    updater_state.set(|s| s.last_checked = Some(now()));
    updater_state.release();
}

/// Download, verify and install the update the user confirmed.
async fn install(app: AppHandle) {
    let updater_state = app.state::<Updater>();
    let Some(update) = updater_state.update.lock().unwrap().clone() else {
        updater_state.release();
        return;
    };
    updater_state.set(|s| {
        s.state = "downloading".into();
        s.error = None;
        s.downloaded = 0;
        s.total = None;
    });
    let progress_state = app.clone();
    let downloaded = update
        .download(
            move |chunk, total| {
                progress_state.state::<Updater>().set(|s| {
                    s.downloaded += chunk as u64;
                    s.total = total;
                });
            },
            || {},
        )
        .await;
    let fail = |stage: String, message: String| {
        updater_state.set(|s| {
            s.state = "available".into();
            s.error = Some(UpdateError {
                stage,
                message,
                background: false,
            });
        });
        updater_state.release();
    };
    let bytes = match downloaded {
        Ok(bytes) => bytes,
        Err(e) => {
            eprintln!("[updater] download failed: {e}");
            let (stage, message) = match describe(&e) {
                (stage, message) if stage == "verify" => (stage, message),
                _ => (
                    "download".into(),
                    "The download was interrupted, so nothing was installed. \
                     Your app and data are unchanged; you can try again."
                        .into(),
                ),
            };
            fail(stage, message);
            return;
        }
    };
    updater_state.set(|s| s.state = "installing".into());
    let current = app.package_info().version.to_string();
    let mut preferences = load_preferences(&app);
    preferences.pending_from = Some(current);
    preferences.pending_to = Some(update.version.clone());
    save_preferences(&app, &preferences);

    // On Windows this does not return on success: the app exits and the installer
    // runs, then reopens the app.
    if let Err(e) = update.install(&bytes) {
        eprintln!("[updater] install failed: {e}");
        let mut preferences = load_preferences(&app);
        preferences.pending_from = None;
        preferences.pending_to = None;
        save_preferences(&app, &preferences);
        // The backend may already have been stopped for the installer.
        backend::restart_if_stopped(&app);
        let (stage, message) = match describe(&e) {
            (stage, message) if stage == "verify" => (stage, message),
            _ => (
                "install".into(),
                "The update could not be installed. Your app and data are unchanged; \
                 you can try again or download the installer from the website."
                    .into(),
            ),
        };
        fail(stage, message);
        return;
    }
    // Platforms where installing doesn't exit (not used for releases): restart.
    app.restart();
}

/// Only the app's own pages (the startup page and the app served by the local backend,
/// outside `/api/`) may use the update commands.
fn trusted(app: &AppHandle, webview: &Webview) -> Result<(), String> {
    let url: Url = webview.url().map_err(|e| e.to_string())?;
    if backend::is_trusted_page(app, &url) {
        Ok(())
    } else {
        Err("not allowed from this page".into())
    }
}

#[tauri::command]
pub fn update_status(app: AppHandle, webview: Webview) -> Result<UpdateStatus, String> {
    trusted(&app, &webview)?;
    Ok(app.state::<Updater>().snapshot())
}

#[tauri::command]
pub fn check_for_updates(app: AppHandle, webview: Webview) -> Result<UpdateStatus, String> {
    trusted(&app, &webview)?;
    if begin_check(&app) {
        let handle = app.clone();
        tauri::async_runtime::spawn(async move { run_check(&handle, false).await });
    }
    Ok(app.state::<Updater>().snapshot())
}

/// Start downloading and installing. Called only from the user's click on
/// "Download and install"; `version` must be the version the user was shown.
#[tauri::command]
pub fn install_update(
    app: AppHandle,
    webview: Webview,
    version: String,
) -> Result<UpdateStatus, String> {
    trusted(&app, &webview)?;
    let updater_state = app.state::<Updater>();
    let offered = updater_state
        .update
        .lock()
        .unwrap()
        .as_ref()
        .map(|u| u.version.clone());
    if offered.as_deref() != Some(version.as_str()) {
        return Err("That update is no longer offered. Check for updates again.".into());
    }
    if !updater_state.claim() {
        return Err("An update check or installation is already running.".into());
    }
    updater_state.set(|s| {
        s.state = "downloading".into();
        s.error = None;
        s.downloaded = 0;
        s.total = None;
    });
    let handle = app.clone();
    tauri::async_runtime::spawn(install(handle));
    Ok(updater_state.snapshot())
}

/// "Later": hide the banner for this version for a few days. Settings still shows it.
#[tauri::command]
pub fn postpone_update(app: AppHandle, webview: Webview) -> Result<UpdateStatus, String> {
    trusted(&app, &webview)?;
    let updater_state = app.state::<Updater>();
    if let Some(version) = updater_state.snapshot().available_version {
        let mut preferences = load_preferences(&app);
        preferences.postponed_version = Some(version);
        preferences.postponed_until = Some(now() + POSTPONE_FOR.as_secs());
        save_preferences(&app, &preferences);
        // "Later" also dismisses a failed attempt; Settings still offers the update.
        updater_state.set(|s| {
            s.postponed = true;
            s.error = None;
        });
    }
    Ok(updater_state.snapshot())
}

#[tauri::command]
pub fn dismiss_update_outcome(app: AppHandle, webview: Webview) -> Result<UpdateStatus, String> {
    trusted(&app, &webview)?;
    let updater_state = app.state::<Updater>();
    updater_state.set(|s| s.outcome = None);
    Ok(updater_state.snapshot())
}
