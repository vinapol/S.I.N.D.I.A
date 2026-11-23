"""Reformulation des résultats tools.

Trois voies :
- tools « données » (listes, ajouts, erreurs) → narration 100 % déterministe
  (template généré en code : aucune invention possible, zéro latence LLM) ;
- tools d'assertion (assert_*, create_memory) → confirmation template, sans
  LLM : le prior du modèle ne doit jamais corriger une croyance utilisateur ;
- le reste → LLM (qwen2.5:7b), dont la sortie passe un VÉRIFICATEUR en code pur
  qui compare les chiffres cités au JSON du résultat (le 2e agent sans GPU).
"""

from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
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


def _template_reply(task: str, result: dict[str, Any], question: str | None = None) -> str | None:
    """Narration exacte générée en code pour les tools de données.

    Retourne None quand le tool n'a pas de template (→ voie LLM vérifiée).
    """
    data = result.get("data") or []
    count = int(result.get("count", len(data)) or 0)
    n = 5
    more = f" et {count - n} autres" if count > n else ""

    if task == "deduce_pair":
        left = result.get("left_el") or "?"
        right = result.get("right_el") or "?"
        # norm_symbol avale le "s" final → « situe_dan » ; verbe français en face
        rel = result.get("rel_name") or "?"
        if result.get("belongs"):
            verbe = (
                "se trouve dans" if rel == "situe_dan" else f"est en relation « {rel} » avec"
            )
            return f"Oui — {left} {verbe} {right}."
        if result.get("negated"):
            if rel == "situe_dan":
                return f"Non — {left} ne se trouve pas dans {right}."
            return f"Non — {left} n'est pas en relation « {rel} » avec {right}."
        if rel == "situe_dan":
            return f"Je ne peux pas déduire de localisation de {left} vers {right}."
        return f"Je ne peux pas déduire de relation « {rel} » entre {left} et {right}."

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
    if task == "recall_memory":
        return _recall_reply(question, result)
    if task == "resolve_conflict":
        corrige = str(result.get("enregistre") or "").strip()
        if corrige:
            return f"Enregistré : « {corrige} »."  # correction sans conflit
        gagnant = str(result.get("gagnant") or "").strip()
        retire = [str(r).strip() for r in (result.get("retire") or []) if str(r).strip()]
        base = f"Tranché — « {gagnant} » reste en mémoire"
        if retire:
            virgules = " ; ".join(f"« {x} »" for x in retire)
            base += f", {virgules} rétracté{'s' if len(retire) > 1 else ''}"
        return base + "."
    if task == "journal_causal":
        d = result.get("data") or {}
        if not isinstance(d, dict):
            return None
        regles = d.get("regles") or []
        preds = d.get("predictions") or []
        actions = d.get("actions") or []
        if not regles and not preds and not actions:
            return (
                "Journal causal vide : aucune règle, prédiction ni action "
                "en attente."
            )
        parts = []
        for r in regles[:5]:
            cond = f"{r.get('metrique')} {r.get('op')} {r.get('seuil')}"
            if r.get("action_kind") == "predire":
                act = f"prédire « {r.get('prediction')} »"
            elif r.get("action_kind") == "tool":
                act = f"lancer l'outil {r.get('tool_name')}"
            else:
                act = f"événement « {r.get('evenement')} »"
            etat = "active" if r.get("active") else "inactive"
            parts.append(
                f"si {cond} → {act} ({etat}, confiance {r.get('confiance')})"
            )
        for p in preds[:3]:
            verdict = str(p.get("verdict") or "en attente de vérification")
            parts.append(f"prédiction « {p.get('contenu')} » — {verdict}")
        if actions:
            n_act = len(actions)
            parts.append(
                f"{n_act} action{'s' if n_act > 1 else ''} en attente d'approbation"
            )
        return "Chaîne causale : " + "; ".join(parts) + "."
    return None


_OP_FR = {
    "union": "la réunion de",
    "intersection": "l'intersection de",
    "difference": "la différence entre",
    "product": "le produit de",
}


def _assert_reply(task: str, result: dict[str, Any]) -> str:
    """Narration déterministe des tools d'assertion.

    Une assertion est stockée par défaut dans le graphe d'utilisateur — jamais
    arbitée par le prior du LLM : c'est le conflit (Phase 2) qui tranche.
    """
    known = bool(result.get("already_known"))
    deja = "Je le savais déjà —" if known else "C'est noté —"

    if task == "assert_subset":
        base = f"{deja} {result.get('child')} est classé dans {result.get('parent')}."
    elif task == "assert_instance":
        base = f"{deja} {result.get('element')} fait partie de {result.get('set_name')}."
    elif task == "assert_set_op":
        op = _OP_FR.get(result.get("op"), result.get("op", "?"))
        base = f"{deja} {result.get('result')} est {op} {result.get('left')} et {result.get('right')}."
    elif task == "assert_relation":
        base = f"{deja} la relation {result.get('name')} va de {result.get('domain')} vers {result.get('codomain')}."
    elif task == "assert_pair":
        base = f"{deja} {result.get('left_el')} et {result.get('right_el')} sont liés par {result.get('rel_name')}."
    elif task == "assert_negative":
        kind = result.get("kind")
        base = (
            f"{deja} {result.get('left_el')} ne fait pas partie de {result.get('right_el')}."
            if kind == "not_instance"
            else f"{deja} {result.get('left_el')} n'est pas classé dans {result.get('right_el')}."
        )
    elif task == "assert_rule":
        if result.get("condition"):
            sauf = f", sauf {result['exception']}" if result.get("exception") else ""
            base = f"{deja} tout ce qui est {result.get('condition')} est {result.get('conclusion')}{sauf}."
        else:
            base = "Règle enregistrée — elle s'appliquera automatiquement."
    elif task == "assert_tool_trigger":
        base = f"{deja} quand on parle de {result.get('condition')}, j'utiliserai l'outil {result.get('tool_name')}."
    elif task == "create_memory":
        data = result.get("data") or {}
        content = str(data.get("content") or "").strip()
        base = f"C'est noté : « {content} »."
        if result.get("conflits"):
            base += " Il entre en conflit avec un fait antérieur — il est en attente de tranchage."
    else:
        return "C'est noté."
    return base


# Tools d'assertion : l'écriture est confirmée par template, jamais par le LLM
# (le prior du modèle corrige sinon l'utilisateur au lieu de stocker).
ASSERT_TOOLS = frozenset(
    {
        "assert_subset",
        "assert_instance",
        "assert_set_op",
        "assert_relation",
        "assert_pair",
        "assert_negative",
        "assert_rule",
        "assert_tool_trigger",
        "create_memory",
    }
)


_NUMBER_RE = re.compile(r"\d+(?:[ ,]\d{3})*(?:\.\d+)?")

# Plages temporelles FR pour la narration des observations (Phase 6).
# Ordre de match : « depuis X » d'abord, puis les ancrés (avant-hier > hier).
_PLAGE_PATTERNS: list[tuple[re.Pattern, str]] = [
    (
        re.compile(r"(?i)\bdepuis\s+(avant[- ]hier|hier|ce\s+matin|aujourd['’]hui)\b"),
        "depuis",
    ),
    (re.compile(r"(?i)\bavant[- ]hier\b"), "avant-hier"),
    (re.compile(r"(?i)\bce\s+matin\b"), "ce matin"),
    (re.compile(r"(?i)\baujourd['’]hui\b"), "aujourd'hui"),
    (re.compile(r"(?i)\bhier\b"), "hier"),
]


def _plage(question: str | None, now: datetime) -> tuple[datetime, datetime | None, str] | None:
    """Plage temporelle demandée par l'utilisateur → (début, fin, libellé).

    (début, None,…) = ouvert à droite (jusqu'à maintenant). None si aucune
    expression reconnue (« récemment » reste time-neutre).
    """
    if not question:
        return None
    jour0 = now.replace(hour=0, minute=0, second=0, microsecond=0)

    def _ancre(expr: str) -> tuple[datetime, datetime | None]:
        e = re.sub(r"(?i)^depuis\s+", "", expr)
        if e == "ce matin":
            # la matinée se termine à midi : passé midi, demandé « ce matin »
            # doit remonter les évènements matinaux, pas les derniers en cours
            fin = jour0 + timedelta(hours=12)
            return jour0, (fin if fin > now else None)
        if e == "hier":
            return jour0 - timedelta(days=1), jour0
        if e == "avant-hier":
            return jour0 - timedelta(days=2), jour0 - timedelta(days=1)
        return jour0, None  # aujourd'hui / depuis aujourd'hui

    for pattern, kind in _PLAGE_PATTERNS:
        m = pattern.search(question)
        if not m:
            continue
        if kind == "depuis":
            expr = f"depuis {m.group(1)}"
            debut, _ = _ancre(expr)
            return debut, None, expr
        if kind == "ce matin":
            # passé midi, « ce matin » = la matinée (fin borne à 12 h) ;
            # avant midi, la plage reste ouverte jusqu'à maintenant
            fin12 = jour0 + timedelta(hours=12)
            return jour0, (fin12 if now > fin12 else None), "ce matin"
        debut, fin = _ancre(kind)
        return debut, fin, kind
    return None


def _as_naive(v: Any) -> datetime | None:
    if isinstance(v, datetime):
        return v.replace(tzinfo=None) if v.tzinfo else v
    if isinstance(v, str):
        try:
            d = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        except ValueError:
            return None
        return d.replace(tzinfo=None) if d.tzinfo else d
    return None


def _fait_dt(row: dict) -> datetime | None:
    """Horodatage le plus frais d'un fait (updated_at > created_at)."""
    return (
        _as_naive(row.get("updated_at"))
        or _as_naive(row.get("created_at"))
        or _as_naive(row.get("valid_from"))
    )


def _rel_time(dt: datetime, now: datetime) -> str:
    """« il y a 10 min », « à 17h48 », « hier à 17h48 », « le 20/11 à 09h12 »."""
    minutes = int((now - dt).total_seconds() // 60)
    heure = dt.strftime("%Hh%M")
    if dt.date() == now.date():
        if minutes < 1:
            return "à l'instant"
        if minutes < 60:
            return f"il y a {minutes} min"
        return f"à {heure}"
    if dt.date() == (now - timedelta(days=1)).date():
        return f"hier à {heure}"
    return f"le {dt.strftime('%d/%m à %Hh%M')}"


def _recall_reply(question: str | None, result: dict[str, Any], now: datetime | None = None) -> str:
    """Narration déterministe du recall : horodatée, plage explicite (Phase 6).

    Quand l'utilisateur demande une plage (« ce matin », « hier »…), seuls les
    faits de la plage sont cités ; plage vide → dit-le, au lieu de répondre
    avec des faits hors plage. now None → temps propre (SINDIA_NOW substituable).
    """
    rows = [dict(r) for r in (result.get("data") or []) if isinstance(r, dict)]
    if now is None:
        from core.horloge import maintenant

        now = maintenant()
    plage = _plage(question, now)
    if plage is not None:
        debut, fin, label = plage
        rows = [
            r
            for r in rows
            if (
                (dt := _fait_dt(r)) is not None
                and dt >= debut
                and (fin is None or dt < fin)
            )
        ]
        if not rows:
            return f"Rien {label}."
    elif not rows:
        return "Mémoire vide : rien d'enregistré."
    rows.sort(key=lambda r: _fait_dt(r) or datetime.min, reverse=True)
    items = []
    for r in rows[:5]:
        dt = _fait_dt(r)
        moment = _rel_time(dt, now) if dt else "date inconnue"
        items.append(f"{r.get('content')} — {moment}")
    more = f" et {len(rows) - 5} autres" if len(rows) > 5 else ""
    return f"Mémoire ({len(rows)}) : " + "; ".join(items) + f"{more}."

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
    "resolve_conflict",
    "journal_causal",
    "recall_memory",
    "deduce_pair",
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


def _fact_fallback(task: str | None, result: dict[str, Any], question: str | None = None) -> str:
    """Repli déterministe quand la narration LLM a cité un chiffre inventé."""
    t = _template_reply(task or "", result, question) if task in TEMPLATE_TOOLS else None
    if t:
        return t
    data = result.get("data") or []
    count = int(result.get("count", len(data)) or 0)
    if count:
        return f"{count} résultat{'s' if count > 1 else ''}. Le détail est dans le panneau des résultats."
    return "Synthèse non fiable — consulte le résultat brut."


def _verify_facts(narration: str, task: str | None, result: dict[str, Any], question: str | None = None) -> str:
    """Vérificateur en code pur (le « 2e agent » sans GPU).

    Compare chaque nombre cité par la narration au JSON du résultat.
    Fidèle → narration conservée ; un seul chiffre inventé → repli déterministe.
    """
    allowed = _allowed_numbers(result)
    for m in _NUMBER_RE.finditer(narration or ""):
        num = m.group(0).strip()
        norm = num.replace(" ", "").replace(",", "")
        if num not in allowed and norm not in allowed:
            return _fact_fallback(task, result, question)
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
        t = _template_reply(task, result, user_message)
        if t is not None:
            return t

    # Tools d'assertion : confirmation template (jamais de voie LLM — le prior
    # du modèle « corrigerait » l'utilisateur au lieu de confirmer l'écriture)
    if task in ASSERT_TOOLS:
        return _assert_reply(task, result)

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
        return _verify_facts(text, task, result, user_message)
    except Exception as e:
        # Dernier recours minimal (pas une phrase marketing)
        return str(result.get("error") or e)
