"""Analyse + réponse pour une offre Codeur.com (chat SINDIA).

Pipeline :
  1) détecte l'URL /projects/{id}
  2) résout / crée l'opportunité Texer (MCP)
  3) résumé + analyse multi-critères Texer
  4) brouillon : graphe local (prioritaire) puis fallback pitch Texer

Aucun envoi auto sur Codeur.
"""

from __future__ import annotations

import re
from typing import Any

from world.slack_codeur import (
    extract_codeur_project,
    texer_opportunity_url,
    _ensure_from_codeur,
    _generate_pitch,
    _mcp,
    _parse_structured,
    _clean_offer_title,
    TJM,
)

# Consigne explicite OU message quasi-réduit à l'URL Codeur
_CODEUR_ACT_RE = re.compile(
    r"(?i)(?:"
    r"analy|"
    r"[ée]cri|"
    r"r[ée]dig|"
    r"r[ée]pond|"
    r"g[eé]n[eè]r|"
    r"pitch|"
    r"traite|"
    r"candidat|"
    r"que\s+(?:en\s+)?penses?[- ]tu|"
    r"verdict|"
    r"go\s*/\s*no[_ -]?go|"
    r"offre\s+codeur"
    r")"
)
_CODEUR_URL_ONLY = re.compile(
    r"https?://(?:www\.)?codeur\.com/projects/\d+[^\s\]>)\"']*",
    re.I,
)


def wants_codeur_offer(message: str) -> bool:
    """True si le message demande d'analyser / répondre à une offre Codeur."""
    msg = message or ""
    meta = extract_codeur_project(msg)
    if not meta:
        return False
    if _CODEUR_ACT_RE.search(msg):
        return True
    # Collage d'URL quasi seul
    stripped = _CODEUR_URL_ONLY.sub(" ", msg)
    stripped = re.sub(r"\s+", " ", stripped).strip(" \t\n-–—:.,;")
    return len(stripped) < 48


def _as_dict(data: Any) -> dict[str, Any]:
    if isinstance(data, dict):
        # souvent { data: {…} }
        inner = data.get("data")
        if isinstance(inner, dict) and (
            inner.get("id") or inner.get("title") or inner.get("description")
        ):
            return inner
        return data
    return {}


def _opp_body(opp: dict[str, Any]) -> str:
    parts: list[str] = []
    for key in (
        "title",
        "summary",
        "description",
        "notes",
        "budget",
        "technologies",
        "categories",
        "tags",
    ):
        val = opp.get(key)
        if val is None or val == "":
            continue
        if isinstance(val, (list, tuple)):
            val = ", ".join(str(x) for x in val if x)
        parts.append(f"{key}: {val}")
    url = opp.get("url") or ""
    if url:
        parts.append(f"url: {url}")
    return "\n".join(parts).strip()


def _slug_offer_text(url: str, source_id: str = "") -> str:
    """Titre lisible depuis le slug Codeur (fallback si page/Texer injoignables)."""
    path = (url or "").split("/projects/", 1)[-1]
    path = re.sub(r"[?#].*$", "", path)
    path = re.sub(rf"^{re.escape(source_id)}-?", "", path) if source_id else re.sub(
        r"^\d+-?", "", path
    )
    title = path.replace("-", " ").replace("_", " ").strip()
    if not title:
        return f"Offre Codeur #{source_id}" if source_id else "Offre Codeur"
    return f"Offre Codeur : {title}\nurl: {url}".strip()


def fetch_codeur_offer_text(
    url: str,
    *,
    source_id: str = "",
    user_id: str = "moise",
) -> dict[str, Any]:
    """Tente de lire la page Codeur (read_page) ; sinon slug."""
    slug_body = _slug_offer_text(url, source_id)
    if not url:
        return {"ok": False, "body": slug_body, "via": "empty"}
    try:
        from tools.web_read import read_page

        out = read_page(user_id, url, max_chars=3500)
        if out.get("ok"):
            # API : data[0].text ou text
            text = ""
            data = out.get("data")
            if isinstance(data, list) and data:
                text = str((data[0] or {}).get("text") or "")
            text = (text or out.get("text") or out.get("content") or "").strip()
            title = (out.get("title") or "").strip()
            if not title and isinstance(data, list) and data:
                title = str((data[0] or {}).get("title") or "")
            if len(text) >= 80:
                body = f"{title}\n\n{text}" if title else text
                return {
                    "ok": True,
                    "body": body[:4000],
                    "via": "read_page",
                    "title": title,
                }
            return {
                "ok": False,
                "body": slug_body,
                "via": "slug",
                "error": "page trop courte",
            }
        return {
            "ok": False,
            "body": slug_body,
            "via": "slug",
            "error": str(out.get("error") or "read_page fail")[:160],
        }
    except Exception as exc:
        return {
            "ok": False,
            "body": slug_body,
            "via": "slug",
            "error": f"{type(exc).__name__}: {exc}"[:160],
        }


def _analysis_brief(analysis: dict[str, Any]) -> dict[str, Any]:
    """Extrait un résumé stable depuis opportunity_generate_analysis."""
    out: dict[str, Any] = {}
    if not analysis:
        return out
    for key in (
        "verdict",
        "commercialPath",
        "commercial_path",
        "deliveryMode",
        "delivery_mode",
        "score",
        "confidence",
    ):
        if analysis.get(key) is not None:
            out[key] = analysis.get(key)
    rubric = analysis.get("evaluationRubric") or analysis.get("evaluation_rubric")
    if isinstance(rubric, dict):
        if out.get("commercialPath") is None and rubric.get("commercialPath"):
            out["commercialPath"] = rubric.get("commercialPath")
        if out.get("verdict") is None:
            out["verdict"] = (
                rubric.get("verdict")
                or rubric.get("complexityDecision")
                or analysis.get("complexityDecision")
            )
        if out.get("deliveryMode") is None and rubric.get("deliveryMode"):
            out["deliveryMode"] = rubric.get("deliveryMode")
        conf = rubric.get("confidence")
        if isinstance(conf, dict):
            out.setdefault("sdr_action", conf.get("action") or conf.get("Action"))
            out.setdefault("sdr_summary", conf.get("summary") or conf.get("Summary"))
            out.setdefault(
                "sdr_reliability",
                conf.get("level") or conf.get("reliability") or conf.get("fiability"),
            )
        sdr = rubric.get("sdr") or rubric.get("confidenceSdr") or {}
        if isinstance(sdr, dict):
            out.setdefault("sdr_action", sdr.get("action") or sdr.get("Action"))
            out.setdefault("sdr_summary", sdr.get("summary") or sdr.get("Summary"))
            out.setdefault(
                "sdr_reliability", sdr.get("reliability") or sdr.get("fiability")
            )
        if rubric.get("summary"):
            out["rubric_summary"] = rubric.get("summary")
        zot = rubric.get("zotWeb") if isinstance(rubric.get("zotWeb"), dict) else {}
        if zot.get("formulaLabel"):
            out["zot_web"] = zot.get("formulaLabel")
    if analysis.get("summary"):
        out["summary"] = analysis.get("summary")
    reasons = analysis.get("reasons") or analysis.get("rationale")
    if reasons:
        out["reasons"] = reasons
    return out


def _format_analysis_block(
    brief: dict[str, Any],
    *,
    local_clf: dict[str, Any] | None = None,
    local_est: dict[str, Any] | None = None,
) -> str:
    lines: list[str] = ["— Analyse —"]
    verdict = (
        (brief.get("verdict") or (local_clf or {}).get("verdict") or "?").upper()
    )
    path = (
        brief.get("commercialPath")
        or brief.get("commercial_path")
        or (local_clf or {}).get("commercial_path")
        or "?"
    )
    lines.append(f"Verdict : {verdict} · parcours : {path}")
    if brief.get("sdr_action") or brief.get("sdr_reliability"):
        bits = [b for b in (brief.get("sdr_action"), brief.get("sdr_reliability")) if b]
        lines.append("SDR : " + " · ".join(str(b) for b in bits))
    summary = brief.get("sdr_summary") or brief.get("rubric_summary") or brief.get("summary")
    if summary:
        lines.append(str(summary).strip()[:500])
    if local_est:
        tjm = local_est.get("tjm_eur")
        pmin = local_est.get("price_min_eur")
        pmax = local_est.get("price_max_eur")
        model = local_est.get("model")
        if tjm or pmin or pmax:
            price = ""
            if pmin is not None and pmax is not None:
                price = f" · {pmin}–{pmax} € HT"
            tjm_s = f"TJM {tjm} €/j" if tjm else ""
            lines.append(
                f"Estimation graphe ({model or '?'}): {tjm_s}{price}".strip(" ·")
            )
            if local_est.get("note"):
                lines.append(str(local_est["note"])[:240])
    return "\n".join(lines)


def _extract_pitch_text(raw: Any) -> str | None:
    """Cherche un corps de message dans la réponse MCP pitch / generate_response."""
    if raw is None:
        return None
    if isinstance(raw, str) and raw.strip():
        return raw.strip()
    if not isinstance(raw, dict):
        return None
    for key in (
        "response",
        "message",
        "pitch",
        "text",
        "content",
        "offerMessage",
        "initialResponse",
    ):
        val = raw.get(key)
        if isinstance(val, str) and val.strip():
            return val.strip()
        if isinstance(val, dict):
            nested = _extract_pitch_text(val)
            if nested:
                return nested
    data = raw.get("data")
    if isinstance(data, dict):
        nested = _extract_pitch_text(data)
        if nested:
            return nested
    if isinstance(data, list):
        for item in data:
            nested = _extract_pitch_text(item)
            if nested:
                return nested
    results = raw.get("results") or raw.get("items")
    if isinstance(results, list):
        for item in results:
            nested = _extract_pitch_text(item)
            if nested:
                return nested
    structured = raw.get("structured")
    if structured is not None and structured is not raw:
        return _extract_pitch_text(structured)
    return None


def _resolve_opportunity(message: str) -> dict[str, Any]:
    meta = extract_codeur_project(message) or {}
    source_id = meta.get("source_id") or ""
    url = meta.get("url") or ""
    title = _clean_offer_title(message) or f"Codeur #{source_id}"
    ensured = _ensure_from_codeur(url, source_id, title)
    if not ensured.get("ok"):
        return {"ok": False, "error": ensured.get("error") or "opportunité introuvable", "raw": ensured}
    opp = ensured.get("opportunity") or {}
    oid = str(opp.get("id") or "")
    if not oid:
        return {"ok": False, "error": "id opportunité manquant", "raw": ensured}
    return {
        "ok": True,
        "opportunity_id": oid,
        "opportunity": opp,
        "url": url,
        "source_id": source_id,
        "created": bool(ensured.get("created")),
        "title": opp.get("title") or title,
    }


def _refresh_opportunity(opportunity_id: str) -> dict[str, Any]:
    got = _mcp("opportunity_get", {"opportunityId": opportunity_id})
    data = _as_dict(_parse_structured(got) or {})
    if not data and isinstance(got.get("structured"), dict):
        data = _as_dict(got["structured"])
    return data


def analyze_and_reply_codeur(
    message: str,
    *,
    user_id: str = "moise",
) -> dict[str, Any] | None:
    """Analyse une offre Codeur + génère un brouillon de réponse. None si hors scope."""
    msg = message or ""
    if not wants_codeur_offer(msg):
        return None

    meta = extract_codeur_project(msg) or {}
    url = meta.get("url") or ""
    source_id = meta.get("source_id") or ""

    # 1) Contenu offre : page Codeur (ou slug) — ne dépend PAS de Texer
    fetched = fetch_codeur_offer_text(url, source_id=source_id, user_id=user_id)
    body = (fetched.get("body") or "").strip()

    # 2) Texer optionnel (analyse) — ne bloque pas la rédaction
    resolved = _resolve_opportunity(msg)
    texer_unreachable = not resolved.get("ok")
    oid = str(resolved.get("opportunity_id") or "") if not texer_unreachable else ""
    texer_link = texer_opportunity_url(oid) if oid else ""

    brief: dict[str, Any] = {}
    summary_ok = False
    analysis_ok = False
    opp: dict[str, Any] = {}
    if not texer_unreachable and oid:
        summary_out = _mcp("opportunity_generate_summary", {"opportunityId": oid})
        analysis_out = _mcp("opportunity_generate_analysis", {"opportunityId": oid})
        summary_ok = bool(summary_out.get("ok"))
        analysis_ok = bool(analysis_out.get("ok"))
        analysis_data = _as_dict(_parse_structured(analysis_out) or {})
        brief = _analysis_brief(analysis_data)
        opp = _refresh_opportunity(oid) or dict(resolved.get("opportunity") or {})
        # Enrichir le brief avec la rubrique déjà stockée côté Texer
        if isinstance(opp.get("evaluationRubric"), dict) or opp.get("summary"):
            from_opp = _analysis_brief(
                {
                    **opp,
                    "verdict": opp.get("complexityDecision"),
                    "summary": opp.get("summary"),
                }
            )
            brief = {**from_opp, **{k: v for k, v in brief.items() if v is not None}}
        texer_body = _opp_body(opp)
        # Préférer le corps Texer s'il est plus riche
        if len(texer_body) > len(body) + 40:
            body = texer_body

    # Toujours fusionner le texte collé (hors URL / consigne) pour le LLM
    leftover = _CODEUR_URL_ONLY.sub(" ", msg).strip()
    leftover = re.sub(
        r"(?i)\b(?:analy\w*|g[eé]n[eè]re\w*|écris\w*|r[ée]dig\w*|r[ée]pond\w*|"
        r"en\s+tant\s+que\b.*|moins\s+de\s+\d+\s*caract[^\n]*|"
        r"pas\s+besoin[^\n]*)\b",
        " ",
        leftover,
    )
    leftover = re.sub(r"\s+", " ", leftover).strip(" \t\n-–—:.,;")
    if leftover and leftover.casefold() not in (body or "").casefold():
        body = f"{body}\n\n{leftover}".strip() if body else leftover
    if not body:
        body = msg

    # Brouillon ancré graphe (prioritaire)
    draft: str | None = None
    local_meta: dict[str, Any] = {}
    try:
        from world.offer_reply import compose_offer_reply
        from world.persona_graph import resolve_writing_person

        person = resolve_writing_person(msg, default="moise")
        # synthetic write-instruction pour déclencher compose_offer_reply
        person_hint = {
            "moise": "moise",
            "jean_sebastien_techer": "techer jean sébastien",
        }.get(person, "moise")
        # Garde les contraintes user (max caractères, pas d'exemple, persona)
        constraints = []
        if re.search(r"(?i)moins\s+de\s+\d+\s*caract|max(?:imum)?\s*\d+\s*caract", msg):
            m = re.search(r"(?i)(?:moins\s+de|max(?:imum)?)\s*(\d+)\s*caract", msg)
            if m:
                constraints.append(f"moins de {m.group(1)} caractères")
        if re.search(r"(?i)pas\s+(?:besoin|la\s+peine).{0,20}exemple|sans\s+exemple", msg):
            constraints.append("pas besoin de mettre d'exemple")
        extra = (", " + ", ".join(constraints)) if constraints else ""
        synthetic = (
            f"{body}\n\nCodeur: {url}\n"
            f"génère une réponse pour cette offre en tant que {person_hint}"
            f"{extra}"
        )
        composed = compose_offer_reply(synthetic, user_id=user_id)
        if composed:
            local_meta = {
                "classification": composed.get("classification"),
                "estimate": composed.get("estimate"),
                "person": composed.get("person"),
                "matches": composed.get("matches"),
                "graph_grounded": composed.get("graph_grounded"),
                "source_compose": composed.get("source"),
                "compose_ok": composed.get("ok"),
            }
            if composed.get("ok") and composed.get("reply"):
                draft = composed["reply"]
            elif composed.get("error"):
                local_meta["compose_error"] = str(composed.get("error"))[:200]
    except Exception as exc:
        local_meta["compose_error"] = f"{type(exc).__name__}: {exc}"[:200]

    # Texer = analyse / corps d'offre seulement.
    # Le brouillon est généré localement (compose_offer_reply) ;
    # pitch Texer uniquement si la rédaction locale a échoué.
    pitch_meta: dict[str, Any] = {}
    if not draft and oid:
        # 1) Réponse déjà stockée côté Texer
        texer_ready = _extract_pitch_text(opp) if opp else None
        if texer_ready:
            draft = texer_ready.strip()
            local_meta["source_compose"] = "texer_response_fallback"
        else:
            # 2) Génération pitch / response Texer
            gen = _generate_pitch(oid)
            pitch_meta["generate"] = {k: v for k, v in gen.items() if k != "raw"}
            draft = _extract_pitch_text(gen.get("raw")) if gen.get("ok") else None
            if not draft:
                resp = _mcp(
                    "opportunity_generate_response",
                    {"opportunityId": oid, "useOfferInResponse": False},
                )
                pitch_meta["generate_response"] = {
                    "ok": bool(resp.get("ok")),
                    "error": resp.get("error"),
                }
                draft = _extract_pitch_text(resp) or _extract_pitch_text(
                    _parse_structured(resp)
                )
            if draft:
                local_meta["source_compose"] = "texer_pitch_fallback"

    analysis_block = _format_analysis_block(
        brief,
        local_clf=local_meta.get("classification"),
        local_est=local_meta.get("estimate"),
    )
    if fetched.get("via") == "slug" or (
        not fetched.get("ok") and fetched.get("error")
    ):
        err = str(fetched.get("error") or "page Codeur inaccessible")[:120]
        analysis_block += (
            f"\n(Page Codeur non lue — {err} ; contenu via Texer/slug)"
        )
    if texer_unreachable:
        analysis_block += (
            "\n(Texer injoignable — analyse locale graphe uniquement)"
        )

    if not draft:
        # Fallback déterministe local (même sans Texer / LLM)
        try:
            from world.offer_reply import (
                _fallback_client_reply,
                gather_offer_evidence,
            )

            ev = gather_offer_evidence(
                f"{body}\n\ngénère une réponse en tant que "
                f"{'techer jean sébastien' if 'techer' in msg.casefold() else 'moise'}",
                user_id=user_id,
            )
            hint_offer = ""
            if url:
                m = re.search(r"/projects/\d+-([^\s?#]+)", url, re.I)
                if m:
                    hint_offer = m.group(1).replace("-", " ")
            draft = _fallback_client_reply(
                ev.get("profile") or {},
                ev.get("estimate") or {},
                offer_hint=hint_offer or (fetched.get("title") or ""),
            )
            local_meta["fallback_deterministic"] = True
            local_meta["classification"] = ev.get("classification")
            local_meta["estimate"] = ev.get("estimate")
            local_meta["person"] = ev.get("person")
            max_m = re.search(r"(?i)(?:moins\s+de|max)\s*(\d+)\s*caract", msg)
            if max_m:
                lim = max(200, min(int(max_m.group(1)), 4000))
                if len(draft) > lim:
                    draft = draft[: lim - 1].rstrip() + "…"
        except Exception as exc:
            local_meta["fallback_error"] = f"{type(exc).__name__}: {exc}"[:160]

    if not draft:
        return {
            "ok": False,
            "reply": (
                f"{analysis_block}\n\n"
                "Impossible de générer le brouillon. "
                "Colle le texte de l'annonce avec le lien, ou réessaie."
            ),
            "source": "codeur_offer",
            "opportunity_id": oid or None,
            "codeur_url": url or None,
            "texer_url": texer_link or None,
            "analysis": brief,
            "local": local_meta,
            "pitch": pitch_meta,
            "fetch": {"via": fetched.get("via"), "ok": fetched.get("ok")},
            "summary_ok": summary_ok,
            "analysis_ok": analysis_ok,
        }

    footer = [f"Codeur : {url}"] if url else []
    if texer_link:
        footer.append(f"Texer : {texer_link}")
    reply = (
        f"{analysis_block}\n\n"
        f"— Brouillon réponse (à coller sur Codeur) —\n\n"
        f"{draft.strip()}"
    )
    if footer:
        reply += "\n\n" + "\n".join(footer)
    return {
        "ok": True,
        "reply": reply,
        "source": "codeur_offer",
        "graph_grounded": bool(local_meta.get("graph_grounded")),
        "opportunity_id": oid or None,
        "codeur_url": url or None,
        "texer_url": texer_link or None,
        "analysis": brief,
        "local": local_meta,
        "pitch": pitch_meta,
        "draft": draft.strip(),
        "tjm": TJM,
        "summary_ok": summary_ok,
        "analysis_ok": analysis_ok,
        "texer_unreachable": texer_unreachable,
    }
