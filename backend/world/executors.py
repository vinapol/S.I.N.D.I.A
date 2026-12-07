"""Registre d'exécuteurs pour les actions dont SINDIA est la cause.

Chaque exécuteur a ``preview`` / ``run`` / ``observe``. ``run`` n'est appelé
qu'après Approuver. Le popup liste le geste exact (fait, mail, chemin,
commande). Ensuite on relit l'état réel et on le compare aux atomes ``add``.
En cas d'écart, le monde retient l'observation.

CPU, RAM et batterie sont des observations. Elles ne sont pas des cibles
d'action : pas de ``renice``, pas de ``gc`` présenté comme un effet.

Sans geste sûr, ou sans l'intégration déjà présente, l'action reste
``model_only``.
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

_MACHINE_ACTIONS = frozenset(
    {"reduire_cpu", "reduire_ram", "verifier_batterie", "traiter_mails"}
)
_COUNTS = re.compile(r"^passed=\d+ failed=\d+$")


def _model_only(name: str, steps: list[str], *, why: str) -> dict[str, Any]:
    return {
        "executor": name,
        "real": False,
        "model_only": True,
        "reversible": False,
        "delegate_graph": False,
        "why": why,
        "steps": steps,
        "targets": [],
        "before": {},
        "payload": {},
    }


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[2]


def _notes_root() -> Path:
    return (_repo_root() / "data" / "notes").resolve()


def _reports_root() -> Path:
    return (_repo_root() / "data" / "reports").resolve()


def _under(path: Path, root: Path) -> bool:
    try:
        resolved = path.resolve()
        root = root.resolve()
    except OSError:
        return False
    return resolved == root or root in resolved.parents


def _env_roots() -> list[Path]:
    """Dossiers supplémentaires, ``SINDIA_FILE_ROOTS`` séparé par ``os.pathsep``."""
    raw = os.environ.get("SINDIA_FILE_ROOTS", "")
    found: list[Path] = []
    for piece in raw.split(os.pathsep):
        piece = piece.strip()
        if not piece:
            continue
        path = Path(piece).expanduser()
        if not path.is_absolute():
            continue
        try:
            resolved = path.resolve()
        except OSError:
            continue
        if not resolved.is_dir() or len(resolved.parts) < 3:
            continue
        found.append(resolved)
    return found


def _active_project_root(user_id: str | None) -> Path | None:
    """Racine du projet de code actif, déjà résolue. None si elle manque."""
    if os.environ.get("SINDIA_FILE_PROJECT", "1") == "0":
        return None
    try:
        from session.projects import get_active_project

        proj = get_active_project(user_id or "")
    except Exception:
        return None
    if not isinstance(proj, dict) or (proj.get("kind") or "code") != "code":
        return None
    root = str(proj.get("root_path") or "").strip()
    if not root:
        return None
    path = Path(root).expanduser()
    try:
        resolved = path.resolve()
    except OSError:
        return None
    if not resolved.is_dir() or len(resolved.parts) < 3:
        return None
    return resolved


def _confined(path: Path) -> bool:
    """Le chemin résolu reste dans un dossier autorisé. Un lien qui sort est refusé."""
    try:
        resolved = path.resolve()
    except OSError:
        return False
    roots = [_notes_root(), _reports_root(), *_env_roots()]
    proj = _active_project_root(None)
    if proj is not None:
        roots.append(proj)
    for root in roots:
        try:
            base = root.resolve()
        except OSError:
            continue
        if resolved != base and _under(resolved, base):
            return True
    return False


def resolve_allowed(rel: str, *, kind: str, user_id: str | None = None) -> Path | None:
    """Chemin sous un dossier autorisé.

    ``data/notes`` et ``data/reports`` restent les racines par défaut.
    ``projet/…`` vise le projet de code actif. Un préfixe du nom d'un dossier
    de ``SINDIA_FILE_ROOTS`` vise ce dossier. ``..``, un absolu, ou un lien
    qui sort du dossier sont refusés.
    """
    text = (rel or "").strip().replace("\\", "/")
    if not text or text.startswith("/") or text.startswith("~"):
        return None
    parts = Path(text).parts
    if not parts or any(part in {"..", ".", ""} for part in parts):
        return None
    if kind == "reports":
        root = _reports_root()
        path = (root / text).resolve()
        if path == root.resolve() or not _under(path, root):
            return None
        return path
    root: Path | None = None
    rest = text
    if text.startswith("projet/"):
        root = _active_project_root(user_id)
        rest = text[len("projet/") :]
    else:
        for extra in _env_roots():
            prefix = extra.name + "/"
            if text.startswith(prefix):
                root = extra
                rest = text[len(prefix) :]
                break
    if root is None:
        root = _notes_root()
    rest_parts = Path(rest).parts
    if not rest or not rest_parts or any(part in {"..", ".", ""} for part in rest_parts):
        return None
    path = (root / rest).resolve()
    if path == root.resolve() or not _under(path, root):
        return None
    return path


def fingerprint(content: str) -> str:
    data = content.encode("utf-8")
    return f"sha256:{hashlib.sha256(data).hexdigest()} size:{len(data)}"


def _fact_key(pred: str, left: str, right: str) -> str:
    return f"{pred}:{left}:{right}"


def _symbolic_facts(atoms: list[dict] | None) -> list[tuple[str, str, str]]:
    out = []
    for atom in atoms or []:
        if str(atom.get("domain") or "") != "symbolic":
            continue
        pred = str(atom.get("pred") or "")
        args = [str(a) for a in (atom.get("args") or [])]
        if pred in {"in", "subset", "not_in", "not_subset"} and len(args) == 2:
            out.append((pred, args[0], args[1]))
    return out


def _assert_fact(user_id: str, kind: str, left: str, right: str, source: str | None) -> dict:
    from tools.inference_tools import assert_instance, assert_negative, assert_subset

    if kind == "in":
        return assert_instance(user_id, left, right, media_uri=source or None)
    if kind == "subset":
        return assert_subset(user_id, left, right)
    if kind == "not_in":
        return assert_negative(user_id, "not_instance", left, right)
    if kind == "not_subset":
        return assert_negative(user_id, "not_subset", left, right)
    return {"ok": False, "error": f"fait non écrit : {kind}"}


def _read_fact(user_id: str, kind: str, left: str, right: str) -> str | None:
    """Source observée, ``1`` si le fait est là sans source, ``None`` s'il est absent."""
    if kind == "in":
        from core.relations_store import read_instance_source

        return read_instance_source(user_id, left, right)
    from core.relations_store import get_graph

    try:
        graph = get_graph(user_id)
    except Exception:
        return None
    if kind == "subset":
        return "1" if (left, right) in set(graph.get("subsets") or ()) else None
    if kind == "not_in":
        hit = ("not_instance", left, right) in set(graph.get("negatives") or ())
        return "1" if hit else None
    if kind == "not_subset":
        hit = ("not_subset", left, right) in set(graph.get("negatives") or ())
        return "1" if hit else None
    return None


def _search(user_id: str, query: str) -> dict:
    from tools.web_search import web_search

    return web_search(user_id, query, max_results=8, skip_rewrite=True)


def _domain_of(url: str) -> str:
    host = (urlparse(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    return host


def _distinct_sources(rows: list[dict], limit: int = 3) -> list[dict[str, str]]:
    """Jusqu'à ``limit`` URL de domaines distincts."""
    seen: set[str] = set()
    picked: list[dict[str, str]] = []
    for row in rows:
        url = str(row.get("url") or "").strip()
        domain = _domain_of(url)
        if not url or not domain or domain in seen:
            continue
        seen.add(domain)
        picked.append(
            {
                "url": url,
                "domain": domain,
                "title": str(row.get("title") or "").strip(),
            }
        )
        if len(picked) >= limit:
            break
    return picked


def _provenance(sources: list[dict[str, str]]) -> str:
    return " | ".join(f"web:{item['url']}" for item in sources)


def _preview_fact(name: str, user_id: str, ctx: dict) -> dict[str, Any]:
    facts = _symbolic_facts(ctx.get("add"))
    if not facts:
        return _model_only(
            name,
            ["Fait illisible. Aucun assert n'est appelé."],
            why="fait absent",
        )
    kind, left, right = facts[0]
    source = "hitl:owner"
    sources: list[dict[str, str]] = []
    steps = [
        f"assert_{'instance' if kind == 'in' else 'subset' if kind == 'subset' else 'negative'}"
        f"({left}, {right}) pour {user_id}. "
        "Le garde-fou refuse une contradiction ∈/∉ ou ⊆/⊄. "
        "Réversible : retrait du même fait."
    ]
    if name == "verifier_fait":
        if kind != "in":
            return _model_only(
                name,
                ["La vérification web attache une source sur une appartenance « est un ». Aucune recherche."],
                why="pas une appartenance",
            )
        hit = _search(user_id, f"{left} {right}")
        rows = list(hit.get("data") or []) if hit.get("ok") else []
        sources = _distinct_sources(rows, 3)
        if not sources:
            return _model_only(
                name,
                [f"Recherche « {left} {right} » sans URL. Le fait n'est pas écrit."],
                why="pas de source",
            )
        source = _provenance(sources)
        steps = [
            f"web_search « {left} {right} » : {len(sources)} domaine(s).",
            *[
                f"{item['domain']} — {item['title'] or item['url']} — {item['url']}"
                for item in sources
            ],
            (
                f"assert_instance({left}, {right}, media_uri={source}). "
                "Rien n'est écrit si le garde-fou refuse."
            ),
        ]
    bound = {
        "domain": "symbolic",
        "pred": kind,
        "args": [left, right],
        "value": source if kind == "in" else "1",
        "cmp": None,
        "high": None,
    }
    return {
        "executor": name,
        "real": True,
        "model_only": False,
        "reversible": True,
        "delegate_graph": True,
        "steps": steps,
        "targets": [{"kind": kind, "left": left, "right": right, "source": source, "sources": sources}],
        "before": {},
        "payload": {
            "kind": kind,
            "left": left,
            "right": right,
            "source": source,
            "sources": sources if name == "verifier_fait" else [],
        },
        "bound_add": [bound],
    }


def _run_fact(plan: dict[str, Any]) -> dict[str, Any]:
    payload = plan.get("payload") or {}
    res = _assert_fact(
        str(plan.get("user_id") or ""),
        str(payload.get("kind") or ""),
        str(payload.get("left") or ""),
        str(payload.get("right") or ""),
        payload.get("source"),
    )
    return {
        "ok": bool(res.get("ok")) if isinstance(res, dict) else False,
        "result": res if isinstance(res, dict) else {},
        "error": None if not isinstance(res, dict) else res.get("error"),
        "sources": list(payload.get("sources") or []),
    }


def _observe_fact(plan: dict[str, Any]) -> dict[str, Any]:
    payload = plan.get("payload") or {}
    kind = str(payload.get("kind") or "")
    left = str(payload.get("left") or "")
    right = str(payload.get("right") or "")
    seen = _read_fact(str(plan.get("user_id") or ""), kind, left, right)
    if seen is None:
        return {}
    if kind == "in":
        return {_fact_key(kind, left, right): seen or ""}
    return {_fact_key(kind, left, right): seen}


def _list_mail(user_id: str, kind: str) -> dict[str, Any]:
    if kind == "classer":
        from session.mail_triage import list_pending

        res = list_pending(user_id, limit=5)
        rows = []
        for row in res.get("data") or []:
            rows.append(
                {
                    "id": str(row.get("gmail_id") or row.get("id") or ""),
                    "item_id": str(row.get("id") or ""),
                    "from": str(row.get("from_addr") or ""),
                    "subject": str(row.get("subject") or ""),
                    "guess": str(row.get("guess") or ""),
                }
            )
        return {"ok": bool(res.get("ok", True)), "data": [r for r in rows if r["item_id"]], "error": res.get("error")}
    from tools.google_api import mail_list

    res = mail_list(user_id, query="in:inbox", max_results=5)
    rows = []
    for row in res.get("data") or []:
        rows.append(
            {
                "id": str(row.get("id") or ""),
                "from": str(row.get("from") or row.get("sender") or ""),
                "subject": str(row.get("subject") or ""),
                "labels": list(row.get("label_ids") or row.get("labels") or []),
            }
        )
    return {"ok": bool(res.get("ok")), "data": [r for r in rows if r["id"]], "error": res.get("error")}


def _apply_mail(kind: str, row: dict, extra: str) -> dict[str, Any]:
    if kind == "classer":
        from session.mail_triage import set_guess

        return set_guess(str(row.get("user_id") or ""), str(row.get("item_id") or ""), extra)
    if kind == "archiver":
        from tools.google_api import mail_archive

        return mail_archive(str(row.get("id") or ""))
    from tools.google_api import mail_ensure_label, mail_mark_utile, mail_modify

    label = extra or "SINDIA/Utile"
    if label == "SINDIA/Utile":
        return mail_mark_utile(str(row.get("id") or ""), label_name=label)
    ensured = mail_ensure_label(label)
    if not ensured.get("ok"):
        return ensured
    return mail_modify(str(row.get("id") or ""), add_labels=[str(ensured.get("id") or "")])


def _read_mail(kind: str, row: dict) -> str | None:
    if kind == "classer":
        from session.mail_triage import list_pending

        res = list_pending(str(row.get("user_id") or ""), limit=30)
        want = str(row.get("item_id") or "")
        for item in res.get("data") or []:
            if str(item.get("id") or "") == want:
                return f"guess:{item.get('guess') or ''}"
        return None
    from tools.google_api import mail_state

    state = mail_state(str(row.get("id") or ""))
    if not state.get("ok"):
        return None
    names = [str(n) for n in (state.get("label_names") or [])]
    if kind == "archiver":
        return "archived" if "INBOX" not in names else "inbox"
    label = str(row.get("label") or "SINDIA/Utile")
    return f"label:{label}" if label in names else "absent"


def _preview_mail(name: str, user_id: str, ctx: dict) -> dict[str, Any]:
    kind = {"classer_mails": "classer", "archiver_mails": "archiver", "etiqueter_mails": "etiqueter"}[name]
    guess = "utile"
    label = "SINDIA/Utile"
    for atom in ctx.get("add") or []:
        if str(atom.get("pred") or "") == "mail" and atom.get("value"):
            raw = str(atom.get("value"))
            if raw.startswith("guess:"):
                guess = raw.split(":", 1)[1] or guess
            if raw.startswith("label:"):
                label = raw.split(":", 1)[1] or label
    listed = _list_mail(user_id, kind)
    rows = list(listed.get("data") or [])
    if not listed.get("ok") or not rows:
        return _model_only(
            name,
            ["Aucun message listé. Aucun label, aucune archive, aucun classement."],
            why=str(listed.get("error") or "liste vide"),
        )
    steps = []
    targets = []
    bound = []
    for row in rows[:5]:
        who = row.get("from") or "?"
        subject = row.get("subject") or "(sans objet)"
        mid = row.get("id") or row.get("item_id")
        if kind == "classer":
            step = (
                f"set_guess({row.get('item_id')}) de « {guess} » sur « {subject} » "
                f"de {who} (id {mid}). Ancien guess : {row.get('guess') or '—'}. "
                "Réversible : set_guess remet l'ancien. Pas d'envoi, pas d'archive."
            )
            expected = f"guess:{guess}"
        elif kind == "archiver":
            step = (
                f"mail_archive({mid}) « {subject} » de {who}. "
                "Retire INBOX et pose SINDIA/Pub. "
                "Réversible : mail_modify remet INBOX. Pas d'envoi, pas de suppression."
            )
            expected = "archived"
        else:
            step = (
                f"label {label} sur « {subject} » de {who} (id {mid}) via mail_mark_utile "
                "ou mail_modify. Le message reste en boîte. "
                "Réversible : mail_modify retire ce label. Pas d'envoi."
            )
            expected = f"label:{label}"
        steps.append(step)
        targets.append({**row, "user_id": user_id, "guess": guess, "label": label})
        bound.append(
            {
                "domain": "digital",
                "pred": "mail",
                "args": [str(mid)],
                "value": expected,
                "cmp": None,
                "high": None,
            }
        )
    return {
        "executor": name,
        "real": True,
        "model_only": False,
        "reversible": True,
        "delegate_graph": False,
        "steps": steps,
        "targets": targets,
        "before": {},
        "payload": {"kind": kind, "guess": guess, "label": label},
        "bound_add": bound,
    }


def _run_mail(plan: dict[str, Any]) -> dict[str, Any]:
    payload = plan.get("payload") or {}
    kind = str(payload.get("kind") or "")
    extra = str(payload.get("guess") if kind == "classer" else payload.get("label") or "")
    done = []
    errors = []
    for row in plan.get("targets") or []:
        res = _apply_mail(kind, row, extra)
        done.append({"id": row.get("id") or row.get("item_id"), "ok": bool(res.get("ok"))})
        if not res.get("ok"):
            errors.append(str(res.get("error") or "mail refusé"))
    return {"ok": not errors and bool(done), "done": done, "error": "; ".join(errors)}


def _observe_mail(plan: dict[str, Any]) -> dict[str, Any]:
    kind = str((plan.get("payload") or {}).get("kind") or "")
    out: dict[str, Any] = {}
    for row in plan.get("targets") or []:
        seen = _read_mail(kind, row)
        mid = str(row.get("id") or row.get("item_id") or "")
        if mid and seen is not None:
            out[f"mail:{mid}"] = seen
    return out


def _write_text(path: Path, content: str) -> dict[str, Any]:
    if not _confined(path):
        return {"ok": False, "error": "hors dossiers autorisés"}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return {"ok": True, "path": str(path), "bytes": path.stat().st_size}


def _read_text(path: Path) -> str | None:
    if not _confined(path):
        return None
    resolved = path.resolve()
    if not resolved.is_file():
        return None
    return resolved.read_text(encoding="utf-8")


def _move_path(src: Path, dest: Path) -> dict[str, Any]:
    if not _confined(src) or not _confined(dest):
        return {"ok": False, "error": "déplacement hors dossiers autorisés"}
    if not src.is_file():
        return {"ok": False, "error": "source absente"}
    if dest.exists():
        return {"ok": False, "error": "destination déjà là"}
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.move(str(src), str(dest))
    return {"ok": True, "path": str(dest)}


def _digest(source_name: str, text: str) -> str:
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]
    head = " ".join(lines[:5])[:400]
    return f"Résumé de {source_name}\nCaractères : {len(text)}\n{head}\n"


def _preview_note(user_id: str, ctx: dict) -> dict[str, Any]:
    atom = next((a for a in (ctx.get("add") or []) if a.get("pred") == "file"), None)
    if not atom:
        return _model_only("creer_note", ["Note sans chemin. Aucun fichier."], why="chemin absent")
    rel = str((atom.get("args") or [""])[0])
    content = str(atom.get("value") or "")
    path = resolve_allowed(rel, kind="notes", user_id=user_id)
    if path is None or not content.strip():
        return _model_only(
            "creer_note",
            [
                f"Chemin refusé ou contenu vide ({rel}). "
                "Dossiers : data/notes, projet/… (projet de code actif), "
                "ou un préfixe de SINDIA_FILE_ROOTS. Aucun fichier."
            ],
            why="chemin refusé",
        )
    mark = fingerprint(content if content.endswith("\n") else content + "\n")
    body = content if content.endswith("\n") else content + "\n"
    return {
        "executor": "creer_note",
        "real": True,
        "model_only": False,
        "reversible": True,
        "delegate_graph": False,
        "steps": [
            f"Créer {path} ({mark}). "
            "Réversible : le fichier peut être renommé ensuite dans data/notes. "
            "Aucune suppression."
        ],
        "targets": [{"path": str(path)}],
        "before": {},
        "payload": {"path": str(path), "content": body, "mark": mark},
        "bound_add": [
            {
                "domain": "digital",
                "pred": "file",
                "args": [str(path)],
                "value": mark,
                "cmp": None,
                "high": None,
            }
        ],
    }


def _run_note(plan: dict[str, Any]) -> dict[str, Any]:
    payload = plan.get("payload") or {}
    return _write_text(Path(str(payload.get("path") or "")), str(payload.get("content") or ""))


def _preview_move(user_id: str, ctx: dict) -> dict[str, Any]:
    atom = next((a for a in (ctx.get("add") or []) if a.get("pred") == "file"), None)
    if not atom:
        return _model_only("deplacer_fichier", ["Déplacement sans chemins."], why="chemins absents")
    dest_rel = str((atom.get("args") or [""])[0])
    raw = str(atom.get("value") or "")
    src_rel = raw.split(":", 1)[1] if raw.startswith("from:") else ""
    undo = str(atom.get("high") or "") == "undo"
    src = resolve_allowed(src_rel, kind="notes", user_id=user_id)
    dest = resolve_allowed(dest_rel, kind="notes", user_id=user_id)
    if src is None or dest is None:
        return _model_only(
            "deplacer_fichier",
            [
                f"Refusé : {src_rel or '?'} → {dest_rel or '?'}. "
                "Les deux chemins restent dans data/notes, le projet actif (projet/…) "
                "ou SINDIA_FILE_ROOTS."
            ],
            why="hors dossier autorisé",
        )
    text = _read_text(src)
    if text is None:
        return _model_only(
            "deplacer_fichier",
            [f"{src} introuvable. Aucun déplacement."],
            why="source absente",
        )
    mark = fingerprint(text)
    if undo:
        step = (
            f"Annuler le déplacement : remettre {src} → {dest} ({mark}). "
            "Aucune autre suppression."
        )
    else:
        step = (
            f"Déplacer {src} → {dest} ({mark}). "
            "Après succès, le chemin inverse est mis en attente d'un clic. "
            "Aucune suppression hors de ce déplacement."
        )
    return {
        "executor": "deplacer_fichier",
        "real": True,
        "model_only": False,
        "reversible": True,
        "delegate_graph": False,
        "steps": [step],
        "targets": [{"src": str(src), "dest": str(dest)}],
        "before": {},
        "payload": {
            "src": str(src),
            "dest": str(dest),
            "src_rel": src_rel,
            "dest_rel": dest_rel,
            "mark": mark,
            "enqueue_inverse": not undo,
        },
        "bound_add": [
            {
                "domain": "digital",
                "pred": "file",
                "args": [str(dest)],
                "value": mark,
                "cmp": None,
                "high": "undo" if undo else None,
            }
        ],
    }


def _run_move(plan: dict[str, Any]) -> dict[str, Any]:
    payload = plan.get("payload") or {}
    moved = _move_path(Path(str(payload.get("src") or "")), Path(str(payload.get("dest") or "")))
    if not moved.get("ok") or not payload.get("enqueue_inverse"):
        return moved
    out = dict(moved)
    out["undo"] = {
        "src_rel": payload.get("dest_rel"),
        "dest_rel": payload.get("src_rel"),
    }
    return out


def _preview_summary(user_id: str, ctx: dict) -> dict[str, Any]:
    atom = next((a for a in (ctx.get("add") or []) if a.get("pred") == "file"), None)
    if not atom:
        return _model_only("resumer_document", ["Résumé sans document."], why="chemin absent")
    rel = str((atom.get("args") or [""])[0])
    src = resolve_allowed(rel, kind="notes", user_id=user_id) or resolve_allowed(
        rel, kind="reports", user_id=user_id
    )
    if src is None:
        return _model_only(
            "resumer_document",
            [f"{rel} hors data/notes et data/reports. Aucun résumé."],
            why="chemin refusé",
        )
    text = _read_text(src)
    if text is None:
        return _model_only(
            "resumer_document",
            [f"{src} introuvable. Aucun résumé."],
            why="document absent",
        )
    body = _digest(src.name, text)
    dest = resolve_allowed(f"{src.stem}.resume.txt", kind="notes", user_id=user_id)
    if dest is None:
        return _model_only("resumer_document", ["Nom de résumé refusé."], why="chemin refusé")
    mark = fingerprint(body)
    return {
        "executor": "resumer_document",
        "real": True,
        "model_only": False,
        "reversible": True,
        "delegate_graph": False,
        "steps": [
            f"Lire {src} et écrire {dest} ({mark}). "
            "Résumé déterministe (taille + extrait), sans modèle. Aucune suppression."
        ],
        "targets": [{"path": str(dest), "source": str(src)}],
        "before": {},
        "payload": {"path": str(dest), "content": body, "mark": mark},
        "bound_add": [
            {
                "domain": "digital",
                "pred": "file",
                "args": [str(dest)],
                "value": mark,
                "cmp": None,
                "high": None,
            }
        ],
    }


def _observe_file(plan: dict[str, Any]) -> dict[str, Any]:
    payload = plan.get("payload") or {}
    path = Path(str(payload.get("path") or payload.get("dest") or ""))
    text = _read_text(path)
    if text is None:
        return {}
    out = {f"file:{path}": fingerprint(text)}
    src = payload.get("src")
    if src and Path(str(src)).exists():
        out[f"file:{path}"] = "source-encore-la"
    return out


def _calendar_ready() -> tuple[bool, str]:
    from tools.google_api import GOOGLE_INTEGRATIONS, CREDENTIALS_FILE, TOKEN_FILE

    if not GOOGLE_INTEGRATIONS:
        return False, "GOOGLE_INTEGRATIONS=0"
    if not CREDENTIALS_FILE.is_file() and not TOKEN_FILE.is_file():
        return False, "pas de credentials Google"
    return True, ""


def _calendar_create(user_id: str, title: str, start: str) -> dict[str, Any]:
    from tools.google_api import agenda_create

    return agenda_create(user_id, title, start)


def _calendar_get(user_id: str, event_id: str) -> dict[str, Any]:
    from tools.google_api import agenda_get

    return agenda_get(user_id, event_id)


def _calendar_delete(user_id: str, event_id: str) -> dict[str, Any]:
    from tools.google_api import agenda_delete

    return agenda_delete(user_id, event_id)


def _calendar_seen(user_id: str, title: str, start: str) -> bool:
    from tools.google_api import agenda_list

    listed = agenda_list(user_id, days=30, from_date=start[:10] if len(start) >= 10 else None)
    if not listed.get("ok"):
        return False
    for row in listed.get("data") or []:
        if str(row.get("summary") or "") == title and str(row.get("start") or "").startswith(start[:16]):
            return True
        if str(row.get("summary") or "") == title and str(row.get("start") or "").startswith(start[:10]):
            return True
    return False


def _preview_event(user_id: str, ctx: dict) -> dict[str, Any]:
    atom = next((a for a in (ctx.get("add") or []) if a.get("pred") == "event"), None)
    if not atom:
        return _model_only(
            "creer_rappel",
            ["Titre ou heure ISO absents. agenda_create n'est pas appelé."],
            why="horaire absent",
        )
    title = str((atom.get("args") or [""])[0]).strip()
    start = str(atom.get("value") or "").strip()
    ready, why = _calendar_ready()
    if not ready or not title or not start:
        return _model_only(
            "creer_rappel",
            [f"Agenda indisponible ({why or 'titre ou heure manquants'}). Aucun événement."],
            why=why or "horaire absent",
        )
    return {
        "executor": "creer_rappel",
        "real": True,
        "model_only": False,
        "reversible": False,
        "delegate_graph": False,
        "steps": [
            f"agenda_create({user_id}, {title!r}, {start!r}) sur l'agenda Google déjà configuré. "
            "Pas d'autre calendrier."
        ],
        "targets": [{"title": title, "start": start}],
        "before": {},
        "payload": {"title": title, "start": start},
        "bound_add": [
            {
                "domain": "digital",
                "pred": "event",
                "args": [title],
                "value": start,
                "cmp": None,
                "high": None,
            }
        ],
    }


def _run_event(plan: dict[str, Any]) -> dict[str, Any]:
    payload = plan.get("payload") or {}
    res = _calendar_create(
        str(plan.get("user_id") or ""),
        str(payload.get("title") or ""),
        str(payload.get("start") or ""),
    )
    event_id = str(res.get("id") or "")
    if event_id:
        payload["event_id"] = event_id
    return {
        "ok": bool(res.get("ok")),
        "result": res,
        "error": res.get("error"),
        "event_id": event_id,
    }


def _observe_event(plan: dict[str, Any]) -> dict[str, Any]:
    payload = plan.get("payload") or {}
    title = str(payload.get("title") or "")
    start = str(payload.get("start") or "")
    if not _calendar_seen(str(plan.get("user_id") or ""), title, start):
        return {}
    return {f"event:{title}": start}


def _preview_delete(user_id: str, ctx: dict) -> dict[str, Any]:
    atom = next((a for a in (ctx.get("add") or []) if a.get("pred") == "event"), None)
    event_id = str((atom.get("args") or [""])[0]).strip() if atom else ""
    ready, why = _calendar_ready()
    if not ready or not event_id:
        return _model_only(
            "supprimer_rappel",
            [f"Suppression impossible ({why or 'id absent'}). agenda_delete n'est pas appelé."],
            why=why or "id absent",
        )
    found = _calendar_get(user_id, event_id)
    if not found.get("ok") or not found.get("found", False):
        return _model_only(
            "supprimer_rappel",
            [f"Événement {event_id} introuvable. Rien n'est supprimé."],
            why="événement absent",
        )
    title = str(found.get("title") or event_id)
    start = str(found.get("start") or "")
    return {
        "executor": "supprimer_rappel",
        "real": True,
        "model_only": False,
        "reversible": False,
        "delegate_graph": False,
        "steps": [
            f"agenda_delete({event_id}) « {title} » {start}. "
            "Seul cet id est retiré de l'agenda Google déjà configuré."
        ],
        "targets": [{"id": event_id, "title": title, "start": start}],
        "before": {},
        "payload": {"event_id": event_id, "title": title, "start": start},
        "bound_add": [
            {
                "domain": "digital",
                "pred": "event",
                "args": [event_id],
                "value": "absent",
                "cmp": None,
                "high": None,
            }
        ],
    }


def _run_delete(plan: dict[str, Any]) -> dict[str, Any]:
    event_id = str((plan.get("payload") or {}).get("event_id") or "")
    res = _calendar_delete(str(plan.get("user_id") or ""), event_id)
    return {"ok": bool(res.get("ok")), "error": res.get("error"), "event_id": event_id}


def _observe_delete(plan: dict[str, Any]) -> dict[str, Any]:
    event_id = str((plan.get("payload") or {}).get("event_id") or "")
    found = _calendar_get(str(plan.get("user_id") or ""), event_id)
    if not found.get("ok"):
        return {}
    present = bool(found.get("found"))
    return {f"event:{event_id}": "present" if present else "absent"}


def _explore_status() -> dict[str, Any]:
    from exploration.engine import status

    return status()


def _explore_start(targets: list[str] | None) -> dict[str, Any]:
    from exploration.engine import start

    return start(targets)


def _preview_code(user_id: str, ctx: dict) -> dict[str, Any]:
    del user_id, ctx
    try:
        st = _explore_status()
    except Exception as exc:
        return _model_only("explorer_code", [f"Exploration indisponible : {exc}"], why="status")
    targets = [str(t) for t in (st.get("targets") or st.get("sujets") or [])][:4]
    shown = ", ".join(targets) or "périmètre courant de l'exploration"
    return {
        "executor": "explorer_code",
        "real": True,
        "model_only": False,
        "reversible": True,
        "delegate_graph": False,
        "steps": [
            f"exploration.engine.start() sur {shown}. "
            "Réversible : exploration.engine.stop(). Aucun fichier n'est supprimé."
        ],
        "targets": targets,
        "before": {"code.exploration_active": "1" if st.get("active") else "0"},
        "payload": {"targets": targets},
        "bound_add": [
            {
                "domain": "digital",
                "pred": "slot",
                "args": ["code.exploration_active"],
                "value": "1",
                "cmp": "eq",
                "high": None,
            }
        ],
    }


def _run_code(plan: dict[str, Any]) -> dict[str, Any]:
    targets = (plan.get("payload") or {}).get("targets") or None
    res = _explore_start(targets if isinstance(targets, list) else None)
    return {"ok": True, "result": res}


def _observe_code(plan: dict[str, Any]) -> dict[str, Any]:
    del plan
    try:
        st = _explore_status()
    except Exception:
        return {}
    return {"code.exploration_active": "1" if st.get("active") else "0"}


def _run_pytest(path: Path) -> dict[str, Any]:
    import subprocess
    import sys

    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(path), "-q", "--tb=no"],
        cwd=str(_repo_root()),
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )
    text = (proc.stdout or "") + "\n" + (proc.stderr or "")
    passed = re.search(r"(\d+)\s+passed", text)
    failed = re.search(r"(\d+)\s+failed", text)
    return {
        "ok": True,
        "passed": int(passed.group(1)) if passed else 0,
        "failed": int(failed.group(1)) if failed else 0,
        "returncode": proc.returncode,
    }


def _preview_tests(user_id: str, ctx: dict) -> dict[str, Any]:
    del user_id
    atom = next((a for a in (ctx.get("add") or []) if a.get("pred") == "report"), None)
    rel = str((atom.get("args") or [""])[0]) if atom else ""
    root = _repo_root()
    if not rel or rel.startswith("/") or ".." in Path(rel).parts:
        target = None
    else:
        target = (root / rel).resolve()
        try:
            target.relative_to(root)
        except ValueError:
            target = None
    if target is None or not target.is_file() or not target.name.startswith("test_"):
        return _model_only(
            "lancer_tests",
            ["Précisez un fichier test_*.py dans le dépôt. pytest n'est pas lancé."],
            why="fichier de test absent",
        )
    report_rel = f"pytest-{target.stem}.txt"
    report = resolve_allowed(report_rel, kind="reports")
    if report is None:
        return _model_only("lancer_tests", ["Rapport hors data/reports."], why="chemin refusé")
    return {
        "executor": "lancer_tests",
        "real": True,
        "model_only": False,
        "reversible": True,
        "delegate_graph": False,
        "steps": [
            f"pytest {target.relative_to(root)} --tb=no, puis écrire {report} "
            "avec les comptes passed et failed. Aucune autre commande."
        ],
        "targets": [{"test": str(target), "report": str(report)}],
        "before": {},
        "payload": {"test": str(target), "report": str(report)},
        "bound_add": [
            {
                "domain": "digital",
                "pred": "report",
                "args": [str(report)],
                "value": "passed=* failed=*",
                "cmp": None,
                "high": None,
            }
        ],
    }


def _run_tests(plan: dict[str, Any]) -> dict[str, Any]:
    payload = plan.get("payload") or {}
    counted = _run_pytest(Path(str(payload.get("test") or "")))
    body = f"passed={counted.get('passed', 0)} failed={counted.get('failed', 0)}\n"
    written = _write_text(Path(str(payload.get("report") or "")), body)
    written["counts"] = body.strip()
    return written


def _observe_tests(plan: dict[str, Any]) -> dict[str, Any]:
    path = Path(str((plan.get("payload") or {}).get("report") or ""))
    text = _read_text(path)
    if text is None:
        return {}
    line = text.strip().splitlines()[0] if text.strip() else ""
    return {f"report:{path}": line}


_Preview = Callable[[str, dict], dict[str, Any]]
_Run = Callable[[dict[str, Any]], dict[str, Any]]
_Observe = Callable[[dict[str, Any]], dict[str, Any]]

_REGISTRY: dict[str, tuple[_Preview, _Run, _Observe]] = {}


def register_executor(name: str, preview: _Preview, run: _Run, observe: _Observe) -> None:
    """Branche une action future, y compris un domaine physique, sur le même triplet."""
    _REGISTRY[name] = (preview, run, observe)


def known_executors() -> list[str]:
    _install()
    return sorted(_REGISTRY)


def _wrap(fn: Callable[[str, dict], dict[str, Any]]) -> _Preview:
    return fn


def _install() -> None:
    if _REGISTRY:
        return

    def preview_named(name: str) -> _Preview:
        def _preview(user_id: str, ctx: dict) -> dict[str, Any]:
            return fn_table[name](name, user_id, ctx)

        return _preview

    fn_table: dict[str, Callable[..., dict]] = {}

    def add(name: str, preview: Callable[..., dict], run: _Run, observe: _Observe) -> None:
        fn_table[name] = preview
        register_executor(name, preview_named(name), run, observe)

    add("ajouter_fait", _preview_fact, _run_fact, _observe_fact)
    add("corriger_fait", _preview_fact, _run_fact, _observe_fact)
    add("verifier_fait", _preview_fact, _run_fact, _observe_fact)
    add("classer_mails", _preview_mail, _run_mail, _observe_mail)
    add("archiver_mails", _preview_mail, _run_mail, _observe_mail)
    add("etiqueter_mails", _preview_mail, _run_mail, _observe_mail)

    def _note(name: str, user_id: str, ctx: dict) -> dict[str, Any]:
        del name
        return _preview_note(user_id, ctx)

    def _move(name: str, user_id: str, ctx: dict) -> dict[str, Any]:
        del name
        return _preview_move(user_id, ctx)

    def _summary(name: str, user_id: str, ctx: dict) -> dict[str, Any]:
        del name
        return _preview_summary(user_id, ctx)

    def _event(name: str, user_id: str, ctx: dict) -> dict[str, Any]:
        del name
        return _preview_event(user_id, ctx)

    def _drop(name: str, user_id: str, ctx: dict) -> dict[str, Any]:
        del name
        return _preview_delete(user_id, ctx)

    def _code(name: str, user_id: str, ctx: dict) -> dict[str, Any]:
        del name
        return _preview_code(user_id, ctx)

    def _tests(name: str, user_id: str, ctx: dict) -> dict[str, Any]:
        del name
        return _preview_tests(user_id, ctx)

    add("creer_note", _note, _run_note, _observe_file)
    add("deplacer_fichier", _move, _run_move, _observe_file)
    add("resumer_document", _summary, _run_note, _observe_file)
    add("creer_rappel", _event, _run_event, _observe_event)
    add("supprimer_rappel", _drop, _run_delete, _observe_delete)
    add("explorer_code", _code, _run_code, _observe_code)
    add("lancer_tests", _tests, _run_tests, _observe_tests)
    add("ajuster_seuil", _preview_threshold, _run_threshold, _observe_threshold)


def _threshold_detail(ctx: dict) -> dict[str, Any]:
    """Lit le détail depuis le payload / les effets ``threshold``."""
    payload = dict(ctx.get("payload") or {})
    if payload.get("action") and payload.get("tunable"):
        return {
            "action": str(payload["action"]),
            "tunable_key": str(payload.get("tunable") or payload.get("tunable_key") or ""),
            "slot": str(payload.get("slot") or ""),
            "cmp": str(payload.get("cmp") or "lt"),
            "old": payload.get("old"),
            "new": payload.get("new"),
            "n_ok_side": payload.get("n_ok_side"),
            "k_ok_side": payload.get("k_ok_side"),
            "n_other": payload.get("n_other"),
            "k_other": payload.get("k_other"),
            "n_trials": payload.get("n_trials"),
            "unit_fr": payload.get("unit_fr") or "",
        }
    for atom in ctx.get("add") or []:
        if str(atom.get("pred") or "") != "threshold":
            continue
        args = [str(a) for a in (atom.get("args") or [])]
        if len(args) < 2:
            continue
        return {
            "action": args[0],
            "tunable_key": args[1],
            "slot": "",
            "cmp": str(atom.get("cmp") or "lt"),
            "old": None,
            "new": atom.get("value"),
            "n_ok_side": None,
            "k_ok_side": None,
            "n_other": None,
            "k_other": None,
            "n_trials": None,
            "unit_fr": "",
        }
    existing = ctx.get("threshold")
    return dict(existing) if isinstance(existing, dict) else {}


def _pct_pair(k: Any, n: Any) -> str:
    try:
        kk, nn = float(k), float(n)
        if nn <= 0:
            return "—"
        return f"{round(100 * kk / nn)} % ({_fmt_count(kk)}/{_fmt_count(nn)})"
    except (TypeError, ValueError):
        return "—"


def _fmt_count(n: float) -> str:
    return str(int(n)) if float(n).is_integer() else f"{n:.1f}"


def _preview_threshold(name: str, user_id: str, ctx: dict) -> dict[str, Any]:
    del name
    from world.action_models import cmp_symbol, get_model, slot_label_fr
    from world.threshold_learning import peek_proof, public_threshold_detail

    proof = peek_proof()
    if proof:
        safe = public_threshold_detail(proof)
        ctx = dict(ctx)
        ctx["payload"] = {
            **(ctx.get("payload") or {}),
            **safe,
            "tunable": safe.get("tunable_key"),
        }
        ctx["payload"].pop("_proof", None)
        ctx["threshold"] = safe
    detail = _threshold_detail(ctx)
    # #47 — jamais exposer la clé interne _proof
    if isinstance(ctx.get("payload"), dict):
        ctx["payload"].pop("_proof", None)
    action = str(detail.get("action") or "")
    tunable_key = str(detail.get("tunable_key") or "")
    model = get_model(action)
    tun = None
    if model is not None:
        for candidate in model.tunables:
            if candidate.key == tunable_key:
                tun = candidate
                break
    slot = str(detail.get("slot") or (tun.slot if tun else ""))
    cmp = str(detail.get("cmp") or (tun.cmp if tun else "lt"))
    unit = str(detail.get("unit_fr") or (tun.unit_fr if tun else ""))
    old = detail.get("old")
    new = detail.get("new")
    label = slot_label_fr(slot) if slot else slot
    op = cmp_symbol(cmp)
    unit_s = f" {unit}" if unit else ""
    n_trials = detail.get("n_trials")
    side = _pct_pair(detail.get("k_ok_side"), detail.get("n_ok_side"))
    other = _pct_pair(detail.get("k_other"), detail.get("n_other"))
    old_s = "∅" if old is None else f"{old}{unit_s}"
    new_s = f"{new}{unit_s}" if new is not None else "?"
    proof = (
        f"Sur {_fmt_count(float(n_trials or 0))} essais, {action} réussit {side} "
        f"quand {label} {op} {new}{unit_s}, {other} sinon"
    )
    if old is None:
        step = f"{proof} : poser le seuil {new_s} ?"
    else:
        step = f"{proof} : remplacer le seuil {old_s} par {new_s} ?"
    threshold = {
        "action": action,
        "tunable_key": tunable_key,
        "slot": slot,
        "cmp": cmp,
        "old": old,
        "new": None if new is None else float(new),
        "n_ok_side": detail.get("n_ok_side"),
        "k_ok_side": detail.get("k_ok_side"),
        "n_other": detail.get("n_other"),
        "k_other": detail.get("k_other"),
        "n_trials": detail.get("n_trials"),
        "unit_fr": unit,
    }
    return {
        "executor": "ajuster_seuil",
        "real": True,
        "model_only": False,
        "reversible": True,
        "delegate_graph": False,
        "steps": [
            step,
            "Modèle seulement au sens commande machine : aucune commande n'est lancée, "
            "seule la condition de l'action change.",
        ],
        "targets": [f"threshold:{action}:{tunable_key}"],
        "before": {"old": old},
        "payload": {
            "action": action,
            "tunable": tunable_key,
            "tunable_key": tunable_key,
            "slot": slot,
            "cmp": cmp,
            "old": old,
            "new": None if new is None else float(new),
            "n_ok_side": detail.get("n_ok_side"),
            "k_ok_side": detail.get("k_ok_side"),
            "n_other": detail.get("n_other"),
            "k_other": detail.get("k_other"),
            "n_trials": detail.get("n_trials"),
            "unit_fr": unit,
            "user_id": user_id,
        },
        "threshold": threshold,
    }


def _run_threshold(plan: dict[str, Any]) -> dict[str, Any]:
    from world.threshold_learning import (
        activate_param,
        clamp_threshold,
        get_active_param,
    )

    payload = dict(plan.get("payload") or {})
    payload.pop("_proof", None)
    detail = plan.get("threshold") if isinstance(plan.get("threshold"), dict) else {}
    if isinstance(detail, dict):
        detail = {k: v for k, v in detail.items() if k != "_proof"}
    action = str(payload.get("action") or detail.get("action") or "")
    tunable_key = str(
        payload.get("tunable") or payload.get("tunable_key") or detail.get("tunable_key") or ""
    )
    slot = str(payload.get("slot") or detail.get("slot") or "")
    cmp = str(payload.get("cmp") or detail.get("cmp") or "lt")
    new = payload.get("new", detail.get("new"))
    if not action or not tunable_key or new is None:
        return {"ok": False, "error": "seuil incomplet"}
    user_id = str(plan.get("user_id") or payload.get("user_id") or "")
    # Current toujours serveur — ne jamais faire confiance à payload/detail ``old``.
    active = get_active_param(user_id, action, tunable_key) if user_id else None
    current = float(active["value"]) if active is not None else None
    # Bornes serveur (ignore une valeur client hors plage / pas trop grand)
    from world.action_models import get_model

    min_v = max_v = max_step = None
    model = get_model(action)
    if model is not None:
        for tun in model.tunables:
            if tun.key == tunable_key:
                min_v, max_v, max_step = tun.min_value, tun.max_value, tun.max_step
                if current is None and tun.default is not None:
                    try:
                        current = float(tun.default)
                    except (TypeError, ValueError):
                        current = None
                break
    bounded = float(new)
    if min_v is not None and max_v is not None:
        bounded = clamp_threshold(
            bounded,
            min_value=min_v,
            max_value=max_v,
            current=current,
            max_step=max_step,
        )
    res = activate_param(
        user_id,
        action,
        tunable_key,
        slot=slot,
        cmp=cmp,
        value=bounded,
        source_proposal_id=str(plan.get("proposal_id") or "") or None,
        min_value=min_v,
        max_value=max_v,
        max_step=max_step,
        current=current,
    )
    out = {"ok": True, "param": res.get("param"), "store": res.get("store")}
    out.pop("_proof", None)
    return out


def _observe_threshold(plan: dict[str, Any]) -> dict[str, Any]:
    from world.threshold_learning import read_param_value

    payload = dict(plan.get("payload") or {})
    detail = plan.get("threshold") if isinstance(plan.get("threshold"), dict) else {}
    action = str(payload.get("action") or detail.get("action") or "")
    tunable_key = str(
        payload.get("tunable") or payload.get("tunable_key") or detail.get("tunable_key") or ""
    )
    user_id = str(plan.get("user_id") or payload.get("user_id") or "")
    value = read_param_value(user_id, action, tunable_key)
    key = f"threshold:{action}:{tunable_key}"
    if value is None:
        return {}
    text = str(int(value)) if float(value).is_integer() else str(value)
    return {key: text}


def preview_for(name: str, user_id: str, context: dict | None = None) -> dict[str, Any]:
    _install()
    # Enregistrement tardif si le registre a été peuplé avant cette version.
    if name == "ajuster_seuil" and "ajuster_seuil" not in _REGISTRY:
        register_executor(
            "ajuster_seuil",
            lambda uid, ctx: _preview_threshold("ajuster_seuil", uid, ctx),
            _run_threshold,
            _observe_threshold,
        )
    ctx = dict(context or {})
    if name in _MACHINE_ACTIONS:
        return _model_only(
            name,
            [
                "CPU, RAM et batterie sont des observations, pas des effets. "
                "Aucun renice, aucun gc, aucune commande machine."
            ],
            why="métrique machine",
        )
    row = _REGISTRY.get(name)
    if row is None:
        return _model_only(
            name,
            [f"Pas d'exécuteur pour {name}. Aucune commande."],
            why="exécuteur absent",
        )
    try:
        plan = row[0](user_id, ctx)
    except Exception as exc:
        return _model_only(name, [f"Aperçu indisponible : {exc}. Aucune commande."], why="aperçu")
    plan.setdefault("executor", name)
    return plan


def _slot_of(atom: dict) -> str | None:
    pred = str(atom.get("pred") or "")
    args = [str(a) for a in (atom.get("args") or [])]
    domain = str(atom.get("domain") or "")
    if pred == "slot" and args:
        return args[0]
    if pred == "threshold" and len(args) >= 2:
        return f"threshold:{args[0]}:{args[1]}"
    if domain == "symbolic" and pred in {"in", "subset", "not_in", "not_subset"} and len(args) == 2:
        return _fact_key(pred, args[0], args[1])
    if pred in {"file", "mail", "event", "report"} and args:
        return f"{pred}:{args[0]}"
    return None


def _matches(observed: Any, expected: Any) -> bool:
    if expected in (None, ""):
        return observed not in (None, "")
    text = "" if observed is None else str(observed)
    want = str(expected)
    if want == "passed=* failed=*":
        return _COUNTS.match(text) is not None
    return text == want


def _cmp_of(atom: dict) -> str:
    from core.compare import canon_op

    raw = atom.get("cmp")
    if raw in (None, ""):
        return "eq"
    try:
        return canon_op(str(raw))
    except ValueError:
        return "eq"


def _matches_atom(observed: Any, atom: dict) -> bool:
    """Égalité (motifs compris) ou seuil ``cmp``/``high`` via ``holds_number``.

    Pour ``threshold``, ``cmp`` décrit la condition apprise (lt/le/…), pas
    la vérification de l'écriture : on compare la valeur posée en égalité.
    """
    from core.compare import holds_number

    if str(atom.get("pred") or "") == "threshold":
        return _matches(observed, atom.get("value"))
    kind = _cmp_of(atom)
    if kind == "eq" and atom.get("cmp") in (None, "", "eq"):
        return _matches(observed, atom.get("value"))
    return holds_number(observed, kind, atom.get("value"), atom.get("high"))


def _absent(observed: Any) -> bool:
    return observed in (None, "", "absent", "0")


def _after_value(after: Any, atom: dict) -> tuple[bool, str | None]:
    """(présent, valeur) dans le monde observé après coup."""
    domain = str(atom.get("domain") or "")
    pred = str(atom.get("pred") or "")
    args = tuple(str(a) for a in (atom.get("args") or ()))
    for got in getattr(after, "atoms", ()):
        if got.domain == domain and got.pred == pred and got.args == args:
            return True, got.value
    return False, None


def _world_checkable(atom: dict) -> bool:
    domain = str(atom.get("domain") or "")
    if domain in {"symbolic", "physical"}:
        return True
    return domain == "digital" and str(atom.get("pred") or "") == "slot"


def _check(atom: dict, observed: dict[str, Any], after: Any, *, effect: str) -> dict | None:
    slot = _slot_of(atom)
    expected = atom.get("value")
    cmp = _cmp_of(atom)
    seen: Any = None
    ok: bool | None
    if slot is not None and slot in observed:
        seen = observed.get(slot)
        ok = _absent(seen) if effect == "delete" else _matches_atom(seen, atom)
        via = "executor"
    elif after is not None and _world_checkable(atom):
        present, seen = _after_value(after, atom)
        if effect == "delete":
            ok = not present
        elif str(atom.get("domain") or "") == "symbolic":
            # La charge d'un fait symbolique est sa provenance, pas un état.
            ok = present
        elif not present:
            ok = False
        elif expected is None and atom.get("cmp") in (None, ""):
            ok = True
        else:
            ok = _matches_atom(seen, atom)
        via = "monde"
    elif slot is not None and effect == "add":
        # Comportement historique : un slot attendu mais non relu est un écart.
        ok = False
        via = "executor"
    elif slot is None and effect == "add" and after is None:
        return None if not _world_checkable(atom) else {
            "slot": _ref_text(atom),
            "expected": expected,
            "observed": None,
            "cmp": cmp,
            "ok": None,
            "effect": effect,
            "verdict": "unverifiable",
            "via": None,
            "atom": dict(atom),
        }
    else:
        ok = None
        via = None
    if ok is None:
        verdict = "unverifiable"
    elif ok:
        verdict = "confirmed"
    elif seen in (None, "") and effect == "add":
        verdict = "missing"
    else:
        verdict = "contradicted"
    return {
        "slot": slot or _ref_text(atom),
        "expected": expected,
        "observed": None if seen is None else str(seen),
        "cmp": cmp,
        "ok": ok,
        "effect": effect,
        "verdict": verdict,
        "via": via,
        "atom": dict(atom),
    }


def _ref_text(atom: dict) -> str:
    args = ":".join(str(a) for a in (atom.get("args") or []))
    return f"{atom.get('domain')}:{atom.get('pred')}:{args}"


def _judge(
    add: list[dict],
    observed: dict[str, Any],
    *,
    delete: list[dict] | None = None,
    after: Any = None,
    prediction: dict | None = None,
) -> list[dict]:
    """Vérifie chaque effet. ``ok`` vaut ``None`` quand rien ne peut l'observer."""
    from world.prediction import conf_of

    checks = []
    for effect, atoms in (("add", add or []), ("delete", delete or [])):
        for atom in atoms:
            if not isinstance(atom, dict):
                continue
            row = _check(atom, observed or {}, after, effect=effect)
            if row is None:
                continue
            if prediction is not None:
                row["conf"] = conf_of(prediction, atom)
            checks.append(row)
    return checks


def _status_of(checks: list[dict], *, model_only: bool) -> str:
    if model_only:
        return "model_only"
    verifiable = [c for c in checks if c.get("ok") is not None]
    if not verifiable or not all(c["ok"] for c in verifiable):
        if any(c["ok"] for c in verifiable):
            return "partial"
        return "failed"
    return "success"


def _model_only_outcome(entry: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    from world.compare_outcome import compare

    return {
        "status": "model_only",
        "real": False,
        "checks": [],
        "notes": notes,
        "applied_observed": [],
        "run": None,
        "comparison": compare(entry.get("prediction"), [], model_only=True),
    }


def execute_and_verify(
    entry: dict[str, Any],
    *,
    before: Any = None,
    observe_world: Callable[[str], Any] | None = None,
    passive: Any = None,
    started_at: float | None = None,
) -> dict[str, Any]:
    """Appelé seulement après Approuver.

    ``before`` est le monde observé juste avant l'exécution. Avec
    ``observe_world``, le monde est relu après ``observe`` pour comparer la
    prédiction (``entry["prediction"]``) et repérer les effets de bord.
    ``passive`` / ``started_at`` permettent de séparer causé / dérive passive.
    """
    _install()
    from world.action_stats import now_ts

    t0 = now_ts(started_at)
    plan = dict(entry.get("execution") or {})
    name = str(plan.get("executor") or entry.get("name") or "")
    plan["user_id"] = entry.get("user_id")
    plan["proposal_id"] = entry.get("id")
    if name in _MACHINE_ACTIONS or plan.get("model_only") or not plan.get("real"):
        return _model_only_outcome(entry, list(plan.get("steps") or ["Aucune commande."]))
    row = _REGISTRY.get(name)
    if row is None:
        return _model_only_outcome(entry, ["exécuteur réel absent"])
    try:
        run = row[1](plan)
    except Exception as exc:
        run = {"ok": False, "error": str(exc)}
    try:
        observed = row[2](plan) or {}
    except Exception:
        observed = {}
    after = None
    if observe_world is not None and before is not None:
        try:
            after = observe_world(str(entry.get("user_id") or ""))
        except Exception:
            after = None
    dt_s = max(0.0, now_ts() - t0)
    prediction = entry.get("prediction") if isinstance(entry.get("prediction"), dict) else None
    checks = _judge(
        entry.get("add") or [],
        observed,
        delete=entry.get("delete") or [],
        after=after,
        prediction=prediction,
    )
    notes = list(plan.get("steps") or [])
    if run.get("error"):
        notes.append(str(run["error"]))
    if run.get("counts"):
        notes.append(str(run["counts"]))
    sources = [item for item in (run.get("sources") or []) if isinstance(item, dict)]
    for item in sources:
        notes.append(f"source {item.get('domain') or '?'} : {item.get('url') or ''}")
    event_id = str(run.get("event_id") or "")
    if event_id:
        notes.append(f"id événement : {event_id}")
    from world.compare_outcome import compare

    comparison = compare(
        prediction,
        checks,
        before=before if after is not None else None,
        after=after,
        run=run,
        passive=passive,
        dt_s=dt_s,
        user_id=str(entry.get("user_id") or "") or None,
        action=name or None,
    )
    # Après marquage drift_explained (ok=None), comme unverifiable pour le status.
    status = _status_of(checks, model_only=False)
    if run.get("ok") is False:
        status = "failed"
    out: dict[str, Any] = {
        "status": status,
        "real": True,
        "checks": checks,
        "notes": notes,
        "applied_observed": [
            {"slot": key, "value": None if val is None else str(val)}
            for key, val in observed.items()
        ],
        "run": {k: v for k, v in run.items() if k != "status"},
        "comparison": comparison,
    }
    if sources:
        out["sources"] = sources
    if event_id:
        out["event_id"] = event_id
    if status == "success" and isinstance(run.get("undo"), dict):
        out["undo"] = run["undo"]
    return out
