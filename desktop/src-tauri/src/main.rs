//! Untitled Uni Tutor desktop shell (#54).
//!
//! A small Tauri window around the existing app: it starts the bundled local backend
//! (`backend.rs`), shows a startup page while it gets ready, then opens the app that
//! the backend serves on a loopback address. When the window closes, the backend is
//! asked to stop and, if it does not, is ended. `updater.rs` offers signed updates
//! from the project's releases, installed only when the user chooses to.

#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;
mod updater;

use tauri::{Manager, RunEvent, WebviewUrl, WebviewWindowBuilder};

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .manage(backend::Backend::default())
        .manage(updater::Updater::default())
        .invoke_handler(tauri::generate_handler![
            backend::backend_status,
            backend::retry_backend,
            updater::update_status,
            updater::check_for_updates,
            updater::install_update,
            updater::postpone_update,
            updater::dismiss_update_outcome
        ])
        .setup(|app| {
            // Only builds made with an updater key and endpoint check for updates.
            if updater::configured(app.handle()) {
                app.handle()
                    .plugin(tauri_plugin_updater::Builder::new().build())?;
            }
            let handle = app.handle().clone();
            let popup_handle = app.handle().clone();
            let builder =
                WebviewWindowBuilder::new(app, "main", WebviewUrl::App("index.html".into()))
                    .title("Untitled Uni Tutor")
                    .inner_size(1280.0, 860.0)
                    .min_inner_size(900.0, 600.0)
                    .on_navigation(move |url| backend::allow_navigation(&handle, url))
                    // Links that would open a new window (target="_blank") go to the
                    // user's browser; the app never opens unmanaged windows.
                    .on_new_window(move |url, _features| {
                        backend::open_externally(&popup_handle, &url);
                        tauri::webview::NewWindowResponse::Deny
                    });
            // Only in CI test builds (see build.rs): lets the update test drive the window.
            #[cfg(all(windows, uut_test_devtools))]
            let builder = builder.additional_browser_args(env!("UUT_TEST_BROWSER_ARGS"));
            let window = builder.build()?;
            if let Ok(url) = window.url() {
                app.state::<backend::Backend>().set_startup_url(url);
            }
            backend::start(app.handle());
            updater::init(app.handle());
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("failed to build the Untitled Uni Tutor window");

    app.run(|handle, event| {
        if let RunEvent::Exit = event {
            backend::stop(handle);
        }
    });
}
