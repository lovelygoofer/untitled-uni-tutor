fn main() {
    // Test builds only: UUT_TEST_DEVTOOLS_PORT opens the WebView2 DevTools port so CI
    // can drive the app window (desktop/scripts/update_ui.mjs). Builds without it,
    // including releases, contain no trace of this.
    println!("cargo::rustc-check-cfg=cfg(uut_test_devtools)");
    println!("cargo::rerun-if-env-changed=UUT_TEST_DEVTOOLS_PORT");
    let port = std::env::var("UUT_TEST_DEVTOOLS_PORT").unwrap_or_default();
    if !port.is_empty() {
        assert!(
            port.chars().all(|c| c.is_ascii_digit()),
            "UUT_TEST_DEVTOOLS_PORT: digits only"
        );
        println!("cargo::rustc-cfg=uut_test_devtools");
        println!(
            "cargo::rustc-env=UUT_TEST_BROWSER_ARGS=--disable-features=msWebOOUI,msPdfOOUI,msSmartScreenProtection --remote-debugging-port={port}"
        );
    }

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
