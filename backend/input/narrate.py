"""Reformulation des résultats tools.

Deux voies :
- tools « données » (listes, ajouts, erreurs) → narration 100 % déterministe
  (template généré en code : aucune invention possible, zéro latence LLM) ;
- le reste → LLM (qwen2.5:7b), dont la sortie passe un VÉRIFICATEUR en code pur
  qui compare les chiffres cités au JSON du résultat (le 2e agent sans GPU).
"""

from __future__ import annotations

import json
import re
from typing import Any

from input.models import client_for
from input.persona import PERSONA_PROMPT

NARRATE_SYSTEM = """
Tu es la voix de S.I.N.D.I.A, l'IA embarquée de l'utilisateur.
Style « IA de bord » (esprit JARVIS/FRIDAY) : bref, sec, factuel.
Interdit : bonjour, merci, de rien, voilà, « J'ai trouvé », formules de politesse,
jargon technique, symboles ∈ ⊆, noms d'intents/tools, listes à puces robotiques.
Va droit au fait : l'information d'abord, 1 à 2 phrases courtes, pas d'introduction.
Tu t'appuies UNIQUEMENT sur le JSON « résultat outil » fourni. N'invente aucun fait :
seuls les chiffres, titres et dates présents dans le JSON sont autorisés.
Si le résultat est vide ou en échec, dis-le simplement et clairement.
"""


def _sanitize(result: dict[str, Any]) -> dict[str, Any]:
    """Retire les replies préfabriquées avant narration."""
    out = {k: v for k, v in result.items() if k not in {"reply", "message"}}
    # Cap générique : une liste trop longue déborde la fenêtre du modèle de
    # narration (le graphe dérivé peut faire des centaines d'entrées).
    for k, v in list(out.items()):
        if isinstance(v, list) and len(v) > 40:
            out[k] = v[:25] + [{"…": f"{len(v) - 25} entrées omises"}]
    # Limite la taille pour le prompt
    data = out.get("data")
    if isinstance(data, list):
        slim = []
        for row in data[:8]:
            if isinstance(row, dict):
                slim.append(
                    {
                        k: row[k]
                        for k in (
                            "content", "tags", "score", "child", "parent",
                            "element", "set_name", "belongs", "op", "result",
                            "left", "right", "name", "domain", "codomain",
                            "rel_name", "left_el", "right_el",
                            "title", "url", "snippet", "query", "text",
                            "summary", "start", "end", "location", "link",
                            "to", "subject", "body", "from", "date", "id",
                            "path", "name", "kind", "size", "mtime",
                            "chars", "bytes", "append", "truncated",
                            "condition", "conclusion", "exception", "via_rules",
                        )
                        if k in row and row[k] is not None
                    }
                )
            else:
                slim.append(row)
        out["data"] = slim
    return out


def _template_reply(task: str, result: dict[str, Any]) -> str | None:
    """Narration exacte générée en code pour les tools de données.

    Retourne None quand le tool n'a pas de template (→ voie LLM vérifiée).
    """
    data = result.get("data") or []
    count = int(result.get("count", len(data)) or 0)
    n = 5
    more = f" et {count - n} autres" if count > n else ""

    if task == "drive_list":
        if not data:
            return "Drive : aucun fichier pour cette recherche."
        names = ", ".join(r.get("name") or "sans nom" for r in data[:n])
        return f"Drive : {count} fichier{'s' if count > 1 else ''} — {names}{more}."
    if task == "sheets_read":
        title = result.get("title") or "feuille"
        if not data:
            return f"Feuille « {title} » : aucune ligne sur la plage demandée."
        head = data[0].get("values") or []
        head_txt = ", ".join(str(v) for v in head[:6])[:150]
        return f"Feuille « {title} » : {count} lignes. Colonnes : {head_txt}."
    if task == "sheets_append":
        rows = result.get("updated_rows", 0)
        cells = result.get("updated_cells", 0)
        if rows == 1:
            return f"Feuille mise à jour — 1 ligne, {cells} cellules."
        return f"Feuille mise à jour — {rows} lignes, {cells} cellules."
    if task == "agenda_list":
        if not data:
            return "Agenda vide sur cette période."
        items = []
        for r in data[:n]:
            debut = str(r.get("start") or "").replace("T", " ")[:16]
            items.append(f"{r.get('summary', '(sans titre)')} — {debut}")
        return f"Agenda : {count} événement{'s' if count > 1 else ''}. " + "; ".join(items) + "."
    if task == "mail_list":
        if not data:
            return "Aucun mail pour cette recherche."
        items = [
            f"« {(r.get('title') or '(sans objet)')[:60]} » de {r.get('from') or '?'}"
            for r in data[:n]
        ]
        return f"{count} mail{'s' if count > 1 else ''} : " + "; ".join(items) + "."
    if task == "list_files":
        if not data:
            return "Dossier vide."
        names = ", ".join(r.get("name") or "" for r in data[:n])
        return f"{count} élément{'s' if count > 1 else ''} : {names}{more}."
    if task == "list_documents":
        if not data:
            return "Aucun document enregistré."
        names = ", ".join(
            (r.get("title") or r.get("filename") or "sans titre")[:60] for r in data[:n]
        )
        return f"{count} document{'s' if count > 1 else ''} : {names}{more}."
    if task == "mcp_list":
        if not data:
            return "Aucun serveur MCP opérationnel."
        items = []
        for r in data[:n]:
            tools = r.get("tools") or []
            tool_names = ", ".join(t.get("name") or t if isinstance(t, dict) else str(t) for t in tools[:6])
            items.append(f"{r.get('server') or '?'} ({tool_names})")
        return f"{count} serveur{'s' if count > 1 else ''} MCP : " + "; ".join(items) + "."
    if task == "system_stats":
        if not result.get("ok"):
            return "Échec : mesures système indisponibles."
        return (
            f"Machine — CPU {result.get('cpu_pct')} %, RAM {result.get('ram_pct')} % "
            f"({result.get('ram_used_gib')}/{result.get('ram_total_gib')} Gio), "
            f"disque {result.get('disk_pct')} %, charge(5 min) {result.get('load5')}."
        )
    return None


_NUMBER_RE = re.compile(r"\d+(?:[ ,]\d{3})*(?:\.\d+)?")

# Tools dont la sortie « données » est narrée sans LLM (templates exacts)
TEMPLATE_TOOLS = {
    "drive_list",
    "sheets_read",
    "sheets_append",
    "agenda_list",
    "mail_list",
    "list_files",
    "list_documents",
    "mcp_list",
    "system_stats",
}


def _allowed_numbers(result: dict[str, Any]) -> set[str]:
    """Tous les nombres « prouvés » : ceux du JSON + count + taille des données."""
    allowed = {m.group(0).strip() for m in _NUMBER_RE.finditer(json.dumps(result, default=str))}
    blob = result.get("data")
    if isinstance(blob, list):
        allowed.add(str(len(blob)))
    if result.get("count") is not None:
        allowed.add(str(int(result["count"])))
    return allowed


def _fact_fallback(task: str | None, result: dict[str, Any]) -> str:
    """Repli déterministe quand la narration LLM a cité un chiffre inventé."""
    t = _template_reply(task or "", result) if task in TEMPLATE_TOOLS else None
    if t:
        return t
    data = result.get("data") or []
    count = int(result.get("count", len(data)) or 0)
    if count:
        return f"{count} résultat{'s' if count > 1 else ''}. Le détail est dans le panneau des résultats."
    return "Synthèse non fiable — consulte le résultat brut."


def _verify_facts(narration: str, task: str | None, result: dict[str, Any]) -> str:
    """Vérificateur en code pur (le « 2e agent » sans GPU).

    Compare chaque nombre cité par la narration au JSON du résultat.
    Fidèle → narration conservée ; un seul chiffre inventé → repli déterministe.
    """
    allowed = _allowed_numbers(result)
    for m in _NUMBER_RE.finditer(narration or ""):
        num = m.group(0).strip()
        norm = num.replace(" ", "").replace(",", "")
        if num not in allowed and norm not in allowed:
            return _fact_fallback(task, result)
    return narration


def narrate(
    user_message: str,
    *,
    task: str | None,
    result: dict[str, Any],
) -> str:
    # Échec tool : phrase déterministe (l'erreur vient du code, pas du LLM)
    if not result.get("ok"):
        err = str(result.get("error") or "cause inconnue")
        return f"Échec : {err}"

    # Tools de données : narration template, déterministe
    if task in TEMPLATE_TOOLS:
        t = _template_reply(task, result)
        if t is not None:
            return t

    client, model = client_for("chitchat")
    payload = {
        "outil": task,
        "ok": bool(result.get("ok")),
        "données": _sanitize(result),
    }
    try:
        r = client.chat.completions.create(
            model=model,
            temperature=0.2,
            messages=[
                {"role": "system", "content": PERSONA_PROMPT},
                {"role": "system", "content": NARRATE_SYSTEM},
                {
                    "role": "system",
                    "content": "Résultat outil (JSON) :\n"
                    + json.dumps(payload, ensure_ascii=False, default=str),
                },
                {"role": "user", "content": user_message},
            ],
        )
        text = (r.choices[0].message.content or "").strip() or "…"
        if task is None:
            return text
        return _verify_facts(text, task, result)
    except Exception as e:
        # Dernier recours minimal (pas une phrase marketing)
        return str(result.get("error") or e)
