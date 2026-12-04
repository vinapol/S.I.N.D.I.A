"""Slack → filtre IT/dev → entrée Suivi SINDIA (liens Codeur/Texer).

Kill-switch : SLACK_CODEUR_PIPELINE=1
Ne crée PAS d'opportunité côté Texer : on lit les liens du message Slack
et on les range dans le Suivi SINDIA. Pitch Texer optionnel si déjà un id
(SLACK_CODEUR_GENERATE_PITCH=1). Aucun envoi auto sur Codeur.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any
from core.identity import DEFAULT_USER_ID

ACTIVE = os.getenv("SLACK_CODEUR_PIPELINE", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}
MCP_SERVER = (os.getenv("TEXER_MCP_SERVER") or "texer").strip()
TJM = float(os.getenv("SLACK_CODEUR_TJM") or os.getenv("MOISE_TJM") or "200")
URL_TMPL = (
    os.getenv("TEXER_OPP_URL_TEMPLATE")
    or "https://cockpit.plateform.zot-si.fr/opportunities/{id}"
).strip()
CRAWL_MAX = int(os.getenv("SLACK_CODEUR_CRAWL_MAX") or "40")
# Pitch MCP sur une opp déjà existante (jamais de create)
GENERATE_PITCH = os.getenv("SLACK_CODEUR_GENERATE_PITCH", "0").strip().lower() in {
    "1",
    "true",
    "yes",
    "on",
}

_CODEUR_URL = re.compile(
    r"https?://(?:www\.)?codeur\.com/projects/(\d+)[^\s\]>)\"']*",
    re.I,
)
# "opportunities" (en) = opportunit + ie + s ; "opportunité(s)" (fr) aussi
_TEXER_OPP = re.compile(
    r"(?:opportunit(?:ie|[eé])s?|opportunity)[/:]([a-z0-9]{20,})",
    re.I,
)
_TEXER_URL_FULL = re.compile(
    r"https?://[^\s<>\"']+/(?:opportunit(?:ie|[eé])s?|opportunity)/([a-z0-9]{20,})",
    re.I,
)
# Stack / build réel (suffit seul ; bat aussi un signal com/SEO)
_IT_STRONG = re.compile(
    r"(?i)\b("
    r"d[eé]velopp(?:eur|ement|er)?|full[- ]?stack|front[- ]?end|back[- ]?end|"
    r"webapp|saas|api\b|rest\b|logiciel(?:\s+m[eé]tier)?|"
    r"react|next\.?js|node(?:\.?js)?|typescript|javascript|python|django|"
    r"fastapi|nestjs|symfony|laravel|"
    r"mobile|flutter|react\s*native|ios|android|supabase|postgres|"
    r"firebase|docker|devops|mvp\b|codage|bug\b|"
    r"transfert\s+de\s+code|agent\s+ia|"
    r"applications?\s+(?:web|mobile|saas)|app\s+web"
    r")\b"
)
# CMS / vitrine — OK seuls, insuffisants face à du com/SEO
_IT_WEAK = re.compile(
    r"(?i)\b("
    r"site\s+(?:web|internet|vitrine)|wordpress|woocommerce|shopify|"
    r"no[- ]?code|low[- ]?code|lovable|ovh|h[eé]bergement|"
    r"int[eé]gration\s+web|refonte\s+(?:web|site)|ecommerce|e[- ]commerce|"
    r"projet\s+(?:web|tech|informatique)|applications?"
    r")\b"
)
_IT_POS = re.compile(
    r"(?i)\b("
    r"d[eé]velopp(?:eur|ement|er)?|full[- ]?stack|front[- ]?end|back[- ]?end|"
    r"site\s+(?:web|internet|vitrine)|webapp|applications?|"
    r"saas|api\b|rest\b|logiciel(?:\s+m[eé]tier)?|"
    r"react|next\.?js|node(?:\.?js)?|typescript|javascript|python|django|"
    r"fastapi|nestjs|symfony|laravel|wordpress|woocommerce|shopify|"
    r"mobile|flutter|react\s*native|ios|android|supabase|postgres|"
    r"firebase|docker|devops|int[eé]gration\s+web|mvp\b|"
    r"projet\s+(?:web|tech|informatique)|agent\s+ia|codage|bug\b|"
    r"no[- ]?code|low[- ]?code|lovable|ovh|h[eé]bergement|"
    r"transfert\s+de\s+code|refonte\s+(?:web|site)|ecommerce|e[- ]commerce|"
    r"app\s+web"
    r")\b"
)
_IT_NEG = re.compile(
    r"(?i)\b("
    r"community\s+manager|r[eé]seaux?\s+sociaux|social\s+media|"
    r"marketing\s+digital|digital\s+marketing|"
    r"publicit[eé]\s+(?:facebook|meta|google)|"
    r"google\s*ads|meta\s*ads|facebook\s*ads|\bads\b|"
    r"campagne\s+(?:google|meta|facebook|pub|publicitaire)|"
    r"apporteurs?\s+d['’\s]*affaires|apporteur\b|affiliation|"
    r"prospection|t[eé]l[eé]?prospect(?:eur|ion)|closing\b|lead\s*gen|"
    r"graphiste|motion\s+design|montage\s+vid[eé]o|traduct(?:eur|ion)|"
    r"r[eé]dacteur\s+web(?!\s+d[eé]v)|"
    r"seo\b|r[eé]f[eé]rencement|"
    r"comptable|logo\b|monteur\s+film|"
    r"assistante?\s+administratif|community\b|"
    r"r[eé]partition\s+codeur"
    r")\b"
)


def _signal_blob(text: str) -> str:
    """Titre + slug Codeur (les mots du path comptent comme signal)."""
    t = text or ""
    slug_bits: list[str] = []
    for m in _CODEUR_URL.finditer(t):
        # …/projects/493578-foo-bar → foo bar
        path = m.group(0).split("/projects/", 1)[-1]
        path = re.sub(r"^\d+-?", "", path)
        slug_bits.append(path.replace("-", " ").replace("_", " "))
    t_sig = _CODEUR_URL.sub(" ", t)
    t_sig = _TEXER_URL_FULL.sub(" ", t_sig)
    return (t_sig + " " + " ".join(slug_bits)).strip()


def is_it_dev_message(text: str) -> bool:
    """Heuristique : IT/dev à répondre — refuse com/ads/apporteur et neutres.

    Un lien Codeur seul ne suffit plus : il faut un signal tech (titre ou slug).
    Face à du SEO/com : exige un signal *fort* (stack/build), pas juste WordPress.
    """
    t = (text or "").strip()
    if not t:
        return False
    blob = _signal_blob(t)
    strong = bool(_IT_STRONG.search(blob))
    weak = bool(_IT_WEAK.search(blob))
    neg = bool(_IT_NEG.search(blob))
    if neg and not strong:
        return False
    if strong:
        return True
    if weak and not neg:
        return True
    # Neutre (ex. « Projet confidentiel ») : pas dans la file « à répondre »
    return False


def extract_codeur_project(text: str) -> dict[str, str] | None:
    m = _CODEUR_URL.search(text or "")
    if not m:
        return None
    return {
        "source_id": m.group(1),
        "url": m.group(0).rstrip(").,]<>"),
    }


def extract_texer_opportunity_id(text: str) -> str | None:
    t = text or ""
    m = _TEXER_URL_FULL.search(t) or _TEXER_OPP.search(t)
    return m.group(1) if m else None


def extract_texer_opportunity_url(text: str) -> str | None:
    """URL Texer complète si présente dans le message Slack."""
    m = _TEXER_URL_FULL.search(text or "")
    if not m:
        return None
    return m.group(0).rstrip(").,]<>")


def texer_opportunity_url(opportunity_id: str, *, preferred: str | None = None) -> str:
    if preferred and opportunity_id and opportunity_id in preferred:
        return preferred.rstrip(").,]<>")
    return URL_TMPL.replace("{id}", opportunity_id)


def _mcp(tool: str, arguments: dict | None = None) -> dict[str, Any]:
    from tools.mcp_client import mcp_call

    return mcp_call(DEFAULT_USER_ID, MCP_SERVER, tool, arguments or {})


def _parse_structured(out: dict[str, Any]) -> Any:
    if not out.get("ok"):
        return None
    structured = out.get("structured")
    if structured is not None:
        return structured
    raw = out.get("result") or ""
    if isinstance(raw, (dict, list)):
        return raw
    try:
        return json.loads(raw) if raw.strip().startswith(("{", "[")) else raw
    except Exception:
        return raw


def _row_matches_source_id(row: dict[str, Any], source_id: str) -> bool:
    sid = str(row.get("sourceId") or row.get("source_id") or "")
    url = str(row.get("url") or "")
    if sid == source_id or (source_id and source_id in url):
        return True
    # id parfois dans le path Codeur
    if source_id and (f"/{source_id}-" in url or f"/{source_id}/" in url):
        return True
    return False


def _title_match_score(title: str, title_hint: str) -> int:
    """Score heuristique pour prioriser opportunity_get (list Texer sans sourceId)."""
    hint = (title_hint or "").casefold().strip()
    t = (title or "").casefold().strip()
    if not hint or not t:
        return 0
    if hint == t or hint in t or t in hint:
        return 3
    if hint[:48] in t or t[:48] in hint:
        return 2
    ht = set(re.findall(r"[a-z0-9àâäéèêëïîôùûüç]{4,}", hint))
    tt = set(re.findall(r"[a-z0-9àâäéèêëïîôùûüç]{4,}", t))
    if ht and tt and len(ht & tt) >= 2:
        return 1
    return 0


def _find_opp_by_source_id(
    source_id: str,
    *,
    title_hint: str = "",
) -> dict[str, Any] | None:
    """Retrouve une opp Codeur. ``opportunity_list`` omet souvent sourceId/url → enrichit via get."""
    if not source_id:
        return None
    listed = _mcp(
        "opportunity_list",
        {
            "source": "codeur.com",
            "limit": 50,
            "createdSinceHours": 72,
        },
    )
    data = _parse_structured(listed)
    rows: list[Any] = []
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        rows = data.get("data") or data.get("items") or data.get("opportunities") or []
    for row in rows or []:
        if isinstance(row, dict) and _row_matches_source_id(row, source_id):
            return row

    # List tronquée : prioriser les titres proches puis opportunity_get
    ranked: list[tuple[int, dict[str, Any]]] = []
    for row in rows or []:
        if not isinstance(row, dict) or not row.get("id"):
            continue
        score = _title_match_score(str(row.get("title") or ""), title_hint)
        ranked.append((score, row))
    ranked.sort(key=lambda x: (-x[0], str(x[1].get("id") or "")))
    has_hint_hits = bool(ranked and ranked[0][0] > 0)
    probed = 0
    for score, row in ranked:
        if has_hint_hits and score <= 0:
            break
        if not has_hint_hits and probed >= 15:
            break
        probed += 1
        got = _mcp("opportunity_get", {"opportunityId": str(row["id"])})
        detail = _parse_structured(got)
        if isinstance(detail, dict) and _row_matches_source_id(detail, source_id):
            return detail
    return None


def _ensure_from_codeur(url: str, source_id: str, title_hint: str) -> dict[str, Any]:
    """Crawl puis match ; sinon create manuelle."""
    found = _find_opp_by_source_id(source_id, title_hint=title_hint)
    if found and found.get("id"):
        return {"ok": True, "opportunity": found, "created": False}

    crawl = _mcp(
        "opportunity_crawl_codeur",
        {"maxItems": CRAWL_MAX, "forceUpdate": False},
    )
    if not crawl.get("ok"):
        # on tente quand même create
        pass
    found = _find_opp_by_source_id(source_id, title_hint=title_hint)
    if found and found.get("id"):
        return {"ok": True, "opportunity": found, "created": False, "crawled": True}

    created = _mcp(
        "opportunity_create",
        {
            "title": (title_hint or f"Codeur #{source_id}")[:180],
            "source": "codeur.com",
            "sourceId": source_id,
            "url": url,
            "description": title_hint or url,
            "pricingType": "FORFAIT",
            "tags": ["web", "slack-pipeline"],
        },
    )
    data = _parse_structured(created)
    oid = None
    if isinstance(data, dict):
        oid = data.get("id") or (data.get("data") or {}).get("id")
    if not oid:
        # Souvent déjà créée côté Slack/Texer → re-match
        found = _find_opp_by_source_id(source_id, title_hint=title_hint)
        if found and found.get("id"):
            return {"ok": True, "opportunity": found, "created": False, "recovered": True}
        return {
            "ok": False,
            "error": created.get("error") or "opportunité introuvable après crawl/create",
            "crawl": crawl,
            "create": created,
        }
    return {
        "ok": True,
        "opportunity": {"id": oid, "title": title_hint, "url": url, "sourceId": source_id},
        "created": True,
    }


def _generate_pitch(opportunity_id: str) -> dict[str, Any]:
    """Pipeline génération réponse (pas d'envoi Codeur)."""
    # Pitch rapide = message copiable
    pitch = _mcp(
        "opportunity_bulk_generate_pitch",
        {"ids": [opportunity_id], "tjm": TJM, "includeMockup": False},
    )
    if pitch.get("ok"):
        return {"ok": True, "via": "bulk_generate_pitch", "raw": pitch}
    # Fallback pipeline HITL (génère aussi le message)
    prep = _mcp(
        "opportunity_prepare_codeur_hitl",
        {"opportunityId": opportunity_id, "force": False},
    )
    if prep.get("ok"):
        return {"ok": True, "via": "prepare_codeur_hitl", "raw": prep}
    return {
        "ok": False,
        "error": pitch.get("error") or prep.get("error") or "génération échouée",
        "pitch": pitch,
        "prep": prep,
    }


def _now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()


def format_error_message(raw: Any, *, fallback: str = "Erreur pipeline Codeur/Texer") -> str:
    """Message d'erreur lisible (français) pour le Suivi / toasts."""
    if raw is None or raw == "":
        return fallback
    if isinstance(raw, dict):
        for key in ("error", "message", "detail", "msg"):
            val = raw.get(key)
            if val:
                return format_error_message(val, fallback=fallback)
        try:
            raw = json.dumps(raw, ensure_ascii=False)
        except Exception:
            raw = str(raw)
    text = str(raw).strip()
    if not text:
        return fallback
    # Coupe le JSON bruit / stack trop long
    if text.startswith("{") and len(text) > 180:
        text = text[:177] + "…"
    return text[:400]


def _notify(title: str, body: str, *, ref: str | None = None) -> None:
    try:
        from perception.desktop_toast import show_desktop_alert

        show_desktop_alert(title=title, body=body, channel="codeur")
    except Exception:
        pass
    try:
        from perception.channels import _event_for_user, _load_state, _push_alert, _save_state

        state = _load_state()
        _push_alert(state, channel="codeur", title=title, body=body, ref=ref)
        _save_state(state)
        _event_for_user(DEFAULT_USER_ID, f"[codeur] {title} — {body[:160]}", "codeur")
    except Exception:
        pass


def _record_suivi(
    *,
    title: str,
    status: str,
    texer_url: str | None = None,
    codeur_url: str | None = None,
    opportunity_id: str | None = None,
    ref: str | None = None,
    error: str | None = None,
) -> dict[str, Any]:
    """Persiste un hit Codeur/Texer pour le panneau Suivi."""
    import uuid

    from perception.channels import _load_state, _save_state

    state = _load_state()
    rows: list[dict[str, Any]] = list(state.get("codeur_suivi") or [])
    oid = (opportunity_id or "").strip()
    # Dédup : même opportunité ouverte → on met à jour
    for row in rows:
        if oid and str(row.get("opportunity_id") or "") == oid and row.get("statut") != "closed":
            row["title"] = (title or row.get("title") or "")[:180]
            row["status"] = status
            row["statut"] = "open"
            if texer_url:
                row["texer_url"] = texer_url
            if codeur_url:
                row["codeur_url"] = codeur_url
            if error or status == "error":
                row["error"] = format_error_message(
                    error,
                    fallback="Échec de la génération pitch Texer",
                )
            elif status == "soft" and not row.get("error"):
                row["error"] = format_error_message(
                    error,
                    fallback=(
                        "Signal IT sans lien Codeur/Texer — "
                        "rien à ouvrir dans le Suivi SINDIA"
                    ),
                )
            row["updated_at"] = _now_iso()
            if ref:
                row["ref"] = ref
            state["codeur_suivi"] = rows[-100:]
            _save_state(state)
            return row

    err_text = ""
    if error or status == "error":
        err_text = format_error_message(
            error,
            fallback="Échec de la génération pitch Texer",
        )
    elif status == "soft":
        err_text = format_error_message(
            error,
            fallback=(
                "Signal IT sans lien Codeur/Texer — "
                "rien à ouvrir dans le Suivi SINDIA"
            ),
        )

    entry = {
        "id": str(uuid.uuid4()),
        "title": (title or "Codeur")[:180],
        "status": status,
        "statut": "open",
        "texer_url": texer_url or "",
        "codeur_url": codeur_url or "",
        "opportunity_id": oid,
        "ref": ref,
        "error": err_text,
        "at": _now_iso(),
        "updated_at": _now_iso(),
    }
    rows.append(entry)
    state["codeur_suivi"] = rows[-100:]
    _save_state(state)
    return entry


def list_codeur_suivi(
    *,
    include_closed: bool = False,
    limit: int = 40,
) -> dict[str, Any]:
    from perception.channels import _load_state

    state = _load_state()
    rows = list(state.get("codeur_suivi") or [])
    if not include_closed:
        rows = [r for r in rows if r.get("statut") != "closed"]
    rows = list(reversed(rows))[: max(1, min(limit, 100))]
    return {"ok": True, "data": rows, "count": len(rows)}


def close_codeur_suivi(
    item_id: str,
    *,
    reason: str = "done",
) -> dict[str, Any]:
    """Ferme une entrée suivi. reason: done | no_reply."""
    from perception.channels import _load_state, _save_state

    why = (reason or "done").strip().casefold()
    if why not in {"done", "no_reply"}:
        why = "done"
    state = _load_state()
    rows = list(state.get("codeur_suivi") or [])
    found = None
    for row in rows:
        if str(row.get("id")) == str(item_id):
            row["statut"] = "closed"
            row["closed_reason"] = why
            row["updated_at"] = _now_iso()
            found = row
            break
    if not found:
        return {"ok": False, "error": "introuvable"}
    state["codeur_suivi"] = rows
    _save_state(state)
    return {"ok": True, "data": found, "closed_reason": why}


def _plan_reply(texer_url: str, title: str) -> None:
    try:
        from tools.notify import ensure_world_plan

        goal = f"Répondre pitch Codeur (Texer) : {title[:80]} — {texer_url}"
        ensure_world_plan(DEFAULT_USER_ID, goal=goal)
    except Exception:
        pass


def _clean_offer_title(text: str) -> str:
    title_hint = (text or "").split("\n")[0][:200]
    title_hint = re.sub(r"<https?://[^>]+>", "", title_hint)
    m_title = re.search(
        r"(?i)offre\s+codeur\s*[—\-–:]\s*(.+?)(?:\s+Budget\s*:|\s+Codeur\s*:|\s+Texer\s*:|$)",
        title_hint,
    )
    if m_title:
        title_hint = m_title.group(1).strip()
    else:
        title_hint = re.sub(r"(?i)\s*(Codeur|Texer)\s*:\s*", " ", title_hint)
        title_hint = re.sub(r"\s+", " ", title_hint).strip(" —-\t")
    return title_hint[:160]


def process_slack_text(text: str, *, ref: str | None = None) -> dict[str, Any]:
    """Filtre IT → crée une entrée Suivi SINDIA (pas d'opportunité Texer)."""
    if not ACTIVE:
        return {"ok": True, "skipped": True, "reason": "SLACK_CODEUR_PIPELINE off"}

    text = (text or "").strip()
    report: dict[str, Any] = {"ok": True, "ref": ref, "text": text[:160]}

    if not is_it_dev_message(text):
        report["skipped"] = True
        report["reason"] = "hors IT/dev"
        return report

    oid = extract_texer_opportunity_id(text)
    texer_from_msg = extract_texer_opportunity_url(text)
    codeur = extract_codeur_project(text)
    title_hint = _clean_offer_title(text)
    codeur_url = (codeur or {}).get("url") or ""

    if not codeur and not oid and not texer_from_msg:
        soft_msg = (
            "Signal IT Slack sans lien Codeur/Texer — rien à suivre dans SINDIA"
        )
        report["skipped"] = True
        report["reason"] = soft_msg
        soft = _record_suivi(
            title=title_hint or "IT Slack sans lien",
            status="soft",
            ref=ref,
            error=soft_msg,
        )
        report["suivi_id"] = soft.get("id")
        # Pas de toast soft : trop bruyant ; visible dans Suivi seulement
        report["notified"] = False
        return report

    link = ""
    if oid:
        link = texer_opportunity_url(str(oid), preferred=texer_from_msg)
    elif texer_from_msg:
        link = texer_from_msg
    report["texer_url"] = link or None
    report["opportunity_id"] = oid
    report["codeur_url"] = codeur_url or None

    # Optionnel : pitch MCP seulement si l'opp existe déjà (jamais create)
    gen_ok = False
    if GENERATE_PITCH and oid:
        gen = _generate_pitch(str(oid))
        report["generate"] = {k: v for k, v in gen.items() if k != "raw"}
        gen_ok = bool(gen.get("ok"))
        if not gen_ok:
            report["pitch_error"] = format_error_message(
                gen.get("error"),
                fallback="Échec génération pitch (opp déjà sur Texer)",
            )

    status = "ready" if (link or codeur_url) else "soft"
    if GENERATE_PITCH and oid and not gen_ok:
        status = "error" if not (link or codeur_url) else "ready"

    entry = _record_suivi(
        title=title_hint
        or f"Codeur #{(codeur or {}).get('source_id') or oid or '?'}",
        status=status if status != "error" else "ready",
        texer_url=link or None,
        codeur_url=codeur_url or None,
        opportunity_id=str(oid) if oid else None,
        ref=ref,
        error=report.get("pitch_error") if GENERATE_PITCH and oid and not gen_ok else None,
    )
    report["suivi_id"] = entry.get("id")
    report["sindia_only"] = True

    body_bits = [f"Offre suivie dans SINDIA : {title_hint or 'Codeur'}"]
    if link:
        body_bits.append(link)
    if codeur_url:
        body_bits.append(f"Codeur : {codeur_url}")
    if GENERATE_PITCH and oid and gen_ok:
        body_bits.insert(0, "Pitch Texer généré.")
        _plan_reply(link or texer_opportunity_url(str(oid)), title_hint)
    _notify(
        "Codeur · suivi SINDIA" if not (GENERATE_PITCH and gen_ok) else "Codeur · pitch généré",
        "\n".join(body_bits)[:480],
        ref=link or codeur_url or None,
    )
    report["notified"] = True
    return report


def process_slack_batch(messages: list[dict[str, Any]]) -> dict[str, Any]:
    """Batch de nouveaux messages Slack {text, channel, ts}."""
    if not ACTIVE:
        return {"ok": True, "skipped": True, "processed": 0}

    from perception.channels import _load_state, _save_state

    seen = set((_load_state().get("codeur_pipeline_seen") or []))
    results: list[dict] = []
    for m in messages or []:
        text = (m.get("text") or "").strip()
        ref = str(m.get("ref") or f"{m.get('channel')}:{m.get('ts')}")
        if not text or ref in seen:
            continue
        # Ne pas court-circuiter le filtre IT juste parce qu'il y a une URL Codeur
        if not is_it_dev_message(text):
            seen.add(ref)
            continue
        # process_slack_text écrit codeur_suivi / alerts via _save_state
        out = process_slack_text(text, ref=ref)
        seen.add(ref)
        results.append(out)

    # Recharger : ne pas écraser codeur_suivi / alerts avec un state périmé
    state = _load_state()
    state["codeur_pipeline_seen"] = list(seen)[-400:]
    _save_state(state)
    return {
        "ok": True,
        "processed": len(results),
        "results": results,
        "it_hits": sum(1 for r in results if not r.get("skipped")),
    }
