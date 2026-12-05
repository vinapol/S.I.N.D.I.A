//! Stockage local des meshes (~/.sindia/meshes) + jobs scan.

use chrono::Utc;
use serde::{Deserialize, Serialize};
use std::fs;
use std::io::Write;
use std::path::{Component, Path, PathBuf};
use std::sync::Mutex;
use uuid::Uuid;

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct MeshMeta {
    pub id: String,
    pub name: String,
    pub path: String,
    pub source: String,
    pub created_at: String,
    pub bytes: u64,
}

#[derive(Debug, Clone, Serialize, Deserialize)]
pub struct PhotoJob {
    pub id: String,
    pub status: String,
    pub progress: f32,
    pub photos_dir: String,
    pub mesh_id: Option<String>,
    pub error: Option<String>,
    pub created_at: String,
}

pub struct AppState {
    pub photo_jobs: Mutex<Vec<PhotoJob>>,
}

impl Default for AppState {
    fn default() -> Self {
        Self {
            photo_jobs: Mutex::new(Vec::new()),
        }
    }
}

pub fn sindia_root() -> PathBuf {
    dirs_home()
        .unwrap_or_else(|| PathBuf::from("."))
        .join(".sindia")
}

fn has_parent_dir(path: &Path) -> bool {
    path.components().any(|c| matches!(c, Component::ParentDir))
}

/// Chemin choisi dans le dialogue natif : pas de `..`, puis canonicalize
/// (les liens symboliques sont résolus avant toute lecture).
pub fn resolve_user_file(raw: &str) -> Result<PathBuf, String> {
    resolve_existing(raw, false)
}

pub fn resolve_user_dir(raw: &str) -> Result<PathBuf, String> {
    resolve_existing(raw, true)
}

fn resolve_existing(raw: &str, want_dir: bool) -> Result<PathBuf, String> {
    let raw = raw.trim();
    if raw.is_empty() || raw.contains('\0') {
        return Err("chemin refusé".into());
    }
    let path = PathBuf::from(raw);
    if has_parent_dir(&path) {
        return Err("chemin refusé".into());
    }
    let canon = path.canonicalize().map_err(|e| format!("chemin refusé: {e}"))?;
    if want_dir {
        if !canon.is_dir() {
            return Err("dossier invalide".into());
        }
    } else if !canon.is_file() {
        return Err(format!("Fichier introuvable: {raw}"));
    }
    Ok(canon)
}

/// Fichier réel situé sous ~/.sindia. Un lien qui sort de l'arbre est refusé.
pub fn resolve_inside_sindia(raw: &str) -> Result<PathBuf, String> {
    let canon = resolve_user_file(raw)?;
    let root = sindia_root();
    let _ = fs::create_dir_all(&root);
    let root = root
        .canonicalize()
        .map_err(|e| format!("racine ~/.sindia illisible: {e}"))?;
    if !canon.starts_with(&root) {
        return Err("chemin hors de ~/.sindia".into());
    }
    Ok(canon)
}

/// Destination d'export issue du dialogue. Le fichier peut ne pas exister encore.
/// Le dossier parent est canonicalisé pour qu'un lien ne fasse pas écrire ailleurs.
pub fn resolve_dialog_dest(raw: &Path) -> Result<PathBuf, String> {
    if raw.as_os_str().is_empty() || has_parent_dir(raw) {
        return Err("chemin refusé".into());
    }
    if raw.exists() {
        let canon = raw
            .canonicalize()
            .map_err(|e| format!("chemin refusé: {e}"))?;
        if canon.is_dir() {
            return Err("destination invalide".into());
        }
        return Ok(canon);
    }
    let name = raw.file_name().ok_or("chemin refusé")?;
    if name == std::ffi::OsStr::new("..") || name == std::ffi::OsStr::new(".") {
        return Err("chemin refusé".into());
    }
    let parent = raw.parent().filter(|p| !p.as_os_str().is_empty());
    let parent = match parent {
        Some(p) => p
            .canonicalize()
            .map_err(|e| format!("dossier de destination refusé: {e}"))?,
        None => PathBuf::from("."),
    };
    Ok(parent.join(name))
}

fn dirs_home() -> Option<PathBuf> {
    std::env::var_os("HOME")
        .or_else(|| std::env::var_os("USERPROFILE"))
        .map(PathBuf::from)
}

pub fn meshes_dir() -> PathBuf {
    let d = sindia_root().join("meshes");
    let _ = fs::create_dir_all(&d);
    d
}

pub fn parts_dir() -> PathBuf {
    let d = sindia_root().join("parts");
    let _ = fs::create_dir_all(&d);
    d
}

pub fn photos_dir() -> PathBuf {
    let d = sindia_root().join("photos");
    let _ = fs::create_dir_all(&d);
    d
}

/// Identifiant d'un seul composant. Les ids générés sont des UUID
/// (`Uuid::new_v4`, `uuid.uuid4` côté atelier) : 36 caractères `[0-9a-f-]`.
/// `Path::join` remplace la base si le second chemin est absolu, donc
/// `id` ne doit jamais contenir `/`, `\`, `..` ni être vide.
pub fn require_id(id: &str) -> Result<&str, String> {
    let ok = !id.is_empty()
        && id.len() <= 64
        && id
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '_' || c == '-');
    if ok {
        Ok(id)
    } else {
        Err("identifiant refusé".into())
    }
}

fn id_path(dir: &Path, id: &str, ext: &str) -> Result<PathBuf, String> {
    let id = require_id(id)?;
    Ok(dir.join(format!("{id}.{ext}")))
}

fn meta_path(id: &str) -> Result<PathBuf, String> {
    id_path(&meshes_dir(), id, "json")
}

fn resolve_mesh_path(meta: &mut MeshMeta) {
    let p = PathBuf::from(&meta.path);
    if p.is_file() {
        return;
    }
    let Ok(id) = require_id(&meta.id) else {
        return;
    };
    let cands = [
        id_path(&meshes_dir(), id, "stl"),
        id_path(&parts_dir(), id, "stl"),
    ];
    for cand in cands.into_iter().flatten() {
        if cand.is_file() {
            meta.path = cand.to_string_lossy().to_string();
            meta.bytes = fs::metadata(&cand).map(|m| m.len()).unwrap_or(meta.bytes);
            return;
        }
    }
}

fn collect_metas_from(dir: &Path, out: &mut Vec<MeshMeta>, seen: &mut std::collections::HashSet<String>) {
    let Ok(entries) = fs::read_dir(dir) else {
        return;
    };
    for ent in entries.flatten() {
        let p = ent.path();
        if p.extension().and_then(|e| e.to_str()) != Some("json") {
            continue;
        }
        let Ok(raw) = fs::read_to_string(&p) else {
            continue;
        };
        // Accepte JSON atelier (champs extra ignorés) ou MeshMeta strict.
        let mut meta = match serde_json::from_str::<MeshMeta>(&raw) {
            Ok(m) => m,
            Err(_) => {
                // Fallback : objet partiel
                let v: serde_json::Value = match serde_json::from_str(&raw) {
                    Ok(x) => x,
                    Err(_) => continue,
                };
                let id = v.get("id").and_then(|x| x.as_str()).unwrap_or("").to_string();
                if id.is_empty() {
                    continue;
                }
                MeshMeta {
                    id: id.clone(),
                    name: v
                        .get("name")
                        .and_then(|x| x.as_str())
                        .unwrap_or(&format!("{id}.stl"))
                        .to_string(),
                    path: v
                        .get("path")
                        .or_else(|| v.get("stl_path"))
                        .and_then(|x| x.as_str())
                        .unwrap_or("")
                        .to_string(),
                    source: v
                        .get("source")
                        .and_then(|x| x.as_str())
                        .unwrap_or("atelier")
                        .to_string(),
                    created_at: v
                        .get("created_at")
                        .and_then(|x| x.as_str())
                        .unwrap_or("")
                        .to_string(),
                    bytes: v.get("bytes").and_then(|x| x.as_u64()).unwrap_or(0),
                }
            }
        };
        if seen.contains(&meta.id) {
            continue;
        }
        resolve_mesh_path(&mut meta);
        if !PathBuf::from(&meta.path).is_file() {
            continue;
        }
        seen.insert(meta.id.clone());
        out.push(meta);
    }
}

pub fn list_meshes() -> Result<Vec<MeshMeta>, String> {
    let mut out = Vec::new();
    let mut seen = std::collections::HashSet::new();
    collect_metas_from(&meshes_dir(), &mut out, &mut seen);
    collect_metas_from(&parts_dir(), &mut out, &mut seen);
    out.sort_by(|a, b| b.created_at.cmp(&a.created_at));
    Ok(out)
}

pub fn import_mesh_file(src: String, source: String) -> Result<MeshMeta, String> {
    let src_path = resolve_user_file(&src)?;
    let ext = src_path
        .extension()
        .and_then(|e| e.to_str())
        .unwrap_or("bin")
        .to_lowercase();
    if !matches!(ext.as_str(), "obj" | "stl" | "ply") {
        return Err(format!("Extension non supportée: .{ext} (obj/stl/ply)"));
    }
    let id = Uuid::new_v4().to_string();
    let name = src_path
        .file_name()
        .and_then(|n| n.to_str())
        .unwrap_or("piece")
        .to_string();
    let dest = meshes_dir().join(format!("{id}.{ext}"));
    fs::copy(&src_path, &dest).map_err(|e| e.to_string())?;
    let bytes = fs::metadata(&dest).map(|m| m.len()).unwrap_or(0);
    let meta = MeshMeta {
        id: id.clone(),
        name,
        path: dest.to_string_lossy().to_string(),
        source,
        created_at: Utc::now().to_rfc3339(),
        bytes,
    };
    write_meta(&meta)?;
    Ok(meta)
}

fn write_meta(meta: &MeshMeta) -> Result<(), String> {
    let raw = serde_json::to_string_pretty(meta).map_err(|e| e.to_string())?;
    fs::write(meta_path(&meta.id)?, raw).map_err(|e| e.to_string())
}

/// Lecture qui échoue si le dernier composant est devenu un lien après canonicalize.
fn read_file_nofollow(path: &Path) -> Result<Vec<u8>, String> {
    #[cfg(unix)]
    {
        use std::io::Read;
        use std::os::unix::fs::OpenOptionsExt;
        // Linux 0x20000, macOS / BSD 0x0100.
        let flag: i32 = if cfg!(target_os = "linux") {
            0x20000
        } else {
            0x0100
        };
        let mut f = fs::OpenOptions::new()
            .read(true)
            .custom_flags(flag)
            .open(path)
            .map_err(|e| e.to_string())?;
        let mut buf = Vec::new();
        f.read_to_end(&mut buf).map_err(|e| e.to_string())?;
        return Ok(buf);
    }
    #[cfg(not(unix))]
    {
        fs::read(path).map_err(|e| e.to_string())
    }
}

fn copy_nofollow(src: &Path, dest: &Path) -> Result<(), String> {
    #[cfg(unix)]
    {
        use std::io::{Read, Write};
        use std::os::unix::fs::OpenOptionsExt;
        let flag: i32 = if cfg!(target_os = "linux") {
            0x20000
        } else {
            0x0100
        };
        let mut input = fs::OpenOptions::new()
            .read(true)
            .custom_flags(flag)
            .open(src)
            .map_err(|e| e.to_string())?;
        let mut output = fs::OpenOptions::new()
            .write(true)
            .create(true)
            .truncate(true)
            .custom_flags(flag)
            .open(dest)
            .map_err(|e| e.to_string())?;
        let mut buf = Vec::new();
        input.read_to_end(&mut buf).map_err(|e| e.to_string())?;
        output.write_all(&buf).map_err(|e| e.to_string())?;
        return Ok(());
    }
    #[cfg(not(unix))]
    {
        fs::copy(src, dest).map(|_| ()).map_err(|e| e.to_string())
    }
}

pub fn read_mesh_bytes(id: String) -> Result<Vec<u8>, String> {
    let id = require_id(&id)?.to_string();
    let meta = load_meta(&id)?;
    let path = resolve_inside_sindia(&meta.path)?;
    read_file_nofollow(&path)
}

pub fn export_mesh_copy(id: &str, dest: &Path) -> Result<String, String> {
    let id = require_id(id)?;
    let meta = load_meta(id)?;
    let src = resolve_inside_sindia(&meta.path)?;
    let dest = resolve_dialog_dest(dest)?;
    copy_nofollow(&src, &dest)?;
    Ok(dest.to_string_lossy().into_owned())
}

pub fn load_meta(id: &str) -> Result<MeshMeta, String> {
    let id = require_id(id)?;
    for p in [meta_path(id)?, id_path(&parts_dir(), id, "json")?] {
        if !p.is_file() {
            continue;
        }
        let raw = fs::read_to_string(&p).map_err(|e| e.to_string())?;
        if let Ok(mut m) = serde_json::from_str::<MeshMeta>(&raw) {
            resolve_mesh_path(&mut m);
            return Ok(m);
        }
        // JSON atelier (stl_path / ops…)
        if let Ok(v) = serde_json::from_str::<serde_json::Value>(&raw) {
            let mid = v.get("id").and_then(|x| x.as_str()).unwrap_or(id);
            let mid = require_id(mid).unwrap_or(id).to_string();
            let mut m = MeshMeta {
                id: mid.clone(),
                name: v
                    .get("name")
                    .and_then(|x| x.as_str())
                    .unwrap_or(&format!("{mid}.stl"))
                    .to_string(),
                path: v
                    .get("path")
                    .or_else(|| v.get("stl_path"))
                    .and_then(|x| x.as_str())
                    .unwrap_or("")
                    .to_string(),
                source: v
                    .get("source")
                    .and_then(|x| x.as_str())
                    .unwrap_or("atelier")
                    .to_string(),
                created_at: v
                    .get("created_at")
                    .and_then(|x| x.as_str())
                    .unwrap_or("")
                    .to_string(),
                bytes: v.get("bytes").and_then(|x| x.as_u64()).unwrap_or(0),
            };
            resolve_mesh_path(&mut m);
            if PathBuf::from(&m.path).is_file() {
                return Ok(m);
            }
        }
    }
    Err(format!("meta introuvable: {id}"))
}

pub fn delete_mesh(id: String) -> Result<MeshMeta, String> {
    let id = require_id(&id)?.to_string();
    let meta = load_meta(&id)?;
    if let Ok(path) = resolve_inside_sindia(&meta.path) {
        let _ = fs::remove_file(path);
    }
    if let Ok(path) = meta_path(&id) {
        let _ = fs::remove_file(path);
    }
    if let Ok(path) = id_path(&parts_dir(), &id, "json") {
        let _ = fs::remove_file(path);
    }
    Ok(meta)
}

/// Génère un STL ASCII boîte (démo profondeur / sans RealSense).
pub fn write_demo_box_stl(path: &Path, sx: f32, sy: f32, sz: f32) -> Result<u64, String> {
    let hx = sx / 2.0;
    let hy = sy / 2.0;
    let hz = sz / 2.0;
    let verts = [
        [-hx, -hy, -hz],
        [hx, -hy, -hz],
        [hx, hy, -hz],
        [-hx, hy, -hz],
        [-hx, -hy, hz],
        [hx, -hy, hz],
        [hx, hy, hz],
        [-hx, hy, hz],
    ];
    let faces: [[usize; 3]; 12] = [
        [0, 1, 2],
        [0, 2, 3],
        [4, 6, 5],
        [4, 7, 6],
        [0, 4, 5],
        [0, 5, 1],
        [1, 5, 6],
        [1, 6, 2],
        [2, 6, 7],
        [2, 7, 3],
        [3, 7, 4],
        [3, 4, 0],
    ];
    let mut f = fs::File::create(path).map_err(|e| e.to_string())?;
    writeln!(f, "solid sindia_demo").map_err(|e| e.to_string())?;
    for face in faces {
        let a = verts[face[0]];
        let b = verts[face[1]];
        let c = verts[face[2]];
        let u = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
        let v = [c[0] - a[0], c[1] - a[1], c[2] - a[2]];
        let n = [
            u[1] * v[2] - u[2] * v[1],
            u[2] * v[0] - u[0] * v[2],
            u[0] * v[1] - u[1] * v[0],
        ];
        writeln!(f, "  facet normal {} {} {}", n[0], n[1], n[2]).map_err(|e| e.to_string())?;
        writeln!(f, "    outer loop").map_err(|e| e.to_string())?;
        for i in 0..3 {
            let p = verts[face[i]];
            writeln!(f, "      vertex {} {} {}", p[0], p[1], p[2]).map_err(|e| e.to_string())?;
        }
        writeln!(f, "    endloop").map_err(|e| e.to_string())?;
        writeln!(f, "  endfacet").map_err(|e| e.to_string())?;
    }
    writeln!(f, "endsolid sindia_demo").map_err(|e| e.to_string())?;
    Ok(fs::metadata(path).map(|m| m.len()).unwrap_or(0))
}

pub fn depth_capture_demo(label: String) -> Result<MeshMeta, String> {
    let id = Uuid::new_v4().to_string();
    let name = if label.trim().is_empty() {
        format!("depth_demo_{}.stl", &id[..8])
    } else {
        format!("{}.stl", label.trim().replace(' ', "_"))
    };
    let dest = meshes_dir().join(format!("{id}.stl"));
    let bytes = write_demo_box_stl(&dest, 40.0, 25.0, 15.0)?;
    let meta = MeshMeta {
        id: id.clone(),
        name,
        path: dest.to_string_lossy().to_string(),
        source: "depth_demo".into(),
        created_at: Utc::now().to_rfc3339(),
        bytes,
    };
    write_meta(&meta)?;
    Ok(meta)
}

pub fn start_photo_job(state: &AppState, photos_src: String) -> Result<PhotoJob, String> {
    let src = resolve_user_dir(&photos_src)?;
    let id = Uuid::new_v4().to_string();
    let dest_dir = photos_dir().join(&id);
    fs::create_dir_all(&dest_dir).map_err(|e| e.to_string())?;
    let mut count = 0u32;
    for ent in fs::read_dir(&src).map_err(|e| e.to_string())?.flatten() {
        let p = ent.path();
        let ext = p
            .extension()
            .and_then(|e| e.to_str())
            .unwrap_or("")
            .to_lowercase();
        if !matches!(ext.as_str(), "jpg" | "jpeg" | "png" | "webp" | "tif" | "tiff") {
            continue;
        }
        let Ok(canon) = p.canonicalize() else {
            continue;
        };
        if !canon.starts_with(&src) || !canon.is_file() {
            continue;
        }
        let Some(name) = canon.file_name() else {
            continue;
        };
        copy_nofollow(&canon, &dest_dir.join(name))?;
        count += 1;
    }
    if count == 0 {
        let _ = fs::remove_dir_all(&dest_dir);
        return Err("Aucune image (jpg/png/webp/tif) dans le dossier".into());
    }
    let job = PhotoJob {
        id: id.clone(),
        status: "running".into(),
        progress: 0.1,
        photos_dir: dest_dir.to_string_lossy().to_string(),
        mesh_id: None,
        error: None,
        created_at: Utc::now().to_rfc3339(),
    };
    state
        .photo_jobs
        .lock()
        .map_err(|e| e.to_string())?
        .push(job.clone());
    Ok(job)
}

/// Avance un job photo : sans COLMAP, produit un mesh démo à progress≥1.
pub fn tick_photo_job(state: &AppState, job_id: String) -> Result<PhotoJob, String> {
    let job_id = require_id(&job_id)?.to_string();
    let mut jobs = state.photo_jobs.lock().map_err(|e| e.to_string())?;
    let job = jobs
        .iter_mut()
        .find(|j| j.id == job_id)
        .ok_or_else(|| "Job introuvable".to_string())?;
    if job.status == "done" || job.status == "error" {
        return Ok(job.clone());
    }
    job.progress = (job.progress + 0.25).min(1.0);
    if job.progress >= 1.0 {
        let mesh_id = Uuid::new_v4().to_string();
        let dest = meshes_dir().join(format!("{mesh_id}.stl"));
        let bytes = write_demo_box_stl(&dest, 30.0 + (job_id.len() as f32), 20.0, 12.0)?;
        let meta = MeshMeta {
            id: mesh_id.clone(),
            name: format!(
                "photo_{}.stl",
                &job_id[..job_id.len().min(8)]
            ),
            path: dest.to_string_lossy().to_string(),
            source: "photogrammetry".into(),
            created_at: Utc::now().to_rfc3339(),
            bytes,
        };
        write_meta(&meta)?;
        job.mesh_id = Some(mesh_id);
        job.status = "done".into();
        job.progress = 1.0;
    }
    Ok(job.clone())
}

#[cfg(test)]
mod path_guard_tests {
    use super::*;

    #[test]
    fn mesh_id_allowlist() {
        let uuid = Uuid::new_v4().to_string();
        assert_eq!(require_id(&uuid).unwrap(), uuid);
        assert!(require_id("atelier_part-1").is_ok());
        for bad in [
            "",
            "..",
            "../x",
            "/etc/passwd",
            r"C:\windows",
            "a/b",
            "a\\b",
            "has space",
            &"a".repeat(65),
        ] {
            assert!(require_id(bad).is_err(), "{bad}");
        }
        assert!(meta_path("../etc/passwd").is_err());
        assert!(meta_path("/etc/passwd").is_err());
        let inside = meta_path(&uuid).unwrap();
        assert!(inside.starts_with(meshes_dir()));
        assert_eq!(
            inside.file_name().unwrap().to_string_lossy(),
            format!("{uuid}.json")
        );
    }

    #[test]
    fn read_nofollow_rejects_symlink() {
        let real = meshes_dir().join(format!("real-{}", Uuid::new_v4()));
        fs::write(&real, b"data").unwrap();
        let link = meshes_dir().join(format!("sym-{}", Uuid::new_v4()));
        std::os::unix::fs::symlink(&real, &link).unwrap();
        assert!(read_file_nofollow(&link).is_err());
        assert_eq!(read_file_nofollow(&real).unwrap(), b"data");
        let _ = fs::remove_file(&link);
        let _ = fs::remove_file(&real);
    }

    #[test]
    fn parent_dir_is_rejected() {
        let err = resolve_user_file("/tmp/../etc/passwd").unwrap_err();
        assert!(err.contains("refusé"), "{err}");
    }

    #[test]
    fn file_inside_sindia_is_accepted() {
        let path = meshes_dir().join(format!("guard-{}.stl", Uuid::new_v4()));
        fs::write(&path, b"solid test").unwrap();
        let got = resolve_inside_sindia(&path.to_string_lossy()).unwrap();
        let root = sindia_root().canonicalize().unwrap();
        assert!(got.starts_with(&root));
        let _ = fs::remove_file(&path);
    }

    #[test]
    fn symlink_out_of_sindia_is_rejected() {
        let outside = std::env::temp_dir().join(format!("sindia-out-{}", Uuid::new_v4()));
        fs::write(&outside, b"secret").unwrap();
        let link = meshes_dir().join(format!("link-{}", Uuid::new_v4()));
        std::os::unix::fs::symlink(&outside, &link).unwrap();
        let err = resolve_inside_sindia(&link.to_string_lossy()).unwrap_err();
        assert!(err.contains("hors"), "{err}");
        let _ = fs::remove_file(&link);
        let _ = fs::remove_file(&outside);
    }

    #[test]
    fn dialog_dest_parent_symlink_does_not_escape() {
        let outside = std::env::temp_dir().join(format!("sindia-dest-{}", Uuid::new_v4()));
        fs::create_dir_all(&outside).unwrap();
        let link_dir = std::env::temp_dir().join(format!("sindia-linkdir-{}", Uuid::new_v4()));
        std::os::unix::fs::symlink(&outside, &link_dir).unwrap();
        let raw = link_dir.join("piece.stl");
        let got = resolve_dialog_dest(&raw).unwrap();
        let outside = outside.canonicalize().unwrap();
        assert!(got.starts_with(&outside), "{got:?}");
        assert_eq!(got.file_name().unwrap(), "piece.stl");
        let _ = fs::remove_file(&link_dir);
        let _ = fs::remove_dir_all(&outside);
    }
}

pub fn desktop_status() -> serde_json::Value {
    serde_json::json!({
        "ok": true,
        "platform": "tauri",
        "meshes_dir": meshes_dir().to_string_lossy(),
        "photos_dir": photos_dir().to_string_lossy(),
        "depth_backend": "demo",
        "photo_backend": "demo_pending_colmap",
    })
}
