"""Outils CAD légers pour SINDIA — Trimesh (+ CadQuery si dispo).

Génère des pièces paramétriques (boîte, plaque, équerre), inspecte un mesh,
exporte STL sous ~/.sindia/meshes/.
"""

from __future__ import annotations

import json
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_HAS_TRIMESH = False
_HAS_CQ = False
try:
    import trimesh  # type: ignore

    _HAS_TRIMESH = True
except Exception:
    trimesh = None  # type: ignore

try:
    import cadquery as cq  # type: ignore

    _HAS_CQ = True
except Exception:
    cq = None  # type: ignore


def _meshes_dir() -> Path:
    home = Path(os.path.expanduser("~")) / ".sindia" / "meshes"
    home.mkdir(parents=True, exist_ok=True)
    return home


def _write_meta(meta: dict[str, Any]) -> None:
    path = _meshes_dir() / f"{meta['id']}.json"
    path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")


def _save_mesh(mesh: Any, name: str, source: str) -> dict[str, Any]:
    mid = str(uuid.uuid4())
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in name.strip()) or "piece"
    stl_path = _meshes_dir() / f"{mid}.stl"
    mesh.export(stl_path)
    meta = {
        "id": mid,
        "name": f"{safe}.stl",
        "path": str(stl_path),
        "source": source,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "bytes": stl_path.stat().st_size,
    }
    _write_meta(meta)
    return meta


def cad_delete_mesh(
    user_id: str = "",
    mesh_id: str | None = None,
    path: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Supprime un mesh du store ~/.sindia/meshes (id, chemin ou nom dans query)."""
    mid = (mesh_id or "").strip()
    p = (path or "").strip().replace("file://", "")
    root = _meshes_dir()
    meta_file: Path | None = None
    stl: Path | None = None
    if mid:
        meta_file = root / f"{mid}.json"
        if meta_file.is_file():
            try:
                meta = json.loads(meta_file.read_text(encoding="utf-8"))
                stl = Path(meta.get("path") or root / f"{mid}.stl")
            except Exception:
                stl = root / f"{mid}.stl"
        else:
            stl = root / f"{mid}.stl"
    elif p:
        stl = Path(p)
        for mf in root.glob("*.json"):
            try:
                meta = json.loads(mf.read_text(encoding="utf-8"))
                if meta.get("path") == str(stl) or meta.get("id") in str(stl):
                    meta_file = mf
                    mid = str(meta.get("id") or "")
                    break
            except Exception:
                continue
    elif query:
        q = query.lower()
        # Match par nom de fichier mentionné dans la consigne
        hits: list[tuple[Path, dict[str, Any]]] = []
        for mf in root.glob("*.json"):
            try:
                meta = json.loads(mf.read_text(encoding="utf-8"))
                name = str(meta.get("name") or "").lower()
                stem = Path(name).stem.lower()
                if name and (name in q or stem in q):
                    hits.append((mf, meta))
            except Exception:
                continue
        if len(hits) == 1:
            meta_file, meta = hits[0]
            mid = str(meta.get("id") or "")
            stl = Path(meta.get("path") or root / f"{mid}.stl")
        elif len(hits) > 1:
            names = ", ".join(str(h[1].get("name")) for h in hits[:5])
            return {
                "ok": False,
                "error": f"plusieurs pièces correspondent — précise l'id ({names})",
            }
        else:
            return {"ok": False, "error": "aucune pièce ne correspond à la consigne"}
    else:
        return {"ok": False, "error": "mesh_id ou path requis"}
    removed = []
    if stl and stl.is_file():
        stl.unlink()
        removed.append(str(stl))
    if meta_file and meta_file.is_file():
        meta_file.unlink()
        removed.append(str(meta_file))
    # Atelier : nettoyer aussi ~/.sindia/parts
    if mid:
        parts = Path(os.path.expanduser("~")) / ".sindia" / "parts"
        for cand in (parts / f"{mid}.stl", parts / f"{mid}.json"):
            if cand.is_file():
                cand.unlink()
                removed.append(str(cand))
        mesh_meta = root / f"{mid}.json"
        mesh_stl = root / f"{mid}.stl"
        for cand in (mesh_meta, mesh_stl):
            if cand.is_file() and str(cand) not in removed:
                cand.unlink()
                removed.append(str(cand))
    if not removed:
        return {"ok": False, "error": "fichier introuvable"}
    return {
        "ok": True,
        "removed": removed,
        "mesh_id": mid or None,
        "reply": f"Pièce supprimée ({mid or stl})",
    }


def cad_list_meshes(user_id: str = "") -> dict[str, Any]:
    """Liste les meshes dans ~/.sindia/meshes (+ pièces atelier ~/.sindia/parts)."""
    root = _meshes_dir()
    parts = Path(os.path.expanduser("~")) / ".sindia" / "parts"
    meshes: list[dict[str, Any]] = []
    seen: set[str] = set()

    def _absorb(mf: Path) -> None:
        try:
            meta = json.loads(mf.read_text(encoding="utf-8"))
        except Exception:
            return
        if not isinstance(meta, dict) or not meta.get("id"):
            return
        mid = str(meta["id"])
        if mid in seen:
            return
        path = Path(str(meta.get("path") or meta.get("stl_path") or ""))
        if not path.is_file():
            for cand in (root / f"{mid}.stl", parts / f"{mid}.stl"):
                if cand.is_file():
                    path = cand
                    break
        # STL disparu mais ops atelier présentes → régénérer
        if not path.is_file() and meta.get("ops") and "parts" in str(mf.parent):
            try:
                from tools.cad_atelier import _ensure_stl

                meta = _ensure_stl(meta)
                path = Path(str(meta.get("path") or meta.get("stl_path") or ""))
            except Exception:
                return
        if not path.is_file():
            return
        meta["path"] = str(path)
        meta["bytes"] = path.stat().st_size
        meta.setdefault("source", "atelier" if "parts" in str(mf.parent) else meta.get("source"))
        meta.setdefault("name", f"{mid}.stl")
        seen.add(mid)
        meshes.append(meta)

    for folder in (root, parts):
        if not folder.is_dir():
            continue
        for mf in sorted(folder.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True):
            _absorb(mf)

    return {
        "ok": True,
        "meshes": meshes,
        "count": len(meshes),
        "meshes_dir": str(root),
        "reply": f"{len(meshes)} pièce(s) (meshes + atelier)",
    }


def cad_backends(user_id: str = "") -> dict[str, Any]:
    """État des backends CAD disponibles."""
    return {
        "ok": True,
        "trimesh": _HAS_TRIMESH,
        "cadquery": _HAS_CQ,
        "meshes_dir": str(_meshes_dir()),
        "reply": (
            f"CAD : trimesh={'oui' if _HAS_TRIMESH else 'non'}, "
            f"cadquery={'oui' if _HAS_CQ else 'non'} — dossier {_meshes_dir()}"
        ),
    }


def cad_mesh_info(
    user_id: str = "",
    path: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """BBox / volume approx d'un mesh (STL/OBJ/PLY)."""
    if not _HAS_TRIMESH:
        return {"ok": False, "error": "trimesh non installé"}
    p = (path or query or "").strip()
    if not p:
        return {"ok": False, "error": "path (fichier mesh) requis"}
    fp = Path(p.replace("file://", ""))
    if not fp.is_file():
        # id → ~/.sindia/meshes/{id}.stl
        cand = _meshes_dir() / f"{p}.stl"
        if cand.is_file():
            fp = cand
        else:
            return {"ok": False, "error": f"fichier introuvable: {p}"}
    try:
        mesh = trimesh.load(fp, force="mesh")
        if isinstance(mesh, trimesh.Scene):
            mesh = trimesh.util.concatenate(tuple(mesh.geometry.values()))
        extents = [float(x) for x in mesh.extents]
        bounds = mesh.bounds.tolist()
        vol = float(mesh.volume) if mesh.is_volume else None
        reply = (
            f"Mesh {fp.name} : extents "
            f"{extents[0]:.2f}×{extents[1]:.2f}×{extents[2]:.2f}"
            + (f", volume≈{vol:.1f}" if vol is not None else "")
        )
        return {
            "ok": True,
            "path": str(fp),
            "extents": extents,
            "bounds": bounds,
            "faces": int(len(mesh.faces)),
            "vertices": int(len(mesh.vertices)),
            "volume": vol,
            "reply": reply,
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _box_trimesh(sx: float, sy: float, sz: float) -> Any:
    return trimesh.creation.box(extents=[sx, sy, sz])


def _l_bracket_trimesh(
    width: float, depth: float, height: float, thickness: float
) -> Any:
    base = trimesh.creation.box(extents=[width, depth, thickness])
    base.apply_translation([width / 2, depth / 2, thickness / 2])
    wall = trimesh.creation.box(extents=[thickness, depth, height])
    wall.apply_translation([thickness / 2, depth / 2, height / 2])
    return trimesh.util.concatenate([base, wall])


def _box_cadquery(sx: float, sy: float, sz: float) -> Any:
    solid = cq.Workplane("XY").box(sx, sy, sz)
    tmp = _meshes_dir() / f"_tmp_{uuid.uuid4().hex}.stl"
    try:
        cq.exporters.export(solid, str(tmp))
        if not tmp.is_file():
            cq.exporters.export(solid.val(), str(tmp))
        if not tmp.is_file():
            raise RuntimeError("export CadQuery STL vide")
        mesh = trimesh.load(str(tmp), force="mesh")
        return mesh
    finally:
        tmp.unlink(missing_ok=True)


def cad_make_box(
    user_id: str = "",
    name: str | None = None,
    sx: float | None = None,
    sy: float | None = None,
    sz: float | None = None,
    x: float | None = None,
    y: float | None = None,
    z: float | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Crée une boîte / plaque paramétrique (mm) → STL dans ~/.sindia/meshes."""
    if not _HAS_TRIMESH:
        return {"ok": False, "error": "trimesh non installé — pip install trimesh"}
    sx = float(sx or x or 40.0)
    sy = float(sy or y or 25.0)
    sz = float(sz or z or 3.0)
    if sx <= 0 or sy <= 0 or sz <= 0:
        return {"ok": False, "error": "dimensions sx/sy/sz doivent être > 0"}
    label = (name or query or f"boite_{int(sx)}x{int(sy)}x{int(sz)}").strip()
    try:
        source = "trimesh"
        mesh = None
        if _HAS_CQ:
            try:
                mesh = _box_cadquery(sx, sy, sz)
                source = "cadquery"
            except Exception:
                mesh = None
        if mesh is None:
            mesh = _box_trimesh(sx, sy, sz)
            source = "trimesh"
        meta = _save_mesh(mesh, label, source)
        reply = (
            f"Pièce CAD créée ({source}) : {meta['name']} — "
            f"{sx:g}×{sy:g}×{sz:g} mm → {meta['path']}"
        )
        return {
            "ok": True,
            "mesh": meta,
            "dims": {"sx": sx, "sy": sy, "sz": sz},
            "backend": source,
            "reply": reply,
            # Pour assert_instance côté graphe si le routage le souhaite
            "element": Path(meta["name"]).stem,
            "set_name": "pieces_3d",
            "media_uri": f"file://{meta['path']}",
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def cad_make_bracket(
    user_id: str = "",
    name: str | None = None,
    width: float | None = None,
    depth: float | None = None,
    height: float | None = None,
    thickness: float | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Équerre L paramétrique (mm) → STL."""
    if not _HAS_TRIMESH:
        return {"ok": False, "error": "trimesh non installé"}
    w = float(width or 40.0)
    d = float(depth or 25.0)
    h = float(height or 20.0)
    t = float(thickness or 3.0)
    label = (name or query or f"equerre_{int(w)}x{int(d)}x{int(h)}").strip()
    try:
        mesh = _l_bracket_trimesh(w, d, h, t)
        meta = _save_mesh(mesh, label, "trimesh_bracket")
        reply = (
            f"Équerre créée : {meta['name']} — "
            f"{w:g}×{d:g}×{h:g} mm (ép. {t:g}) → {meta['path']}"
        )
        return {
            "ok": True,
            "mesh": meta,
            "dims": {"width": w, "depth": d, "height": h, "thickness": t},
            "backend": "trimesh",
            "reply": reply,
            "element": Path(meta["name"]).stem,
            "set_name": "pieces_3d",
            "media_uri": f"file://{meta['path']}",
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}
