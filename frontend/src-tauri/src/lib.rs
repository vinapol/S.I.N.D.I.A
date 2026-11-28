mod mesh_store;

use mesh_store::{
    delete_mesh, depth_capture_demo, desktop_status, import_mesh_file, list_meshes,
    read_mesh_bytes, start_photo_job, tick_photo_job, AppState, MeshMeta, PhotoJob,
};
use tauri::Manager;

#[tauri::command]
fn sindia_desktop_status() -> serde_json::Value {
    desktop_status()
}

#[tauri::command]
fn sindia_list_meshes() -> Result<Vec<MeshMeta>, String> {
    list_meshes()
}

#[tauri::command]
fn sindia_import_mesh(path: String) -> Result<MeshMeta, String> {
    import_mesh_file(path, "import".into())
}

#[tauri::command]
fn sindia_read_mesh_bytes(id: String) -> Result<Vec<u8>, String> {
    read_mesh_bytes(id)
}

#[tauri::command]
fn sindia_depth_capture_demo(label: Option<String>) -> Result<MeshMeta, String> {
    depth_capture_demo(label.unwrap_or_default())
}

#[tauri::command]
fn sindia_photo_start(
    state: tauri::State<'_, AppState>,
    photos_dir: String,
) -> Result<PhotoJob, String> {
    start_photo_job(&state, photos_dir)
}

#[tauri::command]
fn sindia_photo_tick(
    state: tauri::State<'_, AppState>,
    job_id: String,
) -> Result<PhotoJob, String> {
    tick_photo_job(&state, job_id)
}

#[tauri::command]
fn sindia_export_mesh_copy(id: String, dest: String) -> Result<String, String> {
    let meta = mesh_store::load_meta(&id)?;
    std::fs::copy(&meta.path, &dest).map_err(|e| e.to_string())?;
    Ok(dest)
}

#[tauri::command]
fn sindia_delete_mesh(id: String) -> Result<MeshMeta, String> {
    delete_mesh(id)
}

/// Sur Linux/WebKitGTK, getUserMedia est refusé tant qu'on n'accepte pas
/// explicitement les PermissionRequest média.
#[cfg(target_os = "linux")]
fn allow_webview_media(window: &tauri::WebviewWindow) {
    let _ = window.with_webview(|webview| {
        use webkit2gtk::{PermissionRequestExt, WebViewExt};
        webview.inner().connect_permission_request(|_wv, request| {
            request.allow();
            true
        });
    });
}

#[cfg(not(target_os = "linux"))]
fn allow_webview_media(_window: &tauri::WebviewWindow) {}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_fs::init())
        .manage(AppState::default())
        .setup(|app| {
            let _ = mesh_store::meshes_dir();
            if let Some(win) = app.get_webview_window("main") {
                allow_webview_media(&win);
            }
            if cfg!(debug_assertions) {
                app.handle().plugin(
                    tauri_plugin_log::Builder::default()
                        .level(log::LevelFilter::Info)
                        .build(),
                )?;
            }
            Ok(())
        })
        .invoke_handler(tauri::generate_handler![
            sindia_desktop_status,
            sindia_list_meshes,
            sindia_import_mesh,
            sindia_read_mesh_bytes,
            sindia_depth_capture_demo,
            sindia_photo_start,
            sindia_photo_tick,
            sindia_export_mesh_copy,
            sindia_delete_mesh,
        ])
        .run(tauri::generate_context!())
        .expect("error while running SINDIA");
}
