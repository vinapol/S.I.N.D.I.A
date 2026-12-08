"""Outils CAD légers pour SINDIA — Trimesh (+ CadQuery si dispo).

Génère des pièces paramétriques (boîte, plaque, équerre), inspecte un mesh,
exporte STL sous ~/.sindia/meshes/.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_MESH_ID_RE = re.compile(r"^[0-9a-fA-F-]{8,80}$")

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


def _save_mesh(mesh: Any, name: str, source: str, user_id: str = "") -> dict[str, Any]:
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
    uid = (user_id or "").strip()
    if uid:
        meta["user_id"] = uid
    _write_meta(meta)
    return meta


def _contained_file(root: Path, candidate: Path) -> Path | None:
    """Fichier résolu strictement sous `root`. Un chemin client ne passe pas."""
    try:
        root_r = root.resolve()
        resolved = candidate.resolve(strict=False)
        resolved.relative_to(root_r)
    except (OSError, ValueError):
        return None
    if resolved.is_symlink():
        return None
    return resolved


def _owner_ok(meta: dict[str, Any] | None, user_id: str) -> bool:
    """True si la ressource appartient à l'appelant (fail-closed : sans owner = non)."""
    uid = (user_id or "").strip()
    if not uid or not meta:
        return False
    owner = str(meta.get("user_id") or "").strip()
    if not owner:
        return False
    return owner == uid


def claim_orphan_meshes(owner_id: str) -> dict[str, Any]:
    """I21 — attribue au propriétaire les pièces CAD sans ``user_id``."""
    uid = (owner_id or "").strip()
    if not uid:
        return {"ok": False, "error": "owner_id requis", "claimed": 0}
    root = _meshes_dir()
    claimed = 0
    for meta_path in sorted(root.glob("*.json")):
        try:
            data = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(data, dict):
            continue
        if str(data.get("user_id") or "").strip():
            continue
        data["user_id"] = uid
        try:
            meta_path.write_text(
                json.dumps(data, indent=2, ensure_ascii=False),
                encoding="utf-8",
            )
            claimed += 1
        except OSError:
            continue
    # Atelier CAD (parts) — même logique.
    try:
        from tools import cad_atelier

        parts_dir = cad_atelier._parts_dir()  # noqa: SLF001
        for part_path in sorted(parts_dir.glob("*.json")):
            try:
                doc = json.loads(part_path.read_text(encoding="utf-8"))
            except Exception:
                continue
            if not isinstance(doc, dict) or str(doc.get("user_id") or "").strip():
                continue
            doc["user_id"] = uid
            try:
                part_path.write_text(
                    json.dumps(doc, indent=2, ensure_ascii=False),
                    encoding="utf-8",
                )
                claimed += 1
            except OSError:
                continue
    except Exception:
        pass
    return {"ok": True, "claimed": claimed, "owner_id": uid}


def _read_mesh_meta(root: Path, mid: str) -> dict[str, Any] | None:
    path = _contained_file(root, root / f"{mid}.json")
    if path is None or not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def cad_delete_mesh(
    user_id: str = "",
    mesh_id: str | None = None,
    path: str | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Supprime un mesh du store ~/.sindia/meshes par id interne, jamais par chemin client."""
    if (path or "").strip():
        return {
            "ok": False,
            "error": "chemin client refusé — indique l'id de la pièce",
        }
    mid = (mesh_id or "").strip()
    root = _meshes_dir()
    meta_file: Path | None = None
    stl: Path | None = None
    if mid:
        if not _MESH_ID_RE.fullmatch(mid) or "/" in mid or "\\" in mid or ".." in mid:
            return {"ok": False, "error": "id de pièce invalide"}
        meta = _read_mesh_meta(root, mid)
        if meta is None:
            parts = Path(os.path.expanduser("~")) / ".sindia" / "parts"
            meta = _read_mesh_meta(parts, mid)
        if not _owner_ok(meta, user_id):
            return {"ok": False, "error": "accès refusé", "forbidden": True}
        meta_file = _contained_file(root, root / f"{mid}.json")
        stl = _contained_file(root, root / f"{mid}.stl")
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
            _mf, meta = hits[0]
            if not _owner_ok(meta, user_id):
                return {"ok": False, "error": "accès refusé", "forbidden": True}
            mid = str(meta.get("id") or "")
            if not _MESH_ID_RE.fullmatch(mid):
                return {"ok": False, "error": "id de pièce invalide"}
            meta_file = _contained_file(root, root / f"{mid}.json")
            stl = _contained_file(root, root / f"{mid}.stl")
        elif len(hits) > 1:
            names = ", ".join(str(h[1].get("name")) for h in hits[:5])
            return {
                "ok": False,
                "error": f"plusieurs pièces correspondent — précise l'id ({names})",
            }
        else:
            return {"ok": False, "error": "aucune pièce ne correspond à la consigne"}
    else:
        return {"ok": False, "error": "mesh_id requis"}
    removed = []

    def _unlink(candidate: Path | None) -> None:
        if candidate is None or not candidate.is_file():
            return
        candidate.unlink()
        removed.append(str(candidate))

    _unlink(stl)
    _unlink(meta_file)
    if mid:
        parts = Path(os.path.expanduser("~")) / ".sindia" / "parts"
        _unlink(_contained_file(parts, parts / f"{mid}.stl"))
        _unlink(_contained_file(parts, parts / f"{mid}.json"))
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
        if not _owner_ok(meta, user_id):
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
        meta = _save_mesh(mesh, label, source, user_id=user_id)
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
        meta = _save_mesh(mesh, label, "trimesh_bracket", user_id=user_id)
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
