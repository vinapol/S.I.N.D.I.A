"""Atelier de modelage SINDIA — document pièce + stack d'ops CadQuery.

Chaque pièce = historique d'opérations rejouable (B-rep), tessellé en STL
pour le viewer. Faces sémantiques : top/bottom/front/back/left/right.
"""

from __future__ import annotations

import json
import os
import re
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

_HAS_CQ = False
_HAS_TRIMESH = False
try:
    import cadquery as cq  # type: ignore

    _HAS_CQ = True
except Exception:
    cq = None  # type: ignore

try:
    import trimesh  # type: ignore

    _HAS_TRIMESH = True
except Exception:
    trimesh = None  # type: ignore


FACE_SEL = {
    "top": ">Z",
    "bottom": "<Z",
    "front": ">Y",
    "back": "<Y",
    "right": ">X",
    "left": "<X",
}


def _parts_dir() -> Path:
    home = Path(os.path.expanduser("~")) / ".sindia" / "parts"
    home.mkdir(parents=True, exist_ok=True)
    return home


def _meshes_dir() -> Path:
    home = Path(os.path.expanduser("~")) / ".sindia" / "meshes"
    home.mkdir(parents=True, exist_ok=True)
    return home


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _part_path(part_id: str) -> Path:
    return _parts_dir() / f"{part_id}.json"


def _stl_path(part_id: str) -> Path:
    return _parts_dir() / f"{part_id}.stl"


def _load_doc(part_id: str) -> dict[str, Any] | None:
    p = _part_path(part_id)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _save_doc(doc: dict[str, Any]) -> None:
    doc["updated_at"] = _now()
    _part_path(doc["id"]).write_text(
        json.dumps(doc, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )


def _face_selector(face: str | None) -> str:
    key = (face or "top").strip().lower()
    return FACE_SEL.get(key, FACE_SEL["top"])


def _one_face(work: Any, face_sel: str) -> Any:
    """Une seule face plane (la plus grande) — évite BRep multi-faces après poche."""
    vals = list(work.faces(face_sel).vals())
    if not vals:
        raise ValueError(f"aucune face {face_sel}")
    if len(vals) == 1:
        return work.newObject(vals)
    best = max(vals, key=lambda f: float(f.Area()))
    return work.newObject([best])


def _friendly_brep_error(exc: BaseException, *, hint: str | None = None) -> str:
    raw = str(exc) or exc.__class__.__name__
    if re.search(
        r"BRep_API|command not done|Standard_Failure|no suitable edges|"
        r"multiple objects selected|must be planar",
        raw,
        flags=re.I,
    ):
        base = (
            "Opération CAD impossible sur cette géométrie "
            "(rayon/profondeur trop grand, arête trop courte, ou face invalide)."
        )
        return f"{base} {hint}".strip() if hint else base
    return raw


def _fillet_face_safe(work: Any, face: str, radius: float) -> Any:
    """Fillet des arêtes de la face, avec réduction auto si OCC refuse le rayon."""
    radius = abs(float(radius))
    try:
        fbb = work.faces(face).val().BoundingBox()
        dims = [d for d in (fbb.xlen, fbb.ylen, fbb.zlen) if d > 1e-6]
        sbb = work.val().BoundingBox()
        solid_dims = [d for d in (sbb.xlen, sbb.ylen, sbb.zlen) if d > 1e-6]
        max_r = 0.45 * min(dims + solid_dims)
    except Exception:
        max_r = radius
    candidates: list[float] = []
    for r in (radius, min(radius, max_r), max_r, radius * 0.5, 1.0, 0.5):
        r = round(float(r), 4)
        if r > 0.05 and r not in candidates:
            candidates.append(r)
    edge_sels = (None, "|Z", "|X", "|Y")
    last: BaseException | None = None
    face_wp = _one_face(work, face)
    for r in candidates:
        for sel in edge_sels:
            try:
                edges = face_wp.edges(sel) if sel else face_wp.edges()
                return edges.fillet(r)
            except Exception as exc:  # noqa: BLE001 — OCC lève divers types
                last = exc
                continue
    raise ValueError(
        _friendly_brep_error(
            last or RuntimeError("fillet"),
            hint=f"fillet demandé {radius:g} mm — essaie un rayon plus petit ou une autre face",
        )
    )


def _face_key(face: str | None) -> str:
    key = (face or "top").strip().lower()
    aliases = {
        "haut": "top",
        "bas": "bottom",
        "avant": "front",
        "arriere": "back",
        "arrière": "back",
        ">z": "top",
        "<z": "bottom",
        ">y": "front",
        "<y": "back",
        ">x": "right",
        "<x": "left",
    }
    key = aliases.get(key, key)
    return key if key in FACE_SEL else "top"


def _recess_entire_side(work: Any, face: str | None, depth: float) -> Any:
    """Recule tout un côté de la bbox (y compris fillets), pas seulement le plat.

    cutBlind du wire `>Z` ne touche que la face plane centrale après un fillet :
    le rebord reste → hauteur globale inchangée. Ici on coupe une dalle qui
    couvre toute la bounding box du côté demandé.
    """
    depth = abs(float(depth))
    if depth <= 0:
        return work
    solid = work.val()
    bb = solid.BoundingBox()
    pad = 1.0
    side = _face_key(face)
    if side == "top":
        cutter = cq.Solid.makeBox(
            bb.xlen + 2 * pad,
            bb.ylen + 2 * pad,
            depth,
            pnt=cq.Vector(bb.xmin - pad, bb.ymin - pad, bb.zmax - depth),
        )
    elif side == "bottom":
        cutter = cq.Solid.makeBox(
            bb.xlen + 2 * pad,
            bb.ylen + 2 * pad,
            depth,
            pnt=cq.Vector(bb.xmin - pad, bb.ymin - pad, bb.zmin),
        )
    elif side == "front":
        cutter = cq.Solid.makeBox(
            bb.xlen + 2 * pad,
            depth,
            bb.zlen + 2 * pad,
            pnt=cq.Vector(bb.xmin - pad, bb.ymax - depth, bb.zmin - pad),
        )
    elif side == "back":
        cutter = cq.Solid.makeBox(
            bb.xlen + 2 * pad,
            depth,
            bb.zlen + 2 * pad,
            pnt=cq.Vector(bb.xmin - pad, bb.ymin, bb.zmin - pad),
        )
    elif side == "right":
        cutter = cq.Solid.makeBox(
            depth,
            bb.ylen + 2 * pad,
            bb.zlen + 2 * pad,
            pnt=cq.Vector(bb.xmax - depth, bb.ymin - pad, bb.zmin - pad),
        )
    else:  # left
        cutter = cq.Solid.makeBox(
            depth,
            bb.ylen + 2 * pad,
            bb.zlen + 2 * pad,
            pnt=cq.Vector(bb.xmin, bb.ymin - pad, bb.zmin - pad),
        )
    return work.cut(cutter)


def _require_cq() -> dict[str, Any] | None:
    if not _HAS_CQ:
        return {
            "ok": False,
            "error": "CadQuery requis pour l'atelier — pip install cadquery",
        }
    return None


def _export_stl(solid: Any, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    try:
        cq.exporters.export(solid, str(dest))
    except Exception:
        cq.exporters.export(solid.val() if hasattr(solid, "val") else solid, str(dest))
    if not dest.is_file() or dest.stat().st_size < 80:
        raise RuntimeError("export STL CadQuery vide")


def _step_path(part_id: str) -> Path:
    return _parts_dir() / f"{part_id}.step"


def _export_step(solid: Any, dest: Path) -> None:
    dest.parent.mkdir(parents=True, exist_ok=True)
    target = solid.val() if hasattr(solid, "val") else solid
    try:
        cq.exporters.export(target, str(dest))
    except Exception:
        cq.exporters.export(solid, str(dest))
    if not dest.is_file() or dest.stat().st_size < 80:
        raise RuntimeError("export STEP CadQuery vide")


def _apply_op(work: Any, op: dict[str, Any]) -> Any:
    kind = str(op.get("op") or "").lower()
    # --- Formes de base (seed) ---
    if kind == "box":
        sx = float(op.get("sx") or 40)
        sy = float(op.get("sy") or 25)
        sz = float(op.get("sz") or 10)
        return cq.Workplane("XY").box(sx, sy, sz)

    if kind in ("cylinder", "cylindre"):
        r = float(op.get("radius") or op.get("r") or (float(op.get("diameter") or 20) / 2))
        h = float(op.get("height") or op.get("sz") or 30)
        return cq.Workplane("XY").cylinder(h, r)

    if kind in ("sphere", "sphère", "sphere"):
        r = float(op.get("radius") or op.get("r") or 15)
        return cq.Workplane("XY").sphere(r)

    if kind in ("cone", "cône"):
        r1 = float(op.get("radius1") or op.get("r1") or op.get("radius") or 15)
        r2 = float(op.get("radius2") or op.get("r2") or 0)
        h = float(op.get("height") or op.get("sz") or 30)
        # loft cercle → cercle (cône / tronc de cône)
        solid = (
            cq.Workplane("XY")
            .circle(r1)
            .workplane(offset=h)
            .circle(max(r2, 1e-3))
            .loft()
        )
        return solid

    if kind in ("torus", "tore"):
        r_maj = float(op.get("radius_major") or op.get("r_major") or op.get("radius") or 20)
        r_min = float(op.get("radius_minor") or op.get("r_minor") or 4)
        return cq.Workplane("XY").add(cq.Solid.makeTorus(r_maj, r_min))

    if kind in ("wedge", "coin"):
        # Coin / prisme triangulaire simple
        sx = float(op.get("sx") or 40)
        sy = float(op.get("sy") or 25)
        sz = float(op.get("sz") or 15)
        return (
            cq.Workplane("XY")
            .polyline([(0, 0), (sx, 0), (0, sy)])
            .close()
            .extrude(sz)
            .translate((-sx / 3, -sy / 3, 0))
        )

    if kind == "bracket":
        w = float(op.get("width") or 40)
        d = float(op.get("depth") or 25)
        h = float(op.get("height") or 20)
        t = float(op.get("thickness") or 3)
        base = cq.Workplane("XY").box(w, d, t)
        wall = (
            cq.Workplane("XY")
            .transformed(offset=(-(w / 2 - t / 2), 0, (h / 2 - t / 2)))
            .box(t, d, h)
        )
        return base.union(wall)

    if work is None:
        raise ValueError(
            f"op '{kind}' nécessite un solide de base "
            "(box/cylinder/sphere/cone/torus/wedge/bracket)"
        )

    face = _face_selector(op.get("face"))

    if kind == "extrude":
        # Push/pull du profil de la face (Blender/FreeCAD), pas un rectangle magique.
        # distance < 0 → reculer toute la face (cutBlind du contour).
        dist = float(
            op.get("distance")
            if op.get("distance") is not None
            else (op.get("height") if op.get("height") is not None else 5)
        )
        inset = float(op.get("inset") or 0)
        sx = float(op.get("sx") or 0)
        sy = float(op.get("sy") or 0)
        face_wp = _one_face(work, face)
        wp = face_wp.workplane(centerOption="CenterOfMass")
        # Boss / poche rect explicite seulement si sx/sy fournis
        if sx > 0 and sy > 0:
            if dist < 0:
                return wp.rect(sx, sy).cutBlind(-abs(dist))
            return wp.rect(sx, sy).extrude(dist)
        if inset > 0:
            try:
                if dist < 0:
                    return wp.offset2D(-abs(inset)).cutBlind(-abs(dist))
                return wp.offset2D(-abs(inset)).extrude(dist)
            except Exception:
                pass
        # Défaut négatif : reculer UNIQUEMENT la zone sélectionnée (plat),
        # hors fillet/bevel. full_side=true → coupe toute la bbox du côté.
        if dist < 0:
            depth = abs(dist)
            full_side = bool(op.get("full_side") or op.get("entire_side"))
            if full_side:
                try:
                    return _recess_entire_side(
                        work, op.get("face") or face, depth
                    )
                except Exception as exc:
                    raise ValueError(
                        f"recul côté {face} impossible"
                    ) from exc
            try:
                return face_wp.wires().toPending().cutBlind(-depth)
            except Exception:
                try:
                    fbb = face_wp.val().BoundingBox()
                    dims = sorted(
                        [fbb.xlen, fbb.ylen, fbb.zlen], reverse=True
                    )
                    return wp.rect(
                        max(dims[0] - 0.02, 0.5),
                        max(dims[1] - 0.02, 0.5),
                    ).cutBlind(-depth)
                except Exception as exc:
                    raise ValueError(
                        _friendly_brep_error(
                            exc,
                            hint="recul zone sélectionnée impossible",
                        )
                    ) from exc
        # Extrude positif : wires().extrude() est souvent Null sur faces latérales.
        # workplane + add(wires) pousse correctement selon la normale.
        try:
            wires = face_wp.wires().vals()
            if not wires:
                raise ValueError("aucun contour sur la face")
            return (
                face_wp.workplane(centerOption="CenterOfMass")
                .add(wires)
                .toPending()
                .extrude(dist)
            )
        except Exception as exc:
            try:
                return face_wp.wires().toPending().extrude(dist)
            except Exception:
                raise ValueError(
                    _friendly_brep_error(
                        exc, hint="extrude face impossible"
                    )
                ) from exc

    if kind in ("fillet", "bevel"):
        radius = float(
            op.get("radius")
            if op.get("radius") is not None
            else (op.get("distance") if op.get("distance") is not None else 1.5)
        )
        radius = abs(radius)
        if radius <= 0:
            raise ValueError("radius fillet > 0 requis")
        return _fillet_face_safe(work, face, radius)

    if kind == "chamfer":
        length = float(
            op.get("length")
            if op.get("length") is not None
            else (
                op.get("radius")
                if op.get("radius") is not None
                else (op.get("distance") if op.get("distance") is not None else 1.0)
            )
        )
        length = abs(length)
        if length <= 0:
            raise ValueError("length chamfer > 0 requis")
        try:
            return _one_face(work, face).edges().chamfer(length)
        except Exception as exc:
            raise ValueError(
                _friendly_brep_error(
                    exc,
                    hint=f"chanfrein {length:g} mm trop grand pour cette face",
                )
            ) from exc

    if kind in ("hole", "vissage"):
        diameter = float(op.get("diameter") or op.get("d") or 4.0)
        depth = op.get("depth")
        x = float(op.get("x") or 0)
        y = float(op.get("y") or 0)
        cb_d = op.get("cbore_diameter") or op.get("cb_d")
        cb_depth = op.get("cbore_depth") or op.get("cb_depth")
        wp = (
            _one_face(work, face)
            .workplane(centerOption="CenterOfMass")
            .center(x, y)
        )
        if cb_d and cb_depth:
            return wp.cboreHole(
                diameter,
                float(cb_d),
                float(cb_depth),
                depth=float(depth) if depth is not None else None,
            )
        if depth is not None:
            return wp.hole(diameter, depth=float(depth))
        return wp.hole(diameter)

    if kind in ("pocket", "inset"):
        depth = abs(float(op.get("depth") or 3))
        inset = abs(float(op.get("inset") or 2))
        sx = float(op.get("sx") or 0)
        sy = float(op.get("sy") or 0)
        face_wp = _one_face(work, face)
        wp = face_wp.workplane(centerOption="CenterOfMass")
        if sx > 0 and sy > 0:
            return wp.rect(sx, sy).cutBlind(-depth)
        # inset = marge depuis les bords (offset négatif du contour face)
        try:
            return wp.offset2D(-inset).cutBlind(-depth)
        except Exception:
            try:
                fbb = face_wp.val().BoundingBox()
                dims = sorted([fbb.xlen, fbb.ylen, fbb.zlen], reverse=True)
                rx = max(dims[0] - 2 * inset, 1.0)
                ry = max(dims[1] - 2 * inset, 1.0)
                return wp.rect(rx, ry).cutBlind(-depth)
            except Exception as exc:
                raise ValueError(
                    _friendly_brep_error(
                        exc,
                        hint="inset/poche impossible sur cette face",
                    )
                ) from exc

    # Esquisse / pad / cut / booléens : gérés dans _rebuild (état sketch)
    if kind in (
        "sketch",
        "pad",
        "cut",
        "boolean_union",
        "boolean_cut",
        "boolean_intersect",
        "union",
        "cut_bool",
        "intersect",
    ):
        raise ValueError(f"op '{kind}' doit passer par _rebuild")

    raise ValueError(f"opération inconnue: {kind}")


def _draw_entities(wp: Any, entities: list[dict[str, Any]] | None) -> Any:
    """Ajoute des profils 2D (rect / circle / poly) sur le workplane courant."""
    ents = entities or []
    if not ents:
        # Profil par défaut : rectangle 30×20
        return wp.rect(30, 20)
    out = wp
    for i, ent in enumerate(ents):
        if not isinstance(ent, dict):
            continue
        et = str(ent.get("type") or ent.get("kind") or "rect").lower()
        x = float(ent.get("x") or 0)
        y = float(ent.get("y") or 0)
        centered = out if i == 0 else out
        if abs(x) > 1e-9 or abs(y) > 1e-9:
            centered = centered.center(x, y)
        if et in ("rect", "rectangle", "box2d"):
            sx = float(ent.get("sx") or ent.get("width") or 30)
            sy = float(ent.get("sy") or ent.get("height") or 20)
            centered = centered.rect(sx, sy)
        elif et in ("circle", "cercle"):
            r = float(
                ent.get("radius")
                or ent.get("r")
                or ((float(ent.get("diameter") or 10)) / 2)
            )
            centered = centered.circle(r)
        elif et in ("poly", "polygon", "polyline"):
            pts = ent.get("points") or []
            if len(pts) >= 3:
                coords = [(float(p[0]), float(p[1])) for p in pts]
                centered = centered.polyline(coords).close()
            else:
                centered = centered.rect(20, 12)
        else:
            centered = centered.rect(20, 12)
        out = centered
    return out


def _tool_solid(op: dict[str, Any]) -> Any:
    """Solide outil pour booléen (box/cylinder/sphere + translation)."""
    tool = str(op.get("tool") or op.get("kind") or "box").lower()
    x = float(op.get("x") or 0)
    y = float(op.get("y") or 0)
    z = float(op.get("z") or 0)
    if tool in ("cylinder", "cylindre"):
        r = float(op.get("radius") or ((float(op.get("diameter") or 10)) / 2))
        h = float(op.get("height") or op.get("sz") or 40)
        solid = cq.Workplane("XY").cylinder(h, r)
    elif tool in ("sphere", "sphère"):
        r = float(op.get("radius") or 10)
        solid = cq.Workplane("XY").sphere(r)
    else:
        sx = float(op.get("sx") or 20)
        sy = float(op.get("sy") or 20)
        sz = float(op.get("sz") or op.get("height") or 20)
        solid = cq.Workplane("XY").box(sx, sy, sz)
    if abs(x) > 1e-9 or abs(y) > 1e-9 or abs(z) > 1e-9:
        solid = solid.translate((x, y, z))
    return solid


def _apply_pad_cut(
    work: Any,
    sketch: dict[str, Any] | None,
    op: dict[str, Any],
    *,
    cut: bool,
) -> Any:
    entities = op.get("entities") or (sketch or {}).get("entities")
    face_key = op.get("face") or (sketch or {}).get("face") or "top"
    dist = float(
        op.get("distance")
        or op.get("depth")
        or op.get("height")
        or (5 if not cut else 3)
    )
    if work is None:
        wp = _draw_entities(cq.Workplane("XY"), entities)
        return wp.cutBlind(-abs(dist)) if cut else wp.extrude(dist)
    face = _face_selector(str(face_key))
    wp = work.faces(face).workplane(centerOption="CenterOfMass")
    wp = _draw_entities(wp, entities)
    if cut:
        return wp.cutBlind(-abs(dist))
    return wp.extrude(dist)


def _rebuild(ops: list[dict[str, Any]]) -> Any:
    work = None
    sketch: dict[str, Any] | None = None
    for op in ops:
        kind = str(op.get("op") or "").lower()
        if kind == "sketch":
            sketch = op
            continue
        if kind == "pad":
            work = _apply_pad_cut(work, sketch, op, cut=False)
            continue
        if kind == "cut":
            work = _apply_pad_cut(work, sketch, op, cut=True)
            continue
        if kind in ("boolean_union", "union"):
            if work is None:
                raise ValueError("boolean_union nécessite un solide de base")
            work = work.union(_tool_solid(op))
            continue
        if kind in ("boolean_cut", "cut_bool"):
            if work is None:
                raise ValueError("boolean_cut nécessite un solide de base")
            work = work.cut(_tool_solid(op))
            continue
        if kind in ("boolean_intersect", "intersect"):
            if work is None:
                raise ValueError("boolean_intersect nécessite un solide de base")
            work = work.intersect(_tool_solid(op))
            continue
        work = _apply_op(work, op)
    if work is None:
        raise ValueError("stack d'ops vide (esquisse seule sans pad ?)")
    return work


def _owner_ok(doc: dict[str, Any] | None, user_id: str) -> bool:
    """Fail-closed : sans user_id appelant, sans doc, ou sans owner → inaccessible."""
    uid = (user_id or "").strip()
    if not uid or not doc:
        return False
    owner = str(doc.get("user_id") or "").strip()
    if not owner:
        return False
    return owner == uid


def _doc_to_mesh_meta(doc: dict[str, Any]) -> dict[str, Any]:
    stl = Path(doc.get("stl_path") or doc.get("path") or _stl_path(doc["id"]))
    if not stl.is_file():
        alt = _meshes_dir() / f"{doc['id']}.stl"
        if alt.is_file():
            stl = alt
    meta = {
        "id": doc["id"],
        "name": doc.get("name") or f"{doc['id']}.stl",
        "path": str(stl),
        "source": str(doc.get("source") or "atelier"),
        "created_at": doc.get("created_at") or _now(),
        "bytes": stl.stat().st_size if stl.is_file() else 0,
        "part_id": doc["id"],
        "ops_count": len(doc.get("ops") or []),
        "atelier": True,
        "ops": doc.get("ops") or [],
    }
    owner = str(doc.get("user_id") or "").strip()
    if owner:
        meta["user_id"] = owner
    return meta


def _sync_mesh_index(doc: dict[str, Any]) -> dict[str, Any]:
    """Copie/indexe aussi dans ~/.sindia/meshes pour la liste existante."""
    meta = _doc_to_mesh_meta(doc)
    mid = doc["id"]
    stl_src = Path(meta["path"])
    stl_dst = _meshes_dir() / f"{mid}.stl"
    if stl_src.is_file():
        stl_dst.write_bytes(stl_src.read_bytes())
        meta["path"] = str(stl_dst)
        meta["bytes"] = stl_dst.stat().st_size
    index = {
        **meta,
        "atelier": True,
        "ops": doc.get("ops") or [],
    }
    (_meshes_dir() / f"{mid}.json").write_text(
        json.dumps(index, indent=2, ensure_ascii=False),
        encoding="utf-8",
    )
    return index


def _finish(doc: dict[str, Any], reply: str) -> dict[str, Any]:
    err = _require_cq()
    if err:
        return err
    try:
        solid = _rebuild(doc.get("ops") or [])
        dest = _stl_path(doc["id"])
        _export_stl(solid, dest)
        step = _step_path(doc["id"])
        try:
            _export_step(solid, step)
            doc["step_path"] = str(step)
        except Exception:
            doc.pop("step_path", None)
        doc["stl_path"] = str(dest)
        doc["path"] = str(dest)
        doc["source"] = "atelier"
        doc["bytes"] = dest.stat().st_size if dest.is_file() else 0
        _save_doc(doc)
        mesh = _sync_mesh_index(doc)
        return {
            "ok": True,
            "part": doc,
            "mesh": mesh,
            "ops": doc.get("ops") or [],
            "reply": reply,
            "element": Path(str(doc.get("name") or "piece")).stem.replace(".stl", ""),
            "set_name": "pieces_3d",
            "media_uri": f"file://{mesh['path']}",
            "step_path": doc.get("step_path"),
        }
    except Exception as e:
        return {
            "ok": False,
            "error": _friendly_brep_error(e),
            "part_id": doc.get("id"),
        }


# --- API tools ---


def _seed_op(
    kind: str,
    *,
    sx: float | None = None,
    sy: float | None = None,
    sz: float | None = None,
    width: float | None = None,
    depth: float | None = None,
    height: float | None = None,
    thickness: float | None = None,
    radius: float | None = None,
    diameter: float | None = None,
    radius1: float | None = None,
    radius2: float | None = None,
    radius_major: float | None = None,
    radius_minor: float | None = None,
) -> dict[str, Any]:
    seed = kind.strip().lower()
    aliases = {
        "cube": "box",
        "plaque": "box",
        "boite": "box",
        "boîte": "box",
        "cylindre": "cylinder",
        "sphère": "sphere",
        "sphere": "sphere",
        "cône": "cone",
        "cone": "cone",
        "tore": "torus",
        "coin": "wedge",
        "equerre": "bracket",
        "équerre": "bracket",
    }
    seed = aliases.get(seed, seed)
    if seed == "bracket":
        return {
            "op": "bracket",
            "width": float(width or sx or 40),
            "depth": float(depth or sy or 25),
            "height": float(height or sz or 20),
            "thickness": float(thickness or 3),
        }
    if seed == "cylinder":
        r = float(radius or ((diameter / 2) if diameter else 10))
        return {
            "op": "cylinder",
            "radius": r,
            "height": float(height or sz or 30),
        }
    if seed == "sphere":
        return {
            "op": "sphere",
            "radius": float(radius or ((diameter / 2) if diameter else 15)),
        }
    if seed == "cone":
        return {
            "op": "cone",
            "radius1": float(radius1 or radius or 15),
            "radius2": float(radius2 if radius2 is not None else 0),
            "height": float(height or sz or 30),
        }
    if seed == "torus":
        return {
            "op": "torus",
            "radius_major": float(radius_major or radius or 20),
            "radius_minor": float(radius_minor or 4),
        }
    if seed == "wedge":
        return {
            "op": "wedge",
            "sx": float(sx or 40),
            "sy": float(sy or 25),
            "sz": float(sz or height or 15),
        }
    # box par défaut
    return {
        "op": "box",
        "sx": float(sx or 80),
        "sy": float(sy or 40),
        "sz": float(sz or 10),
    }


def cad_atelier_new(
    user_id: str = "",
    name: str | None = None,
    kind: str | None = None,
    sx: float | None = None,
    sy: float | None = None,
    sz: float | None = None,
    width: float | None = None,
    depth: float | None = None,
    height: float | None = None,
    thickness: float | None = None,
    radius: float | None = None,
    diameter: float | None = None,
    radius1: float | None = None,
    radius2: float | None = None,
    radius_major: float | None = None,
    radius_minor: float | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Crée une pièce atelier (primitive de base) avec stack d'ops."""
    err = _require_cq()
    if err:
        return err
    seed = (kind or "box").strip().lower()
    label = (name or query or f"{seed}_atelier").strip()
    if not label.endswith(".stl"):
        label = f"{label}.stl"
    part_id = str(uuid.uuid4())
    op = _seed_op(
        seed,
        sx=sx,
        sy=sy,
        sz=sz,
        width=width,
        depth=depth,
        height=height,
        thickness=thickness,
        radius=radius,
        diameter=diameter,
        radius1=radius1,
        radius2=radius2,
        radius_major=radius_major,
        radius_minor=radius_minor,
    )
    doc = {
        "id": part_id,
        "name": label,
        "created_at": _now(),
        "updated_at": _now(),
        "ops": [op],
        "stl_path": str(_stl_path(part_id)),
        "backend": "cadquery",
    }
    uid = (user_id or "").strip()
    if uid:
        doc["user_id"] = uid
    return _finish(doc, f"Atelier : {op['op']} « {label} »")


def cad_atelier_get(
    user_id: str = "",
    part_id: str | None = None,
    mesh_id: str | None = None,
) -> dict[str, Any]:
    pid = (part_id or mesh_id or "").strip()
    if not pid:
        return {"ok": False, "error": "part_id requis"}
    doc = _load_doc(pid)
    if not doc:
        return {"ok": False, "error": f"pièce atelier introuvable: {pid}"}
    if not _owner_ok(doc, user_id):
        return {"ok": False, "error": "accès refusé", "forbidden": True}
    return {
        "ok": True,
        "part": doc,
        "mesh": _doc_to_mesh_meta(doc),
        "ops": doc.get("ops") or [],
        "reply": f"{doc.get('name')} — {len(doc.get('ops') or [])} op(s)",
    }


def _ensure_stl(doc: dict[str, Any]) -> dict[str, Any]:
    """Régénère le STL si le fichier a disparu (ops encore présentes)."""
    err = _require_cq()
    if err:
        return doc
    stl = Path(doc.get("stl_path") or doc.get("path") or _stl_path(str(doc.get("id") or "")))
    if stl.is_file():
        return doc
    ops = doc.get("ops") or []
    if not ops or not doc.get("id"):
        return doc
    try:
        solid = _rebuild(ops)
        dest = _stl_path(str(doc["id"]))
        _export_stl(solid, dest)
        doc["stl_path"] = str(dest)
        doc["path"] = str(dest)
        doc["source"] = doc.get("source") or "atelier"
        doc["bytes"] = dest.stat().st_size
        _save_doc(doc)
        _sync_mesh_index(doc)
    except Exception:
        pass
    return doc


def cad_atelier_list(user_id: str = "") -> dict[str, Any]:
    parts = []
    for p in sorted(_parts_dir().glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        try:
            doc = json.loads(p.read_text(encoding="utf-8"))
            if doc.get("id"):
                if not _owner_ok(doc, user_id):
                    continue
                doc = _ensure_stl(doc)
                parts.append(doc)
        except Exception:
            continue
    return {
        "ok": True,
        "parts": parts,
        "count": len(parts),
        "reply": f"{len(parts)} pièce(s) atelier",
    }


def cad_atelier_op(
    user_id: str = "",
    part_id: str | None = None,
    mesh_id: str | None = None,
    op: str | None = None,
    face: str | None = None,
    distance: float | None = None,
    height: float | None = None,
    radius: float | None = None,
    length: float | None = None,
    diameter: float | None = None,
    depth: float | None = None,
    inset: float | None = None,
    sx: float | None = None,
    sy: float | None = None,
    sz: float | None = None,
    x: float | None = None,
    y: float | None = None,
    z: float | None = None,
    cbore_diameter: float | None = None,
    cbore_depth: float | None = None,
    entities: list[dict[str, Any]] | None = None,
    tool: str | None = None,
    full_side: float | bool | None = None,
    query: str | None = None,
) -> dict[str, Any]:
    """Ajoute une op (extrude, sketch/pad/cut, booléens, fillet, hole…)."""
    err = _require_cq()
    if err:
        return err
    pid = (part_id or mesh_id or "").strip()
    if not pid:
        listed = cad_atelier_list(user_id)
        parts = listed.get("parts") or []
        if parts:
            pid = str(parts[0].get("id") or "")
    if not pid:
        return {
            "ok": False,
            "error": "part_id requis — crée d'abord une pièce atelier",
        }
    doc = _load_doc(pid)
    if not doc:
        return {"ok": False, "error": f"pièce atelier introuvable: {pid}"}
    if not _owner_ok(doc, user_id):
        return {"ok": False, "error": "accès refusé", "forbidden": True}
    kind = (op or "").strip().lower()
    if not kind and query:
        q = query.lower()
        if "fillet" in q or "bevel" in q or "arrondi" in q:
            kind = "fillet"
        elif "chamfer" in q or "chanfrein" in q:
            kind = "chamfer"
        elif "esquisse" in q or "sketch" in q:
            kind = "sketch"
        elif "pad" in q:
            kind = "pad"
        elif "boolean" in q and "union" in q:
            kind = "boolean_union"
        elif "boolean" in q and ("cut" in q or "soustr" in q):
            kind = "boolean_cut"
        elif "extrude" in q or "extrusion" in q:
            kind = "extrude"
        elif "vissage" in q or "trou" in q or "hole" in q:
            kind = "hole"
        elif "pocket" in q or "inset" in q or "poche" in q:
            kind = "pocket"
        elif "cut" in q:
            kind = "cut"
    if not kind:
        return {
            "ok": False,
            "error": (
                "op requis: extrude|fillet|chamfer|hole|pocket|sketch|pad|cut|"
                "boolean_union|boolean_cut|boolean_intersect"
            ),
        }

    aliases = {
        "bevel": "fillet",
        "vissage": "hole",
        "inset": "pocket",
        "union": "boolean_union",
        "cut_bool": "boolean_cut",
        "intersect": "boolean_intersect",
    }
    kind = aliases.get(kind, kind)

    entry: dict[str, Any] = {"op": kind}
    if face:
        entry["face"] = face
    elif kind not in ("boolean_union", "boolean_cut", "boolean_intersect"):
        entry["face"] = "top"
    for key, val in (
        ("distance", distance),
        ("height", height),
        ("radius", radius),
        ("length", length),
        ("diameter", diameter),
        ("depth", depth),
        ("inset", inset),
        ("sx", sx),
        ("sy", sy),
        ("sz", sz),
        ("x", x),
        ("y", y),
        ("z", z),
        ("cbore_diameter", cbore_diameter),
        ("cbore_depth", cbore_depth),
    ):
        if val is not None:
            entry[key] = float(val)
    if entities:
        entry["entities"] = entities
    if tool:
        entry["tool"] = str(tool).strip().lower()
    if full_side:
        entry["full_side"] = True

    if entry["op"] == "fillet":
        if "radius" not in entry and "distance" in entry:
            entry["radius"] = abs(float(entry["distance"]))
        entry.setdefault("radius", 1.5)
        entry["radius"] = abs(float(entry["radius"]))
        entry.pop("distance", None)
        entry.pop("depth", None)
        entry.pop("length", None)
    if entry["op"] == "chamfer":
        if "length" not in entry:
            if "distance" in entry:
                entry["length"] = abs(float(entry["distance"]))
            elif "radius" in entry:
                entry["length"] = abs(float(entry["radius"]))
        entry.setdefault("length", 1.0)
        entry["length"] = abs(float(entry["length"]))
        entry.pop("distance", None)
    if entry["op"] == "extrude" and "distance" not in entry and "height" not in entry:
        entry["distance"] = 5.0
    if entry["op"] == "hole" and "diameter" not in entry:
        entry["diameter"] = 4.0
    if entry["op"] == "pocket":
        entry.setdefault("depth", 3.0)
        entry.setdefault("inset", 2.0)
        entry["depth"] = abs(float(entry["depth"]))
        entry["inset"] = abs(float(entry["inset"]))
    if entry["op"] == "sketch" and "entities" not in entry:
        entry["entities"] = [
            {
                "type": "rect",
                "sx": float(entry.get("sx") or 30),
                "sy": float(entry.get("sy") or 20),
            }
        ]
    if entry["op"] == "pad":
        entry.setdefault("distance", 10.0)
        if "entities" not in entry and entry.get("sx") and entry.get("sy"):
            entry["entities"] = [
                {"type": "rect", "sx": float(entry["sx"]), "sy": float(entry["sy"])}
            ]
    if entry["op"] == "cut":
        entry.setdefault("depth", 3.0)
        if "entities" not in entry:
            if entry.get("radius") or entry.get("diameter"):
                entry["entities"] = [
                    {
                        "type": "circle",
                        "radius": float(
                            entry.get("radius")
                            or (float(entry.get("diameter") or 8) / 2)
                        ),
                    }
                ]
            elif entry.get("sx") and entry.get("sy"):
                entry["entities"] = [
                    {"type": "rect", "sx": float(entry["sx"]), "sy": float(entry["sy"])}
                ]
    if entry["op"] in ("boolean_union", "boolean_cut", "boolean_intersect"):
        entry.setdefault("tool", "box")
        entry.setdefault("sx", 15.0)
        entry.setdefault("sy", 15.0)
        entry.setdefault("sz", 15.0)

    if entry["op"] == "sketch":
        doc.setdefault("ops", []).append(entry)
        _save_doc(doc)
        stl = Path(str(doc.get("stl_path") or ""))
        return {
            "ok": True,
            "part": doc,
            "mesh": _doc_to_mesh_meta(doc) if stl.is_file() else None,
            "ops": doc.get("ops") or [],
            "reply": f"Esquisse enregistrée ({len(entry.get('entities') or [])} entité(s))",
        }

    doc.setdefault("ops", []).append(entry)
    return _finish(doc, f"Atelier : {entry['op']} — {doc.get('name')}")


def cad_atelier_undo(
    user_id: str = "",
    part_id: str | None = None,
    mesh_id: str | None = None,
) -> dict[str, Any]:
    """Annule la dernière opération (garde au moins le seed)."""
    pid = (part_id or mesh_id or "").strip()
    if not pid:
        listed = cad_atelier_list(user_id)
        parts = listed.get("parts") or []
        if parts:
            pid = str(parts[0].get("id") or "")
    if not pid:
        return {"ok": False, "error": "part_id requis"}
    doc = _load_doc(pid)
    if not doc:
        return {"ok": False, "error": f"pièce atelier introuvable: {pid}"}
    if not _owner_ok(doc, user_id):
        return {"ok": False, "error": "accès refusé", "forbidden": True}
    ops = list(doc.get("ops") or [])
    if len(ops) <= 1:
        return {"ok": False, "error": "rien à annuler (solide de base)"}
    removed = ops.pop()
    doc["ops"] = ops
    # Si on retombe sur une esquisse seule, OK tant qu'il reste un seed solide
    try:
        return _finish(doc, f"Atelier : undo {removed.get('op')} — reste {len(ops)} op(s)")
    except Exception:
        _save_doc(doc)
        return {
            "ok": True,
            "part": doc,
            "ops": ops,
            "reply": f"Undo {removed.get('op')} (rebuild différé)",
        }


def cad_atelier_set_ops(
    user_id: str = "",
    part_id: str | None = None,
    ops: list[dict[str, Any]] | None = None,
    keep: int | None = None,
) -> dict[str, Any]:
    """Remplace ou tronque la stack d'ops puis rebuild (arbre éditable)."""
    pid = (part_id or "").strip()
    if not pid:
        return {"ok": False, "error": "part_id requis"}
    doc = _load_doc(pid)
    if not doc:
        return {"ok": False, "error": f"pièce atelier introuvable: {pid}"}
    if not _owner_ok(doc, user_id):
        return {"ok": False, "error": "accès refusé", "forbidden": True}
    current = list(doc.get("ops") or [])
    if keep is not None:
        k = max(1, int(keep))
        doc["ops"] = current[:k]
    elif ops is not None:
        if not ops:
            return {"ok": False, "error": "ops vide interdit"}
        doc["ops"] = list(ops)
    else:
        return {"ok": False, "error": "ops ou keep requis"}
    return _finish(doc, f"Atelier : historique → {len(doc['ops'])} op(s)")


def cad_atelier_export_step(
    user_id: str = "",
    part_id: str | None = None,
    mesh_id: str | None = None,
) -> dict[str, Any]:
    """Exporte / régénère le STEP de la pièce."""
    err = _require_cq()
    if err:
        return err
    pid = (part_id or mesh_id or "").strip()
    if not pid:
        return {"ok": False, "error": "part_id requis"}
    doc = _load_doc(pid)
    if not doc:
        return {"ok": False, "error": f"pièce atelier introuvable: {pid}"}
    if not _owner_ok(doc, user_id):
        return {"ok": False, "error": "accès refusé", "forbidden": True}
    try:
        solid = _rebuild(doc.get("ops") or [])
        dest = _step_path(pid)
        _export_step(solid, dest)
        doc["step_path"] = str(dest)
        _save_doc(doc)
        return {
            "ok": True,
            "part": doc,
            "step_path": str(dest),
            "bytes": dest.stat().st_size,
            "reply": f"STEP exporté : {dest.name}",
        }
    except Exception as e:
        return {"ok": False, "error": str(e)}


def cad_atelier_backends(user_id: str = "") -> dict[str, Any]:
    return {
        "ok": True,
        "cadquery": _HAS_CQ,
        "trimesh": _HAS_TRIMESH,
        "parts_dir": str(_parts_dir()),
        "faces": list(FACE_SEL.keys()),
        "primitives": [
            "box",
            "cylinder",
            "sphere",
            "cone",
            "torus",
            "wedge",
            "bracket",
        ],
        "ops": [
            "box",
            "cylinder",
            "sphere",
            "cone",
            "torus",
            "wedge",
            "bracket",
            "sketch",
            "pad",
            "cut",
            "extrude",
            "fillet",
            "bevel",
            "chamfer",
            "hole",
            "vissage",
            "pocket",
            "inset",
            "boolean_union",
            "boolean_cut",
            "boolean_intersect",
        ],
        "reply": (
            f"Atelier CAD : cadquery={'oui' if _HAS_CQ else 'non'} — "
            f"esquisse/pad/cut + booléens + STEP"
        ),
    }
