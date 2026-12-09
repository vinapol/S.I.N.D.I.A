"""Phase 2 — conflits et révision de croyances (déterministe, sans LLM).

Une écriture qui contredit un fait vivant ne supprime rien : les deux faits
coexistent, flaggés `conflit`. Le « gagnant » à la lecture = plus récent ×
confiance de sa source. Trancher (`resolve_fact`) rétracte le perdant
(valid_until = maintenant) et abaisse la confiance de sa source (−0.05).
"""

from __future__ import annotations

import re
from datetime import datetime

from core.lexicons import get_group_set, get_verb_pluriel
from db import get_connection
from input.parse_guard import singularize


def _verb_pluriel_map(user_id: str | None = None) -> dict[str, str]:
    return get_verb_pluriel(user_id)


def _verbes_set(user_id: str | None = None) -> frozenset[str]:
    return get_group_set("deduce_verbs", "singulier", user_id) | {"est", "sont"}


def __getattr__(name: str):
    """Compat imports : ``_VERB_PLURIEL`` / ``_VERBES`` depuis le lexique."""
    if name == "_VERB_PLURIEL":
        return _verb_pluriel_map(None)
    if name == "_VERBES":
        return _verbes_set(None)
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")

_ARTICLE_RE = re.compile(r"^(?:les?|la|l'|un|une|des|de\s+la|du|de\s+l')\s+", re.I)

# Articles d'appartenance (indéfinis seulement). « le/la/les » restent
# attributs à valeur unique (I3) — « mon langage est le python » vs « le rust ».
_MEMBERSHIP_ARTICLE = r"(?:un|une|des)"
_MEMBERSHIP_ARTICLE_RE = re.compile(rf"^{_MEMBERSHIP_ARTICLE}\s+", re.I)
# Articles à retirer de l'objet (appartenance + définis + partitifs).
_OBJ_ARTICLE = r"(?:un|une|des|les?|la|l'|de\s+la|du|de\s+l')"

# Groupe 2 = article d'appartenance (capturé) ; absent → attribut à valeur unique.
_COPULE_RE = re.compile(
    rf"(?i)^(.+?)\s+(?:est|sont)\s+(?:({_MEMBERSHIP_ARTICLE})\s+)?(.+?)\s*[.!?]?\s*$"
)

_NEG_RE = re.compile(r"(?i)^(.+?)\s+ne\s+(\S+?)(?:\s+(.+?))?\s+pas\s*(.*)$")

# Strip objet après « pas » : articles + « de » partitif (mange pas de …).
_OBJ_APRES_PAS_RE = re.compile(
    rf"^(?:{_OBJ_ARTICLE}|de)\s+", re.I
)


def _norm_objet_apres_pas(s: str) -> str:
    return _norm_entity(_OBJ_APRES_PAS_RE.sub("", (s or "").strip()))


def _is_user_source(source: str | None) -> bool:
    """True seulement pour une source explicite ``user`` (I2 : absente = externe)."""
    if source is None:
        return False
    text = str(source).strip()
    if not text:
        return False
    return text.casefold() == "user"


# Famille copule : polarité croisée est ↔ est_un (F6).
_COPULA_FAMILY = frozenset({"est", "est_un"})

_VERBE_RE = re.compile(
    r"(?i)^(.+?)\s+(\S+?)\s+(?:(?:de\s+la|du|des|de|un|une|le|la|l')\s+)?(.+?)\s*[.!?]?\s*$"
)


def _norm_entity(s: str) -> str:
    return singularize(_ARTICLE_RE.sub("", (s or "").strip()).lower().strip())


def signature(content: str, user_id: str | None = None) -> dict | None:
    """(sujet, verbe, objet, polarité) normalisé, ou None si non structuré."""
    text = (content or "").strip().rstrip(".!? ")
    # élision « n'est » → « ne est » pour passer dans le moule de la négation
    text = re.sub(r"(?i)\bn['’](est|es)\b", r"ne \1", text)
    if not text:
        return None

    verb_map = _verb_pluriel_map(user_id)
    verbes = _verbes_set(user_id)

    # « X ≠ Y » : copule à polarité négative
    if "≠" in text:
        left, right = text.split("≠", 1)
        return {"sujet": _norm_entity(left), "verbe": "est",
                "objet": _norm_entity(right), "polarite": False}

    # Négation explicite « X ne <verbe> pas (de) Y » / « X n'est pas Y »
    m = _NEG_RE.match(text)
    if m:
        verbe = m.group(2).lower()
        verbe = verb_map.get(verbe, verbe)
        if verbe == "sont":
            verbe = "est"
        objet_raw = (m.group(4) or m.group(3) or "").strip()
        # Même liste d'articles que la copule positive.
        if verbe == "est" and _MEMBERSHIP_ARTICLE_RE.match(objet_raw):
            verbe = "est_un"
        return {"sujet": _norm_entity(m.group(1)),
                "verbe": verbe,
                "objet": _norm_objet_apres_pas(objet_raw), "polarite": False}

    # Copule positive « X est Y » (attribut) / « X est un Y » (appartenance)
    m = _COPULE_RE.match(text)
    if m:
        article = m.group(2)
        verbe = "est_un" if article else "est"
        return {"sujet": _norm_entity(m.group(1)), "verbe": verbe,
                "objet": _norm_entity(m.group(3)), "polarite": True}

    # Verbe plein « X mange (du) Y » — lexique fermé pour éviter les faux positifs
    m = _VERBE_RE.match(text)
    if m:
        verbe = m.group(2).lower()
        verbe = verb_map.get(verbe, verbe)
        if verbe not in verbes:
            return None
        return {"sujet": _norm_entity(m.group(1)),
                "verbe": verbe,
                "objet": _norm_entity(m.group(3)), "polarite": True}
    return None


def _conflict_between(
    sig_a: dict | None,
    sig_b: dict | None,
    *,
    source_a: str | None = None,
    source_b: str | None = None,
) -> bool:
    """Rivalité : polarité opposée sur le même triplet, ou attribut « est »
    à valeur unique avec un objet différent.

    ``est_un`` (appartenance) : multi-appartenance **user↔user** autorisée
    (« Paris est une ville » + « … une capitale »). Dès qu'une source n'est
    pas ``user`` (web, doc, …), objets différents → conflit (anti-poison RAG).
    TODO: si le graphe expose un jour des ensembles disjoints, deux
    ``est_un`` user vers des ensembles disjoints devront devenir un conflit.
    """
    if not sig_a or not sig_b:
        return False
    if sig_a["sujet"] != sig_b["sujet"]:
        return False

    va, vb = sig_a["verbe"], sig_b["verbe"]
    same_verb = va == vb
    copula_pair = va in _COPULA_FAMILY and vb in _COPULA_FAMILY
    if not same_verb and not copula_pair:
        return False

    # F6 — polarité opposée sur {est, est_un} (« X ≠ Y » vs « X est un Y »).
    if sig_a["polarite"] != sig_b["polarite"]:
        if same_verb or (
            copula_pair and sig_a["objet"] == sig_b["objet"]
        ):
            return True
        return False

    if not same_verb:
        return False

    # Attribut à valeur unique (« mon langage préféré est … »).
    if sig_a["verbe"] == "est" and sig_a["objet"] != sig_b["objet"]:
        return True
    # Appartenance : multi OK seulement entre deux faits user.
    if (
        sig_a["verbe"] == "est_un"
        and sig_a["objet"] != sig_b["objet"]
        and not (
            _is_user_source(source_a) and _is_user_source(source_b)
        )
    ):
        return True
    return False


def find_rivals(
    conn,
    user_id: str,
    content: str,
    exclude_id: str | None = None,
    *,
    source: str | None = None,
) -> list[dict]:
    """Faits vivants rivaux du contenu donné (sans marquage)."""
    sig = signature(content)
    if sig is None:
        return []
    rows = conn.execute(
        """
        SELECT id, content, user_id, valid_from, valid_until, source, confiance
        FROM facts
        WHERE user_id = %s
          AND valid_from <= CURRENT_TIMESTAMP
          AND (valid_until IS NULL OR valid_until > CURRENT_TIMESTAMP)
        """,
        (user_id,),
    ).fetchall()
    rivals = []
    for row in rows or []:
        if exclude_id and str(row["id"]) == str(exclude_id):
            continue
        if _conflict_between(
            sig,
            signature(row["content"]),
            source_a=source,
            source_b=row.get("source"),
        ):
            rivals.append(row)
    return rivals


def detect_and_mark(
    conn,
    user_id: str,
    content: str,
    fact_id: str,
    *,
    source: str | None = None,
) -> list[dict]:
    """À l'écriture : marque conflit=TRUE sur le nouveau fait et ses rivaux.

    Les deux coexistent — rien n'est supprimé. Retourne les rivaux détectés.
    """
    if source is None:
        try:
            row = conn.execute(
                "SELECT source FROM facts WHERE id = %s",
                (str(fact_id),),
            ).fetchone()
            source = (row or {}).get("source") if row else None
        except Exception:
            source = None
    rivals = find_rivals(
        conn, user_id, content, exclude_id=fact_id, source=source
    )
    if not rivals:
        return []
    ids = [str(r["id"]) for r in rivals] + [str(fact_id)]
    conn.execute(
        "UPDATE facts SET conflit = TRUE WHERE id = ANY(%s)",
        (ids,),
    )
    return rivals


def ensure_source(conn, source: str) -> None:
    """Enregistre/rafraîchit la source (appelé à chaque écriture de fait)."""
    conn.execute(
        """
        INSERT INTO sources (source, derniere_vue)
        VALUES (%s, CURRENT_TIMESTAMP)
        ON CONFLICT (source)
        DO UPDATE SET derniere_vue = CURRENT_TIMESTAMP
        """,
        (source,),
    )


def confiance_de_source(conn=None, source: str = "user") -> float:
    """Confiance actuelle d'une source (table sources, défaut 1.0).

    Accepte soit (conn, source) soit (source) en premier argument.
    """
    if isinstance(conn, str) and (source == "user" or not source):
        source = conn
        conn = None
    if not source:
        return 1.0
    should_close = False
    if conn is None:
        try:
            conn = get_connection()
            should_close = True
        except Exception:
            return 1.0
    try:
        row = conn.execute(
            "SELECT confiance FROM sources WHERE source = %s",
            (source,),
        ).fetchone()
        if row is not None:
            val = (
                row["confiance"]
                if isinstance(row, dict) or hasattr(row, "__getitem__")
                else row[0]
            )
            if val is not None:
                return float(val)
    except Exception:
        pass
    finally:
        if should_close:
            try:
                conn.close()
            except Exception:
                pass
    return 1.0


def filter_winners(rows: list[dict]) -> list[dict]:
    """À la lecture : parmi les rivales, ne garde que le gagnant
    (plus récent × confiance source). L'UI consulte toujours les perdantes
    via /memory/facts (= la liste complète, badge conflit)."""
    gagnants: list[dict] = []
    for row in rows:
        sig = signature(row.get("content") or "")
        remplacé = False
        for i, g in enumerate(gagnants):
            if not _conflict_between(
                sig,
                signature(g.get("content") or ""),
                source_a=row.get("source"),
                source_b=g.get("source"),
            ):
                continue
            if _rank(row) > _rank(g):
                gagnants[i] = row
            remplacé = True
            break
        if not remplacé:
            gagnants.append(row)
    return gagnants


def _rank(row: dict) -> float:
    try:
        conf = float(row.get("confiance", 1.0))
    except (TypeError, ValueError):
        conf = 1.0
    maj = row.get("updated_at") or row.get("created_at")
    if isinstance(maj, str):
        try:
            maj = datetime.fromisoformat(maj)
        except ValueError:
            maj = None
    recence = maj.timestamp() if isinstance(maj, datetime) else 0.0
    return conf * 1e9 + recence


def resolve_fact(user_id: str, fact_id: str) -> dict:
    """Tranche un conflit : le fait donné gagne, ses rivaux vivants sont
    rétractés (valid_until = maintenant, conflit FALSE) et la confiance de
    leur source baisse de 0.05 (bornée [0, 1])."""
    conn = get_connection()
    try:
        winner = conn.execute(
            "SELECT id, content, user_id, source FROM facts WHERE user_id = %s AND id = %s",
            (user_id, fact_id),
        ).fetchone()
        if not winner:
            return {"ok": False, "error": "fait introuvable"}
        losers = find_rivals(
            conn,
            user_id,
            winner["content"],
            exclude_id=str(winner["id"]),
            source=winner.get("source"),
        )
        conn.execute(
            "UPDATE facts SET conflit = FALSE WHERE id = ANY(%s)",
            ([str(l["id"]) for l in losers] + [str(winner["id"])],),
        )
        for loser in losers:
            conn.execute(
                """
                UPDATE facts SET valid_until = CURRENT_TIMESTAMP,
                                updated_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (str(loser["id"]),),
            )
            conn.execute(
                """
                UPDATE sources
                SET confiance = GREATEST(0.0, confiance - 0.05)
                WHERE source = %s
                """,
                (loser["source"],),
            )
            # Le perdant rétracté ne doit plus rien proposer en « À valider » :
            # ses candidates pending sont rejetées (dette b, best-effort).
            try:
                conn.execute(
                    """
                    UPDATE relation_candidates
                    SET statut = 'rejected', decided_at = CURRENT_TIMESTAMP
                    WHERE fact_id = %s AND statut = 'pending'
                    """,
                    (str(loser["id"]),),
                )
            except Exception:
                pass
        conn.commit()
        return {
            "ok": True,
            "data": {
                "gagnant": str(winner["id"]),
                "retractes": [str(loser["id"]) for loser in losers],
                "gagnant_content": winner["content"],
                "retractes_contents": [loser["content"] for loser in losers],
            },
        }
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


# --- Tranchage conversationnel (le chat remplace le bouton de l'onglet Mémoire) ---

_TRANCHE_STOP = frozenset(
    {
        "garde", "gardons", "retiens", "retient", "on", "que", "je", "corrige",
        "c", "est", "ce", "vrai", "faux", "pas", "le", "la", "les", "un",
        "une", "des", "en", "fait", "supprime", "annule", "invalide",
    }
)


def _tranche_tokens(text: str) -> set[str]:
    return {
        singularize(w)
        for w in re.findall(r"[a-zà-ÿ']+", (text or "").lower())
        if singularize(w) not in _TRANCHE_STOP and len(w) > 1
    }


def conflits_en_attente(user_id: str) -> list[dict]:
    """Faits vivants marqués en conflit (tranchage à faire)."""
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, content FROM facts
            WHERE user_id = %s
              AND conflit = TRUE
              AND valid_until IS NULL
            ORDER BY created_at DESC
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return [dict(r) for r in rows or []]


_PAS_VRAI_RE = re.compile(
    r"(?i)^\s*(?:je\s+corrige\b\s*:?\s*|c['’]est\s+(?:faux|pas\s+vrai)\s*:?,?\s*|"
    r"pas\s+vrai\s*,?\s*|[ée]vid?amment\s+non\s*:?,?\s*)"
)


def _corrige_sans_prefixe(content: str) -> str:
    """Corps d'une correction : « je corrige : j'habite à Toulouse » →
    « j'habite à Toulouse » (le préfixe n'est pas un fait)."""
    corrige = _PAS_VRAI_RE.sub("", (content or "").strip()).strip(" :,.! ")
    # « annule X » / « rétracte X » n'affirment rien → rien à enregistrer
    if re.match(r"(?i)^\s*(annul\w*|r[ée]tract\w*)\b", (content or "").strip()):
        return ""
    return corrige


def resolve_conflict(user_id: str, content: str, mode: str | None = None) -> dict:
    """Tranche le conflit depuis une phrase du chat — 100 % déterministe.

    Le fait qui partage le plus de mots avec `content` est repéré.
    mode « garde » (défaut) : ce fait gagne. mode « retire » : il perd,
    son rival vivant gagne. Lance ensuite resolve_fact (rétraction + pénalité).

    Sans conflit en attente : une CORRECTION explicitée (« je corrige : … »,
    « c'est faux, … ») est quand même enregistrée comme fait (dette a) — la
    détection de conflit s'en chargera si elle en contredit un. « garde X »
    sans conflit n'affirme rien : message d'attente conservé.
    """
    m = (mode or "garde").strip().casefold()
    if m not in {"garde", "retire"}:
        return {"ok": False, "error": "mode ∈ {garde, retire}"}

    facts = conflits_en_attente(user_id)
    if len(facts) < 2:
        if m != "retire":
            return {
                "ok": False,
                "error": "aucun conflit en attente de tranchage",
            }
        corrige = _corrige_sans_prefixe(content)
        if not corrige:
            return {
                "ok": False,
                "error": "aucun conflit en attente de tranchage",
            }
        from memory.create_memory import create_memory  # import tardif (cycle)

        res = create_memory(
            corrige, tags=["correction"], user_id=user_id, channel="chat"
        )
        if res.get("ok"):
            return {"ok": True, "enregistre": corrige, "data": res.get("data")}
        return res

    mots = _tranche_tokens(content)
    scored = [(len(mots & _tranche_tokens(f["content"])), f) for f in facts]
    scored.sort(key=lambda t: t[0], reverse=True)
    best_score, repere = scored[0]
    if best_score == 0:
        noms = " / ".join(f"« {f['content']} »" for f in facts[:4])
        return {
            "ok": False,
            "error": f"dis lequel garder : {noms}",
        }

    if m == "garde":
        gagnant = repere
    else:
        gagnant = scored[1][1]

    res = resolve_fact(user_id, str(gagnant["id"]))
    if not res.get("ok"):
        return res
    data = {k: v for k, v in (res.get("data") or {}).items()
            if not k.endswith("_contents")}
    return {
        "ok": True,
        "mode": m,
        "gagnant": (res.get("data") or {}).get("gagnant_content"),
        "retire": (res.get("data") or {}).get("retractes_contents") or [],
        "data": data,
    }
