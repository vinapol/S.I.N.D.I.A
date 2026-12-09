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

# HITL court : session_id → {fichier, document_id, headers, demande, user_id}
_PENDING: dict[str, dict[str, Any]] = {}


def set_pending_sheet(session_id: str, data: dict[str, Any]) -> None:
    sid = (session_id or "").strip()
    if not sid:
        return
    _PENDING[sid] = dict(data)


def pop_pending_sheet(session_id: str) -> dict[str, Any] | None:
    sid = (session_id or "").strip()
    if not sid:
        return None
    return _PENDING.pop(sid, None)


def peek_pending_sheet(session_id: str) -> dict[str, Any] | None:
    sid = (session_id or "").strip()
    if not sid:
        return None
    return _PENDING.get(sid)


def _workspace_home() -> Path:
    import os

    raw = (os.getenv("SINDIA_WORKSPACES") or "").strip()
    if raw:
        return Path(raw).expanduser()
    data = (os.getenv("SINDIA_DATA_DIR") or "").strip()
    if data:
        return Path(data).expanduser() / "workspaces"
    return Path(__file__).resolve().parent.parent / "data" / "workspaces"


def _safe_user_segment(user_id: str) -> str:
    """Segment de chemin : identifiant, jamais ``..`` ni séparateur."""
    from core.identity import is_valid_user_id

    uid = (user_id or "").strip()
    if not is_valid_user_id(uid) or any(c in uid for c in "/\\"):
        raise ValueError("user_id invalide")
    return uid


def _contained(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except ValueError:
        return False


def _active_export_dir(user_id: str) -> Path:
    """Dossier visible dans le workspace projet (pas ~/Documents/sindia-files)."""
    uid = _safe_user_segment(user_id)
    proj = None
    try:
        from session.llm_scope import peek_conversation_project_id
        from session.projects import get_active_project, get_project, list_projects

        pid = peek_conversation_project_id()
        if pid:
            proj = get_project(user_id, pid)
        if not proj:
            proj = get_active_project(user_id)
        if not proj:
            # fallback : premier projet listé
            rows = (list_projects(user_id).get("projects") or [])
            proj = rows[0] if rows else None
    except Exception:
        proj = None

    if proj:
        kind = (proj.get("kind") or "code").casefold()
        root_raw = (proj.get("root_path") or "").strip()
        if kind == "code" and root_raw:
            root = Path(root_raw).expanduser()
            if root.is_dir():
                return root
        # Projet pro (ou code sans root) → dossier workspace dédié
        slug = re.sub(r"[^\w.\-]+", "_", str(proj.get("name") or proj.get("id") or "projet"))[
            :48
        ]
        base = (_workspace_home() / uid / slug).resolve()
        home = _workspace_home().resolve()
        if not _contained(base, home):
            raise ValueError("export hors workspace")
        base.mkdir(parents=True, exist_ok=True)
        return base

    base = (_workspace_home() / uid / "exports").resolve()
    home = _workspace_home().resolve()
    if not _contained(base, home):
        raise ValueError("export hors workspace")
    base.mkdir(parents=True, exist_ok=True)
    return base


def _resolve_path(
    user_id: str,
    fichier: str,
    *,
    document_id: str | None = None,
) -> Path:
    """Document de l'utilisateur, ou un nom de fichier dans son workspace.

    Pas de chemin absolu, pas de ``..``, pas de lecture arbitraire du disque.
    """
    uid = _safe_user_segment(user_id)
    doc_id = (document_id or "").strip()
    if not doc_id:
        m = re.search(r"(?i)\bid\s*=\s*([0-9a-f-]{8,})", fichier or "")
        if m:
            doc_id = m.group(1)
    if doc_id:
        from memory.documents import resolve_document_path

        resolved = resolve_document_path(uid, doc_id)
        if resolved.get("ok") and resolved.get("path"):
            return Path(str(resolved["path"]))
        raise FileNotFoundError(doc_id)

    raw = (fichier or "").strip()
    raw = re.sub(r"^\[joint:\s*", "", raw, flags=re.I).strip(" ]")
    if "|" in raw:
        raw = raw.split("|", 1)[0].strip()
    name = Path(raw).name
    if (
        not name
        or name in {".", ".."}
        or name != raw.replace("\\", "/").split("/")[-1]
        or ".." in Path(raw).parts
        or raw.startswith(("/", "\\"))
        or Path(raw).is_absolute()
    ):
        raise FileNotFoundError("chemin refusé")

    roots: list[Path] = []
    try:
        roots.append(_active_export_dir(uid))
    except Exception:
        pass
    try:
        from session.projects import get_active_project

        proj = get_active_project(uid) or {}
        root_raw = (proj.get("root_path") or "").strip()
        if root_raw:
            root = Path(root_raw).expanduser().resolve()
            if root.is_dir():
                roots.append(root)
    except Exception:
        pass

    for root in roots:
        cand = (root / name).resolve()
        if cand.is_file() and _contained(cand, root):
            return cand
    raise FileNotFoundError(fichier or "?")


def _priority_filter_from_rows(
    headers: list[str],
    rows: list[dict[str, Any]],
    demande: str,
) -> dict[str, Any] | None:
    """Si la demande parle de priorité → filtre sur la vraie colonne + valeur haute."""
    dem = (demande or "").casefold()
    if not re.search(r"priorit", dem):
        return None
    pri = next((h for h in headers if "priorit" in h.casefold()), None)
    if not pri:
        return None
    vals = sorted(
        {
            str(r.get(pri) or "").strip()
            for r in rows
            if str(r.get(pri) or "").strip()
        },
        key=lambda v: v.casefold(),
    )
    if not vals:
        return {"colonne": pri, "valeur": "", "op": "eq"}  # → 0 lignes ok
    preferred = (
        "top",
        "a",
        "1",
        "haute",
        "haut",
        "high",
        "p1",
        "prio 1",
        "priorité 1",
        "priorite 1",
        "★★★",
        "***",
    )
    for cand in preferred:
        for v in vals:
            if v.casefold() == cand or v.casefold().startswith(cand + " "):
                return {"colonne": pri, "valeur": v, "op": "eq"}
    # Sinon première valeur « courte » type note (A/B/1/2) plutôt que texte long
    short = [v for v in vals if len(v) <= 8]
    pick = short[0] if short else vals[0]
    return {"colonne": pri, "valeur": pick, "op": "eq"}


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
    document_id: str | None = None,
    **_extra,
) -> dict[str, Any]:
    """Outil déterministe : lit, filtre, exporte .md dans le projet actif."""
    del _extra
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    if not (fichier or "").strip() and not (document_id or "").strip():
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
        path = _resolve_path(uid, fichier, document_id=document_id)
    except (FileNotFoundError, ValueError):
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

    # Index Documents (onglet Docs du workspace) + id pour le front
    doc_id = None
    doc_title = Path(safe).stem.replace("_", " ")
    try:
        from memory.documents import save_document

        saved = save_document(
            user_id=uid,
            filename=safe,
            data=md.encode("utf-8"),
            mime_type="text/markdown",
            title=doc_title,
        )
        if saved.get("ok"):
            doc_id = str((saved.get("data") or {}).get("id") or "") or None
    except Exception:
        doc_id = None

    preview = md if len(md) <= 12000 else md[:12000] + "\n\n…"
    # Fence ```md → artefact Workspace (onglet Artefacts / Docs)
    reply_bits = [
        f"{len(filtered)} ligne(s) exportée(s) — `{safe}`.",
        "Ouvert dans Artefacts (workspace).",
    ]
    if doc_id:
        reply_bits.append("Aussi indexé dans Documents.")
    reply_bits.append(f"\n```md\n{preview}\n```")

    return {
        "ok": True,
        "path": str(out_path),
        "n": len(filtered),
        "headers": headers,
        "filtre": filtre,
        "markdown_preview": md[:2000],
        "document_id": doc_id,
        "artifact_title": doc_title or safe,
        "reply": "\n".join(reply_bits),
    }


def propose_sheet_filter(
    user_id: str = "",
    fichier: str = "",
    demande: str = "",
    document_id: str | None = None,
    **_extra,
) -> dict[str, Any]:
    """LLM : traduit la demande en filtre JSON à partir des vrais en-têtes uniquement."""
    del _extra
    uid = (user_id or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID
    try:
        path = _resolve_path(uid, fichier, document_id=document_id)
    except (FileNotFoundError, ValueError):
        return {"ok": False, "error": f"fichier introuvable : {fichier}"}
    loaded = read_sheet_rows(path)
    if not loaded.get("ok"):
        return loaded
    headers = list(loaded.get("headers") or [])
    rows = list(loaded.get("rows") or [])
    if not headers:
        return {"ok": False, "error": "fichier vide", "headers": []}

    # Heuristique déterministe (Priorité / Top / A / prioritaire)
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
    guessed = _priority_filter_from_rows(headers, rows, demande)
    if guessed and guessed.get("valeur"):
        return {
            "ok": True,
            "filtre": guessed,
            "headers": headers,
            "source": "heuristic_values",
        }

    try:
        from input.ollama_chat import ollama_chat

        sample_vals: dict[str, list[str]] = {}
        for h in headers[:8]:
            uniq: list[str] = []
            for r in rows:
                v = str(r.get(h) or "").strip()
                if v and v not in uniq:
                    uniq.append(v)
                if len(uniq) >= 6:
                    break
            if uniq:
                sample_vals[h] = uniq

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
                        "La valeur DOIT être une des valeurs d'exemple si fournies.\n"
                        "N'invente aucune colonne ni valeur."
                    ),
                },
                {
                    "role": "user",
                    "content": (
                        f"En-têtes : {json.dumps(headers, ensure_ascii=False)}\n"
                        f"Exemples de valeurs : {json.dumps(sample_vals, ensure_ascii=False)}\n"
                        f"Demande : {demande}"
                    ),
                },
            ],
            role="chitchat",
            user_id=uid,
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
        real = next(h for h in headers if h.casefold() == str(col).casefold())
        data["colonne"] = real
        if not str(data.get("valeur") or data.get("value") or "").strip():
            # Colonne seule → tenter une valeur haute si Priorité
            again = _priority_filter_from_rows(headers, rows, f"priorité {real}")
            if again and again.get("valeur"):
                return {
                    "ok": True,
                    "filtre": again,
                    "headers": headers,
                    "source": "llm+values",
                }
        return {"ok": True, "filtre": data, "headers": headers, "source": "llm"}
    except Exception as exc:
        # Dernier filet : priorité sur valeurs réelles
        if guessed and guessed.get("valeur"):
            return {
                "ok": True,
                "filtre": guessed,
                "headers": headers,
                "source": "heuristic_fallback",
            }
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


def resume_sheet_filter_answer(
    user_id: str,
    session_id: str,
    answer: str,
) -> dict[str, Any] | None:
    """Si un ask_user tableur est en attente, interprète la réponse courte."""
    pending = peek_pending_sheet(session_id)
    if not pending:
        return None
    if str(pending.get("user_id") or "") not in {"", str(user_id)}:
        return None
    ans = (answer or "").strip()
    if not ans or len(ans) > 120:
        return None
    # Ignorer une nouvelle demande tableur complète (sera reparsée)
    if re.search(r"(?i)\.xlsx|\.xlsm|\.csv|\[joint:", ans) and len(ans) > 40:
        return None

    headers = list(pending.get("headers") or [])
    fichier = str(pending.get("fichier") or "")
    document_id = pending.get("document_id")
    demande0 = str(pending.get("demande") or "")

    try:
        path = _resolve_path(user_id, fichier, document_id=document_id)
    except (FileNotFoundError, ValueError):
        pop_pending_sheet(session_id)
        return {
            "ok": False,
            "reply": f"Fichier tableur introuvable ({fichier}).",
            "deterministic": True,
        }
    loaded = read_sheet_rows(path)
    if not loaded.get("ok"):
        pop_pending_sheet(session_id)
        return loaded
    rows = list(loaded.get("rows") or [])
    headers = list(loaded.get("headers") or headers)

    # Réponse = nom de colonne
    col_match = next(
        (h for h in headers if h.casefold() == ans.casefold()),
        None,
    )
    if col_match is None:
        col_match = next(
            (h for h in headers if ans.casefold() in h.casefold() or h.casefold() in ans.casefold()),
            None,
        )

    filtre: dict[str, Any] | None = None
    if col_match:
        # Valeur haute si colonne priorité, sinon demander la valeur
        if "priorit" in col_match.casefold():
            filtre = _priority_filter_from_rows(
                headers, rows, demande0 or f"prioritaire {col_match}"
            )
        if not filtre or not filtre.get("valeur"):
            # Réponse pure colonne non-prio → lister valeurs
            uniq = []
            for r in rows:
                v = str(r.get(col_match) or "").strip()
                if v and v not in uniq:
                    uniq.append(v)
                if len(uniq) >= 12:
                    break
            if uniq:
                set_pending_sheet(
                    session_id,
                    {
                        **pending,
                        "headers": headers,
                        "await_value_for": col_match,
                    },
                )
                return {
                    "ok": False,
                    "ask_user": True,
                    "headers": headers,
                    "deterministic": True,
                    "reply": (
                        f"Colonne « {col_match} ». Quelle valeur ? "
                        f"Ex. : {', '.join(uniq[:8])}."
                    ),
                }
            filtre = {"colonne": col_match, "op": "eq", "valeur": ""}
    else:
        # Réponse = valeur pour colonne en attente, ou valeur prioritaire
        await_col = pending.get("await_value_for")
        if await_col:
            filtre = {"colonne": await_col, "valeur": ans, "op": "eq"}
        else:
            # Match valeur dans une colonne Priorité
            for h in headers:
                if "priorit" not in h.casefold():
                    continue
                for r in rows:
                    v = str(r.get(h) or "").strip()
                    if v.casefold() == ans.casefold():
                        filtre = {"colonne": h, "valeur": v, "op": "eq"}
                        break
                if filtre:
                    break

    if not filtre:
        return None  # laisser le chat normal

    pop_pending_sheet(session_id)
    res = sheet_query(
        user_id,
        fichier=str(path),
        filtre=filtre,
        export_name="extrait_tableur.md",
        document_id=document_id,
    )
    return {
        "ok": bool(res.get("ok")),
        "reply": res.get("reply") or res.get("error") or "export tableur",
        "path": res.get("path"),
        "n": res.get("n"),
        "filtre": filtre,
        "deterministic": True,
        **({} if res.get("ok") else {"error": res.get("error")}),
    }
