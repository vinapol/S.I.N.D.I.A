"""Consigne atelier CAD → plan JSON (LLM) → exécution CadQuery.

Pas de fast_path regex : le modèle mappe le français libre vers
{action, kind/op, params}, puis on appelle cad_atelier_*.
"""

from __future__ import annotations

import json
import re
from typing import Any

from input.ollama_chat import ollama_chat
from tools.cad_atelier import (
    cad_atelier_new,
    cad_atelier_op,
    cad_atelier_undo,
)

_THINK_RE = re.compile(r"<think>.*?</think>", flags=re.S | re.I)

_SYSTEM = """Tu es un parseur CAD pour l'atelier SINDIA (CadQuery).
Réponds UNIQUEMENT un objet JSON valide, sans markdown, sans texte autour.

Schéma :
{
  "action": "new" | "op" | "undo" | "none",
  "kind": "box"|"cylinder"|"sphere"|"cone"|"torus"|"wedge"|"bracket"|null,
  "op": "extrude"|"fillet"|"chamfer"|"hole"|"pocket"|"sketch"|"pad"|"cut"|"boolean_union"|"boolean_cut"|"boolean_intersect"|null,
  "params": {
    "sx": number|null, "sy": number|null, "sz": number|null,
    "diameter": number|null, "radius": number|null, "height": number|null,
    "distance": number|null, "depth": number|null, "inset": number|null,
    "length": number|null, "face": "top"|"bottom"|"front"|"back"|"left"|"right"|null,
    "tool": "box"|"cylinder"|"sphere"|null,
    "x": number|null, "y": number|null, "z": number|null,
    "name": string|null
  },
  "reply": "phrase courte FR confirmant ce que tu as compris"
}

Règles :
- "new" = créer une forme de base. cube/plaque/boîte → kind=box (sx=longueur, sy=largeur, sz=hauteur).
  cylindre → kind=cylinder (diameter ou radius + height).
- "créé/crée/créer/génère/fais un …" = action new. Dimensions de création TOUJOURS > 0.
- "op" = modifier la pièce existante : extrude, fillet, trou, pocket, sketch, pad, cut, boolean_*.
  Si une pièce est déjà active (contexte) et le message parle d'extrude / reculer / fillet /
  trou / poche → action DOIT être "op" (jamais "new").
- Extrude / push-pull : params.distance (mm). Positif = pousser la face vers l'extérieur.
  Négatif OU verbe "recule/enfonce" = distance négative = enfoncer UNIQUEMENT la zone
  plane sélectionnée (hors fillet/bevel). NE PAS mettre la valeur dans sx/sy/sz.
  "réduire la hauteur" / "tout le dessus" / full_side → params.full_side=true (coupe bbox).
- Extrude sans sx/sy = profil complet de la face. Pad/cut = esquisse puis extrusion/découpe.
- "undo"/"annule" = undo.
- Si ce n'est pas du modelage (calcul d'aire, blabla) → action "none".
- Dimensions en millimètres. "de 10 de largeur par 20 de longueur par 5 de hauteur"
  → box sx=20 sy=10 sz=5.
- Ne invente pas d'ops hors liste. params absents = null (pas 0 sauf si dit).
"""


_FACE_ALIASES = {
    "haut": "top",
    "bas": "bottom",
    "avant": "front",
    "arriere": "back",
    "arrière": "back",
}


def _norm_face(raw: str | None, fallback: str | None = None) -> str | None:
    if not raw:
        return fallback
    f = str(raw).strip().lower()
    return _FACE_ALIASES.get(f, f)


def _parse_mm(low: str) -> float | None:
    mm = re.search(r"(-?\d+(?:[.,]\d+)?)\s*mm", low)
    if not mm:
        mm = re.search(
            r"(?:de|d['’])\s*(-?\d+(?:[.,]\d+)?)(?!\s*[x×])",
            low,
        )
    if not mm:
        return None
    try:
        return float(mm.group(1).replace(",", "."))
    except ValueError:
        return None


def _face_from_msg(low: str, fallback: str | None) -> str | None:
    face_hit = re.search(
        r"\bface\s+(top|bottom|front|back|left|right|haut|bas)\b", low
    )
    return _norm_face(face_hit.group(1) if face_hit else None, fallback)


def _op_plan(
    op: str,
    params: dict[str, Any],
    reply: str,
) -> dict[str, Any]:
    return {
        "ok": True,
        "action": "op",
        "kind": None,
        "op": op,
        "params": params,
        "reply": reply,
        "raw_plan": {"source": "deterministic"},
    }


def _deterministic_plan(
    message: str,
    *,
    part_id: str | None = None,
    face: str | None = None,
) -> dict[str, Any] | None:
    """Parseur strict pour consignes d'op fréquentes (évite les hallucinations LLM)."""
    msg = (message or "").strip()
    if not msg:
        return None
    low = msg.lower()
    creating = bool(
        re.search(r"\b(?:cr[eé]e|cr[eé]er|g[eé]n[eè]re|fais\s+un)\b", low)
    )

    if re.search(r"\b(?:annule|annuler|undo)\b", low):
        return {
            "ok": True,
            "action": "undo",
            "kind": None,
            "op": None,
            "params": {},
            "reply": "Annulation de la dernière opération.",
            "raw_plan": {"source": "deterministic"},
        }

    face_arg = _face_from_msg(low, face)
    val = _parse_mm(low)

    # Inset / poche — AVANT chamfer (le LLM confond souvent « inset »).
    if re.search(r"\b(?:inset|poche|pocket|fraisage)\b", low) and not creating:
        depth = abs(val) if val is not None else 2.0
        inset = depth  # « inset 2mm » = marge 2 + profondeur 2 par défaut
        # « inset 2 profondeur 3 »
        d2 = re.search(
            r"profondeur\s*(?:de\s+)?(-?\d+(?:[.,]\d+)?)", low
        )
        if d2:
            try:
                depth = abs(float(d2.group(1).replace(",", ".")))
            except ValueError:
                pass
        params: dict[str, Any] = {"depth": depth, "inset": inset}
        if face_arg:
            params["face"] = face_arg
        return _op_plan(
            "pocket",
            params,
            f"Poche / inset {inset:g} mm, profondeur {depth:g} mm"
            + (f" sur {face_arg}" if face_arg else ""),
        )

    # Fillet / bevel / arrondi
    if re.search(r"\b(?:fillet|bevel|arrondi)\b", low) and not creating:
        radius = abs(val) if val is not None else 1.5
        params = {"radius": radius}
        if face_arg:
            params["face"] = face_arg
        return _op_plan(
            "fillet",
            params,
            f"Fillet r={radius:g} mm" + (f" face {face_arg}" if face_arg else ""),
        )

    # Chanfrein (mot explicite seulement — pas « inset »)
    if re.search(r"\b(?:chamfer|chanfrein)\b", low) and not creating:
        length = abs(val) if val is not None else 1.0
        params = {"length": length}
        if face_arg:
            params["face"] = face_arg
        return _op_plan(
            "chamfer",
            params,
            f"Chanfrein {length:g} mm" + (f" face {face_arg}" if face_arg else ""),
        )

    # Trou / vissage
    if re.search(r"\b(?:trou|hole|vissage)\b", low) and not creating:
        diameter = abs(val) if val is not None else 4.0
        params = {"diameter": diameter}
        if face_arg:
            params["face"] = face_arg
        return _op_plan(
            "hole",
            params,
            f"Trou Ø{diameter:g} mm" + (f" face {face_arg}" if face_arg else ""),
        )

    # Reculer / extrude (±N mm)
    recule = bool(
        re.search(
            r"\b(?:recul(?:e|er)|enfonc(?:e|er)|pousse\s+vers\s+l['’]?int[eé]rieur)\b",
            low,
        )
    )
    extrude = bool(re.search(r"\b(?:extrude|extrusion|push[\s-]?pull|bossage)\b", low))
    if (recule or extrude) and not creating:
        dist = val
        if dist is None:
            dist = -3.0 if recule else 5.0
        if recule and dist > 0:
            dist = -abs(dist)
        params = {"distance": dist}
        if face_arg:
            params["face"] = face_arg
        if re.search(
            r"\b(?:toute\s+la\s+hauteur|tout\s+le\s+(?:dessus|c[oô]t[eé])|"
            r"y\s+compris\s+(?:le\s+)?(?:fillet|bevel|arrondi)|full[_\s-]?side)\b",
            low,
        ):
            params["full_side"] = 1.0
        if part_id or extrude or recule:
            return _op_plan(
                "extrude",
                params,
                (
                    f"Face {face_arg or 'active'} "
                    f"{'reculée' if dist < 0 else 'extrudée'} de {dist:g} mm"
                ),
            )

    return None


def _extract_json(text: str) -> dict[str, Any]:
    text = _THINK_RE.sub("", text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        data = json.loads(text)
        if isinstance(data, dict):
            return data
    except json.JSONDecodeError:
        pass
    m = re.search(r"\{.*\}", text, flags=re.S)
    if not m:
        raise ValueError("réponse LLM sans JSON")
    blob = m.group(0)
    blob = re.sub(r",\s*}", "}", blob)
    blob = re.sub(r",\s*]", "]", blob)
    data = json.loads(blob)
    if not isinstance(data, dict):
        raise ValueError("JSON CAD invalide")
    return data


def _clean_params(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    out: dict[str, Any] = {}
    for k, v in raw.items():
        if v is None or v == "":
            continue
        if k == "face" and isinstance(v, str):
            f = v.strip().lower()
            aliases = {"haut": "top", "bas": "bottom", "avant": "front", "arriere": "back", "arrière": "back"}
            out["face"] = aliases.get(f, f)
            continue
        if k == "name" and isinstance(v, str):
            out["name"] = v.strip()[:120]
            continue
        try:
            out[k] = float(v) if not isinstance(v, (int, float)) else float(v)
        except (TypeError, ValueError):
            continue
    return out


def interpret_cad_consigne(
    message: str,
    *,
    part_id: str | None = None,
    face: str | None = None,
) -> dict[str, Any]:
    """Plan CAD structuré : déterministe d'abord, sinon LLM."""
    msg = (message or "").strip()
    if not msg:
        return {"ok": False, "error": "consigne vide", "action": "none"}

    det = _deterministic_plan(msg, part_id=part_id, face=face)
    if det:
        return det

    ctx = []
    if part_id:
        ctx.append(f"pièce courante id={part_id} (déjà créée — privilégie action op)")
    if face:
        ctx.append(f"face sélectionnée={face}")
    ctx_line = ("Contexte: " + ", ".join(ctx)) if ctx else "Contexte: aucune pièce active."
    try:
        raw = ollama_chat(
            [
                {"role": "system", "content": _SYSTEM},
                {"role": "system", "content": ctx_line},
                {"role": "user", "content": msg},
            ],
            role="parse",
            temperature=0.0,
            think=False,
            timeout=60.0,
        )
        plan = _extract_json(raw)
    except Exception as exc:
        return {
            "ok": False,
            "error": f"interprétation CAD impossible: {exc}",
            "action": "none",
        }
    action = str(plan.get("action") or "none").strip().lower()
    if action not in {"new", "op", "undo", "none"}:
        action = "none"
    kind = plan.get("kind")
    op = plan.get("op")
    params = _clean_params(plan.get("params"))
    reply = str(plan.get("reply") or "").strip()[:240]

    # Garde-fou : pièce active + extrude/recul → op, pas new.
    low = msg.lower()
    if part_id and action == "new" and (
        re.search(r"\b(?:extrude|extrusion|recul|enfonc|fillet|pocket|trou|hole)\b", low)
        or (op and str(op).lower() in {"extrude", "fillet", "pocket", "hole", "cut", "pad"})
    ):
        action = "op"
        op = op or "extrude"
        if "distance" not in params:
            for key in ("sz", "height", "depth"):
                if key in params:
                    params["distance"] = float(params.pop(key))
                    break
        if re.search(r"\b(?:recul|enfonc)\b", low) and float(params.get("distance") or 0) > 0:
            params["distance"] = -abs(float(params["distance"]))
        if face and "face" not in params:
            params["face"] = face
        kind = None

    # Si le message ne nomme pas de face, imposer la face sélectionnée (UI).
    if (
        action == "op"
        and face
        and not re.search(
            r"\bface\s+(top|bottom|front|back|left|right|haut|bas)\b",
            low,
        )
    ):
        params["face"] = face

    return {
        "ok": True,
        "action": action,
        "kind": str(kind).strip().lower() if kind else None,
        "op": str(op).strip().lower() if op else None,
        "params": params,
        "reply": reply,
        "raw_plan": plan,
    }


def run_cad_consigne(
    message: str,
    *,
    user_id: str = "",
    part_id: str | None = None,
    face: str | None = None,
    name: str | None = None,
) -> dict[str, Any]:
    """Interprète + exécute une consigne atelier."""
    plan = interpret_cad_consigne(message, part_id=part_id, face=face)
    if not plan.get("ok"):
        return plan
    action = plan.get("action")
    params = dict(plan.get("params") or {})
    spoken = plan.get("reply") or ""

    if action == "none":
        return {
            "ok": False,
            "error": spoken
            or "Consigne non CAD — ex. « crée un cube longueur 20 largeur 10 hauteur 5 »",
            "action": "none",
            "plan": plan,
        }

    if action == "undo":
        out = cad_atelier_undo(user_id=user_id, part_id=part_id, mesh_id=part_id)
        if out.get("ok"):
            out["reply"] = spoken or out.get("reply") or "Dernière op annulée."
        out["plan"] = plan
        return out

    if action == "new":
        kind = plan.get("kind") or "box"
        label = name or params.pop("name", None) or message.strip()[:80]
        out = cad_atelier_new(
            user_id=user_id,
            name=label,
            kind=kind,
            sx=params.get("sx"),
            sy=params.get("sy"),
            sz=params.get("sz"),
            height=params.get("height"),
            radius=params.get("radius"),
            diameter=params.get("diameter"),
            radius1=params.get("radius1"),
            radius2=params.get("radius2"),
            radius_major=params.get("radius_major"),
            radius_minor=params.get("radius_minor"),
            width=params.get("width"),
            depth=params.get("depth"),
            thickness=params.get("thickness"),
            query=message[:160],
        )
        if out.get("ok"):
            out["reply"] = spoken or out.get("reply") or f"Pièce {kind} créée."
        out["plan"] = plan
        return out

    if action == "op":
        op = plan.get("op") or "extrude"
        if not part_id:
            return {
                "ok": False,
                "error": "Crée d’abord une forme de base avant d’extruder / fillet / trou.",
                "action": "op",
                "plan": plan,
            }
        face_arg = params.get("face") or face
        out = cad_atelier_op(
            user_id=user_id,
            part_id=part_id,
            op=op,
            face=str(face_arg) if face_arg else None,
            distance=params.get("distance"),
            height=params.get("height"),
            radius=params.get("radius"),
            length=params.get("length"),
            diameter=params.get("diameter"),
            depth=params.get("depth"),
            inset=params.get("inset"),
            sx=params.get("sx"),
            sy=params.get("sy"),
            sz=params.get("sz"),
            x=params.get("x"),
            y=params.get("y"),
            z=params.get("z"),
            tool=params.get("tool") if isinstance(params.get("tool"), str) else None,
            full_side=bool(params.get("full_side")),
        )
        if out.get("ok"):
            out["reply"] = spoken or out.get("reply") or f"Op {op} appliquée."
        out["plan"] = plan
        return out

    return {"ok": False, "error": f"action inconnue: {action}", "plan": plan}
