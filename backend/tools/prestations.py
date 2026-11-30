"""Catalogue des prestations facturables — choix explicite (chat / tool / UI).

Sources (dans l'ordre) :
1. ``INVOICE_PRESTATIONS`` (env) — ``id|libellé|tjm;…`` ou JSON
2. Graphe Neo4j — instances de ``prestation_facturable``
3. Repli : une seule entrée depuis ``INVOICE_DEFAULT_SERVICE`` / TJM env
"""

from __future__ import annotations

import json
import os
import re
import unicodedata
from typing import Any

from dotenv import load_dotenv
from pathlib import Path

from core.identity import DEFAULT_USER_ID

_BACKEND = Path(__file__).resolve().parent.parent
load_dotenv(_BACKEND / ".env", override=False)

_DEFAULT_TJM = float(os.getenv("MOISE_TJM") or os.getenv("SLACK_CODEUR_TJM") or "200")
_DEFAULT_SERVICE = (
    os.getenv("INVOICE_DEFAULT_SERVICE")
    or "Prestation de services informatiques : développement / intégration web, "
    "automatisations et pilotage de projet"
).strip()

_LABEL_ALIASES: dict[str, tuple[str, ...]] = {
    "dev_web": ("dev web", "développement web", "developpement web", "web", "dev"),
    "gestion_projet": (
        "gestion de projet",
        "gestion projet",
        "project management",
        "pilotage",
    ),
    "mission_freelance": (
        "mission freelance",
        "freelance",
        "mission",
    ),
}


def _fold(s: str) -> str:
    raw = unicodedata.normalize("NFKD", (s or "").casefold())
    return "".join(c for c in raw if not unicodedata.combining(c))


def _slug(s: str) -> str:
    t = re.sub(r"[^a-z0-9]+", "_", _fold(s)).strip("_")
    return t[:64] or "prestation"


def _parse_env_catalog() -> list[dict[str, Any]]:
    raw = (os.getenv("INVOICE_PRESTATIONS") or "").strip()
    if not raw:
        return []
    if raw.startswith("["):
        try:
            data = json.loads(raw)
        except Exception:
            data = None
        if isinstance(data, list):
            out: list[dict[str, Any]] = []
            for i, item in enumerate(data):
                if isinstance(item, str) and item.strip():
                    out.append(
                        {
                            "id": _slug(item),
                            "label": item.strip(),
                            "tjm": _DEFAULT_TJM,
                        }
                    )
                elif isinstance(item, dict):
                    label = str(
                        item.get("label") or item.get("description") or item.get("name") or ""
                    ).strip()
                    if not label:
                        continue
                    pid = str(item.get("id") or _slug(label)).strip() or _slug(label)
                    try:
                        tjm = float(item.get("tjm") if item.get("tjm") is not None else _DEFAULT_TJM)
                    except Exception:
                        tjm = _DEFAULT_TJM
                    out.append({"id": pid, "label": label, "tjm": tjm})
            return out
    parts = re.split(r"[;\n]+", raw)
    out = []
    for part in parts:
        part = part.strip()
        if not part:
            continue
        bits = [b.strip() for b in part.split("|")]
        if len(bits) == 1:
            out.append({"id": _slug(bits[0]), "label": bits[0], "tjm": _DEFAULT_TJM})
        elif len(bits) == 2:
            pid, label = bits[0], bits[1]
            if not label:
                label = pid
            out.append(
                {
                    "id": pid or _slug(label),
                    "label": label,
                    "tjm": _DEFAULT_TJM,
                }
            )
        else:
            pid, label, tjm_s = bits[0], bits[1], bits[2]
            try:
                tjm = float(tjm_s.replace(",", "."))
            except Exception:
                tjm = _DEFAULT_TJM
            out.append(
                {
                    "id": pid or _slug(label or pid),
                    "label": label or pid,
                    "tjm": tjm,
                }
            )
    return out


def _graph_catalog(user_id: str) -> list[dict[str, Any]]:
    try:
        from graph.neo4j_store import run

        rows = run(
            """
            MATCH (e:Symbole {user_id: $u})-[:INSTANCE]->(s:Symbole {nom: 'prestation_facturable'})
            RETURN DISTINCT e.nom AS id
            ORDER BY e.nom
            """,
            u=user_id,
        )
    except Exception:
        return []
    out: list[dict[str, Any]] = []
    for r in rows or []:
        pid = str((r or {}).get("id") or "").strip()
        if not pid or pid == "prestation_facturable":
            continue
        label = pid.replace("_", " ").strip()
        # Libellés un peu plus lisibles
        pretty = {
            "dev_web": "Développement / intégration web",
            "gestion_projet": "Gestion de projet",
            "mission_freelance": "Mission freelance",
        }.get(pid, label[:1].upper() + label[1:] if label else pid)
        out.append({"id": pid, "label": pretty, "tjm": _DEFAULT_TJM})
    return out


def _default_singleton() -> list[dict[str, Any]]:
    return [
        {
            "id": "default",
            "label": _DEFAULT_SERVICE,
            "tjm": _DEFAULT_TJM,
        }
    ]


def list_prestations(
    user_id: str = DEFAULT_USER_ID,
    **_extra: Any,
) -> dict[str, Any]:
    """Liste les prestations disponibles pour facturer."""
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    env_items = _parse_env_catalog()
    graph_items = _graph_catalog(uid) if not env_items else []
    items = env_items or graph_items or _default_singleton()
    # Dédup par id
    seen: set[str] = set()
    uniq: list[dict[str, Any]] = []
    for it in items:
        pid = str(it.get("id") or "").strip()
        if not pid or pid in seen:
            continue
        seen.add(pid)
        uniq.append(
            {
                "id": pid,
                "label": str(it.get("label") or pid).strip(),
                "tjm": float(it.get("tjm") if it.get("tjm") is not None else _DEFAULT_TJM),
            }
        )
    return {
        "ok": True,
        "data": uniq,
        "count": len(uniq),
        "source": "env" if env_items else ("graph" if graph_items else "default"),
    }


def match_prestation(
    catalog: list[dict[str, Any]],
    *,
    prestation: str | None = None,
    description: str | None = None,
    blob: str | None = None,
) -> dict[str, Any] | None:
    """Retrouve une prestation par id / libellé / aliases dans le message."""
    if not catalog:
        return None
    needles: list[str] = []
    for raw in (prestation, description):
        t = (raw or "").strip()
        if t:
            needles.append(t)
    text = (blob or "").strip()
    if text:
        # prestation: … / objet: …
        m = re.search(
            r"(?i)\b(?:prestation|objet|désignation|description)\s*[:=]\s*([^\n;]+)",
            text,
        )
        if m:
            needles.append(m.group(1).strip(" .,;"))
        needles.append(text)

    for needle in needles:
        nfold = _fold(needle)
        # Exact id
        for it in catalog:
            if _fold(str(it["id"])) == nfold or _fold(str(it["label"])) == nfold:
                return it
        # id / label contained
        for it in catalog:
            pid = _fold(str(it["id"]))
            lab = _fold(str(it["label"]))
            if len(pid) >= 3 and (pid in nfold or nfold in pid):
                return it
            if len(lab) >= 8 and (lab in nfold or nfold in lab):
                return it
        # aliases
        for it in catalog:
            pid = str(it["id"])
            for alias in _LABEL_ALIASES.get(pid, ()):
                af = _fold(alias)
                if len(af) >= 3 and re.search(rf"(?i)\b{re.escape(alias)}\b", needle):
                    return it
                if len(af) >= 5 and af in nfold:
                    return it
    return None


def resolve_prestation_for_invoice(
    user_id: str,
    *,
    prestation: str | None = None,
    description: str | None = None,
    blob: str | None = None,
) -> dict[str, Any]:
    """Décide description / tjm ou demande un choix.

    Retour :
    - ``ok`` + ``prestation`` + ``description`` + ``tjm`` si résolu
    - ``ok`` False + ``needs_choice`` si plusieurs et aucune sélection
    """
    listed = list_prestations(user_id)
    catalog = list(listed.get("data") or [])

    explicit_desc = (description or "").strip()
    if not explicit_desc and blob:
        m = re.search(
            r"(?i)\b(?:prestation|objet|désignation|description)\s*[:=]\s*([^\n;]+)",
            blob,
        )
        if m:
            explicit_desc = m.group(1).strip(" .,;")

    # 1) Texte libre du chat = source de vérité (jamais imposé par .env)
    if explicit_desc and len(explicit_desc) >= 3:
        matched = match_prestation(
            catalog,
            prestation=prestation,
            description=explicit_desc,
            blob=None,
        )
        return {
            "ok": True,
            "prestation": matched,
            "description": explicit_desc,
            "tjm": float((matched or {}).get("tjm") or _DEFAULT_TJM),
            "chosen": True,
            "free_text": True,
        }

    # 2) Id / alias catalogue cité sans phrase libre
    matched = match_prestation(
        catalog,
        prestation=prestation,
        description=None,
        blob=blob,
    )
    if matched and (prestation or "").strip():
        return {
            "ok": True,
            "prestation": matched,
            "description": str(matched["label"]),
            "tjm": float(matched.get("tjm") or _DEFAULT_TJM),
            "chosen": True,
        }

    # 3) Rien dit → demander (pas de défaut silencieux INVOICE_DEFAULT_SERVICE)
    return {
        "ok": False,
        "needs_choice": True,
        "error": "Indique la prestation / désignation dans le chat.",
        "prestations": catalog,
        "hint": (
            "Ex. « facture pour ACME 3j prestation: développement React et API »."
        ),
        "count": len(catalog),
    }
