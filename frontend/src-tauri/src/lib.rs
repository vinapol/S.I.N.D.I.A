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

/// Sur Linux/WebKitGTK, getUserMedia échoue si le media stream n'est pas
/// activé dans les réglages, et si la PermissionRequest n'est pas traitée.
/// On n'accorde que la caméra et le micro. Une demande d'écran seul n'est
/// ni audio ni vidéo, donc elle est refusée (webkit2gtk 2.0.2 n'expose pas
/// `is_for_display_device`).
#[cfg(target_os = "linux")]
fn allow_webview_media(window: &tauri::WebviewWindow) {
    // `glib` n'est pas une dépendance directe : on passe par le réexport du crate.
    use webkit2gtk::glib::prelude::Cast;
    use webkit2gtk::{
        PermissionRequestExt, SettingsExt, UserMediaPermissionRequestExt, WebViewExt,
    };

    let result = window.with_webview(|webview| {
        let wv = webview.inner();
        if let Some(settings) = wv.settings() {
            settings.set_enable_media(true);
            settings.set_enable_media_stream(true);
            settings.set_enable_mediasource(true);
            settings.set_enable_webaudio(true);
            settings.set_enable_webrtc(true);
            settings.set_enable_webgl(true);
            settings.set_media_playback_allows_inline(true);
            settings.set_media_playback_requires_user_gesture(false);
        }
        wv.connect_permission_request(|_wv, request| {
            let allow = request
                .dynamic_cast_ref::<webkit2gtk::UserMediaPermissionRequest>()
                .is_some_and(|media| media.is_for_video_device() || media.is_for_audio_device());
            if allow {
                request.allow();
            } else {
                request.deny();
            }
            true
        });
    });
    if let Err(err) = result {
        eprintln!("[sindia] accès caméra WebKit non branché: {err}");
    }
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
