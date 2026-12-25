fn main() {
    // Every command needs an explicit permission, so each page gets only the commands
    // its capability lists (see capabilities/).
    tauri_build::try_build(tauri_build::Attributes::new().app_manifest(
        tauri_build::AppManifest::new().commands(&[
            "backend_status",
            "retry_backend",
            "update_status",
            "check_for_updates",
            "install_update",
            "postpone_update",
            "dismiss_update_outcome",
        ]),
    ))
    .expect("failed to run the Tauri build script");
}
