mod sidecar;

use tauri::Manager;

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_opener::init())
        .setup(|app| {
            let handle = app.handle().clone();
            let (state, stdout) = sidecar::spawn_child();
            // Register the state BEFORE starting the reader thread -- the
            // reader looks it up via app.state::<SidecarState>(), which
            // panics if that type isn't managed yet. See sidecar.rs's
            // module docs for the full reasoning.
            app.manage(state);
            sidecar::start_reader(handle, stdout);
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![sidecar::rpc_call])
        .run(tauri::generate_context!())
        .expect("error while running tauri application");
}
