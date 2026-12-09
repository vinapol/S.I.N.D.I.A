"""Lecture / filtre déterministe de tableurs (xlsx, csv) → export .md.

Le LLM ne fait que proposer un filtre structuré à partir des vrais en-têtes
(``propose_sheet_filter``). L'application du filtre et l'export sont purs Python.
"""

from __future__ import annotations

import csv
import json
import re
from pathlib import Path
from typing import Any

from core.identity import DEFAULT_USER_ID

_SHEET_EXT = {".xlsx", ".xlsm", ".csv", ".tsv"}


def _active_export_dir(user_id: str) -> Path:
    try:
        from session.projects import get_active_project

        proj = get_active_project(user_id)
        if proj and (proj.get("kind") or "code") == "code" and proj.get("root_path"):
            root = Path(str(proj["root_path"]))
            if root.is_dir():
                return root
    except Exception:
        pass
    base = Path.home() / "Documents" / "sindia-files"
    base.mkdir(parents=True, exist_ok=True)
    return base


def _resolve_path(user_id: str, fichier: str) -> Path:
    from tools.file_ops import read_local_file

    # Valide via file_ops (inbox Downloads inclus en lecture)
    probe = read_local_file(user_id, fichier, max_chars=1)
    if probe.get("ok") and probe.get("path"):
        return Path(str(probe["path"]))
    p = Path(fichier).expanduser()
    if p.is_file():
        return p
    # Nom nu → Downloads
    name = Path(fichier).name
    home = Path.home()
    for folder in ("Téléchargements", "Downloads"):
        cand = home / folder / name
        if cand.is_file():
            return cand
    raise FileNotFoundError(fichier)


def _norm_header(h: Any) -> str:
    return re.sub(r"\s+", " ", str(h or "").strip())


def read_sheet_rows(
    path: Path,
    *,
    max_rows: int = 5000,
) -> dict[str, Any]:
    """Retourne {headers, rows:list[dict], format}."""
    suf = path.suffix.casefold()
    if suf not in _SHEET_EXT:
        return {"ok": False, "error": f"extension non supportée : {suf}"}

    if suf in {".csv", ".tsv"}:
        delim = "\t" if suf == ".tsv" else ","
        with path.open("r", encoding="utf-8-sig", newline="") as f:
            reader = csv.reader(f, delimiter=delim)
            matrix = [list(row) for row in reader]
        fmt = suf.lstrip(".")
    else:
        try:
            from openpyxl import load_workbook
        except ImportError as exc:
            return {
                "ok": False,
                "error": "openpyxl manquant — pip install openpyxl",
                "detail": str(exc),
            }
        wb = load_workbook(path, read_only=True, data_only=True)
        ws = wb.active
        matrix = []
        for i, row in enumerate(ws.iter_rows(values_only=True)):
            if i >= max_rows + 1:
                break
            matrix.append([("" if c is None else c) for c in row])
        wb.close()
        fmt = "xlsx"

    if not matrix:
        return {"ok": False, "error": "fichier vide", "headers": [], "rows": []}

    headers = [_norm_header(c) for c in matrix[0]]
    # Dédupliquer en-têtes vides
    fixed: list[str] = []
    for i, h in enumerate(headers):
        fixed.append(h or f"col_{i+1}")
    headers = fixed

    rows: list[dict[str, Any]] = []
    for raw in matrix[1:max_rows + 1]:
        if not any(str(c).strip() for c in raw):
            continue
        item: dict[str, Any] = {}
        for i, h in enumerate(headers):
            val = raw[i] if i < len(raw) else ""
            item[h] = "" if val is None else val
        rows.append(item)

    return {
        "ok": True,
        "headers": headers,
        "rows": rows,
        "format": fmt,
        "path": str(path),
        "n": len(rows),
    }


def _match_filter(row: dict[str, Any], filtre: dict[str, Any]) -> bool:
    """Filtre simple : colonne/valeur, ou liste de clauses AND."""
    if not filtre:
        return True
    clauses = filtre.get("clauses") if isinstance(filtre.get("clauses"), list) else None
    if clauses:
        return all(_match_filter(row, c if isinstance(c, dict) else {}) for c in clauses)

    col = str(filtre.get("colonne") or filtre.get("column") or "").strip()
    if not col:
        return True
    # match header case-insensitive
    key = None
    for h in row:
        if h.casefold() == col.casefold():
            key = h
            break
    if key is None:
        return False
    cell = str(row.get(key) or "").strip()
    cell_cf = cell.casefold()

    if "valeur" in filtre or "value" in filtre:
        want = str(filtre.get("valeur") if "valeur" in filtre else filtre.get("value") or "")
        want = want.strip()
        op = str(filtre.get("op") or "eq").casefold()
        if op in {"eq", "=", "=="}:
            return cell_cf == want.casefold()
        if op in {"contains", "inclut", "in"}:
            return want.casefold() in cell_cf
        if op in {"startswith", "prefix"}:
            return cell_cf.startswith(want.casefold())
        return cell_cf == want.casefold()

    if "valeurs" in filtre or "values" in filtre:
        vals = filtre.get("valeurs") or filtre.get("values") or []
        allowed = {str(v).strip().casefold() for v in vals}
        return cell_cf in allowed

    return True


def apply_filter(
    rows: list[dict[str, Any]],
    filtre: dict[str, Any] | None,
    *,
    colonnes: list[str] | None = None,
) -> list[dict[str, Any]]:
    selected = [r for r in rows if _match_filter(r, filtre or {})]
    if not colonnes:
        return selected
    # Résoudre colonnes demandées (casefold)
    out: list[dict[str, Any]] = []
    for r in selected:
        item: dict[str, Any] = {}
        for c in colonnes:
            key = next((h for h in r if h.casefold() == c.casefold()), None)
            if key is not None:
                item[key] = r[key]
        out.append(item)
    return out


def rows_to_markdown(
    rows: list[dict[str, Any]],
    *,
    title: str = "Extrait tableur",
    headers: list[str] | None = None,
) -> str:
    if not rows:
        return f"# {title}\n\n_Aucune ligne._\n"
    cols = headers or list(rows[0].keys())
    lines = [f"# {title}", "", "| " + " | ".join(cols) + " |", "| " + " | ".join("---" for _ in cols) + " |"]
    for r in rows:
        cells = [str(r.get(c, "")).replace("|", "\\|").replace("\n", " ") for c in cols]
        lines.append("| " + " | ".join(cells) + " |")
    lines.append("")
    return "\n".join(lines)


def sheet_query(
    user_id: str = "",
    fichier: str = "",
    filtre: dict[str, Any] | str | None = None,
    colonnes: list[str] | str | None = None,
    export_name: str = "",
    **_extra,
) -> dict[str, Any]:
    """Outil déterministe : lit, filtre, exporte .md dans le projet actif."""
    del _extra
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    if not (fichier or "").strip():
        return {"ok": False, "error": "fichier requis"}

    if isinstance(filtre, str) and filtre.strip():
        try:
            filtre = json.loads(filtre)
        except json.JSONDecodeError:
            return {"ok": False, "error": "filtre JSON invalide"}
    if not isinstance(filtre, dict):
        filtre = {}

    cols: list[str] | None
    if isinstance(colonnes, str) and colonnes.strip():
        try:
            parsed = json.loads(colonnes)
            cols = list(parsed) if isinstance(parsed, list) else [colonnes]
        except json.JSONDecodeError:
            cols = [c.strip() for c in colonnes.split(",") if c.strip()]
    elif isinstance(colonnes, list):
        cols = [str(c) for c in colonnes]
    else:
        cols = None

    try:
        path = _resolve_path(uid, fichier)
    except FileNotFoundError:
        return {"ok": False, "error": f"fichier introuvable : {fichier}"}

    loaded = read_sheet_rows(path)
    if not loaded.get("ok"):
        return loaded

    headers: list[str] = list(loaded.get("headers") or [])
    # Colonne de filtre absente → demander (ne pas inventer)
    filter_col = str(filtre.get("colonne") or filtre.get("column") or "").strip()
    if filter_col:
        if not any(h.casefold() == filter_col.casefold() for h in headers):
            return {
                "ok": False,
                "ask_user": True,
                "error": f"colonne absente : « {filter_col} »",
                "headers": headers,
                "reply": (
                    f"Je ne trouve pas la colonne « {filter_col} ». "
                    f"Colonnes disponibles : {', '.join(headers)}. "
                    "Laquelle utiliser ?"
                ),
            }

    if cols:
        missing = [
            c
            for c in cols
            if not any(h.casefold() == c.casefold() for h in headers)
        ]
        if missing:
            return {
                "ok": False,
                "ask_user": True,
                "error": f"colonnes absentes : {', '.join(missing)}",
                "headers": headers,
                "reply": (
                    f"Colonnes introuvables : {', '.join(missing)}. "
                    f"Disponibles : {', '.join(headers)}."
                ),
            }

    filtered = apply_filter(list(loaded.get("rows") or []), filtre, colonnes=cols)
    title = export_name or f"Extrait — {path.stem}"
    md = rows_to_markdown(
        filtered,
        title=title,
        headers=cols
        or (
            list(filtered[0].keys())
            if filtered
            else headers
        ),
    )

    out_dir = _active_export_dir(uid)
    safe = re.sub(r"[^\w.\-]+", "_", (export_name or f"{path.stem}_filtre").strip())[
        :80
    ]
    if not safe.endswith(".md"):
        safe = f"{safe}.md"
    out_path = out_dir / safe
    out_path.write_text(md, encoding="utf-8")

    return {
        "ok": True,
        "path": str(out_path),
        "n": len(filtered),
        "headers": headers,
        "filtre": filtre,
        "markdown_preview": md[:2000],
        "reply": (
            f"{len(filtered)} ligne(s) exportée(s) dans `{out_path}`."
        ),
    }


def propose_sheet_filter(
    user_id: str = "",
    fichier: str = "",
    demande: str = "",
    **_extra,
) -> dict[str, Any]:
    """LLM : traduit la demande en filtre JSON à partir des vrais en-têtes uniquement."""
    del _extra
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    try:
        path = _resolve_path(uid, fichier)
    except FileNotFoundError:
        return {"ok": False, "error": f"fichier introuvable : {fichier}"}
    loaded = read_sheet_rows(path)
    if not loaded.get("ok"):
        return loaded
    headers = list(loaded.get("headers") or [])
    if not headers:
        return {"ok": False, "error": "fichier vide", "headers": []}

    # Heuristique déterministe d'abord (Priorité / Top / A)
    dem = (demande or "").casefold()
    for h in headers:
        if "priorit" in h.casefold():
            if re.search(r"\btop\b", dem):
                return {
                    "ok": True,
                    "filtre": {"colonne": h, "valeur": "Top", "op": "eq"},
                    "headers": headers,
                    "source": "heuristic",
                }
            if re.search(r"\b(?:priorit[eé]\s*)?a\b|\bhaut", dem):
                return {
                    "ok": True,
                    "filtre": {"colonne": h, "valeur": "A", "op": "eq"},
                    "headers": headers,
                    "source": "heuristic",
                }

    try:
        from input.ollama_chat import ollama_chat

        raw = ollama_chat(
            [
                {
                    "role": "system",
                    "content": (
                        "Tu traduis une demande FR en filtre JSON pour un tableur.\n"
                        "Réponds UNIQUEMENT avec un JSON : "
                        '{"colonne":"...","valeur":"...","op":"eq|contains"} '
                        "ou {\"colonne\":null} si impossible.\n"
                        "La colonne DOIT être l'un des en-têtes fournis, mot pour mot.\n"
                        "N'invente aucune colonne."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"En-têtes : {json.dumps(headers, ensure_ascii=False)}\n"
                        f"Demande : {demande}"
                    ),
                },
            ],
            role="chitchat",
            temperature=0.0,
            timeout=45.0,
        )
        m = re.search(r"\{.*\}", raw, re.S)
        data = json.loads(m.group(0) if m else raw)
        col = data.get("colonne")
        if not col:
            return {
                "ok": False,
                "ask_user": True,
                "headers": headers,
                "reply": (
                    "Je n'ai pas pu déduire la colonne. "
                    f"Disponibles : {', '.join(headers)}."
                ),
            }
        if not any(h.casefold() == str(col).casefold() for h in headers):
            return {
                "ok": False,
                "ask_user": True,
                "headers": headers,
                "error": f"colonne inventée refusée : {col}",
                "reply": (
                    f"La colonne « {col} » n'existe pas. "
                    f"Disponibles : {', '.join(headers)}."
                ),
            }
        # Normaliser au header exact
        real = next(h for h in headers if h.casefold() == str(col).casefold())
        data["colonne"] = real
        return {"ok": True, "filtre": data, "headers": headers, "source": "llm"}
    except Exception as exc:
        return {
            "ok": False,
            "ask_user": True,
            "headers": headers,
            "error": str(exc),
            "reply": (
                "Filtre non déduit. "
                f"Colonnes : {', '.join(headers)}. Laquelle filtrer ?"
            ),
        }
