"""Phase 7 — apprentissage de candidates causales depuis les mesures.

Watcher déterministe (totalement hors LLM) : observe la table `mesures`
(Phase 3, déjà flaguées anomalie par les seuils capteur) et repère les
corrélations récurrentes « anomalie de A → anomalie de B dans X s ».
Sortie : candidates causales `pending` (même file que relation_candidates,
Phase 2bis) ; seul l'accept écrit une règle dans causal_rules — avec une
confiance initiale basse, affinée ensuite par le cycle des verdicts (Phase 4).

Anti-spam : kill switch env, support/taux minimaux, anti-spam par intervalle
en mémoire de processus, et une paire (A, B) rejetée n'est plus jamais
re-proposée (barrage sur toute ligne existante, quel que soit son statut).
"""

from __future__ import annotations

import os
from datetime import datetime, timedelta

from db import get_connection

# Kill switches et seuils (env, surchargeables sans code)
ACTIVE = os.getenv("CAUSAL_LEARN_ACTIVE", "1") not in ("", "0", "false", "False")
MIN_SUPPORT = int(os.getenv("CAUSAL_LEARN_MIN_SUPPORT", "3"))
MIN_CONFIANCE = float(os.getenv("CAUSAL_LEARN_MIN_CONFIANCE", "0.70"))
FENETRE_S = int(os.getenv("CAUSAL_LEARN_FENETRE_S", "900"))
HISTOIRE_H = int(os.getenv("CAUSAL_LEARN_HISTOIRE_H", "12"))
# Anti-spam intervalle : deux observations d'un même user espacées d'au moins ça
INTERVALLE_S = int(os.getenv("CAUSAL_LEARN_INTERVALLE_S", "600"))

# Confiance initiale d'une règle acceptée : basse par principe (apprise,
# jamais prouvée) — le cycle des verdicts la montera ou la descendra.
CONFIANCE_INITIALE = 0.30

# Vague 3 — paires autorisées : domaine×domaine OU machine×machine seulement
# (bloque le bruit croisé type cpu_pct → slack_new).
DOMAIN_METRICS = frozenset({
    "slack_new",
    "codeur_offers_new",
    "mail_utile_pending",
    "mail_inbox_new",
    "messages_10m",
})
MACHINE_METRICS = frozenset({
    "cpu_pct",
    "ram_pct",
    "swap_pct",
    "disk_pct",
    "load5",
})
DOMAIN_PAIR_ALLOWLIST = DOMAIN_METRICS  # alias lisible pour les tests / docs

# Transitions DigitalState (delta_slots) — groupes allowlistés, pas de croisé machine↔domaine
MAIL_SLOTS = frozenset({
    "mail.utile_pending",
    "mail.promo_pending",
    "mail.pending_total",
})
SINDIA_SLOTS = frozenset({
    "sindia.candidates_pending",
    "sindia.snippets_passed",
    "sindia.daily_objectives_open",
    "sindia.consol_pending",
})
AGENDA_SLOTS = frozenset({
    "agenda.events_today",
    "agenda.soon_h",
})
TRANSITION_SLOT_IDS = MAIL_SLOTS | SINDIA_SLOTS | AGENDA_SLOTS
# Agenda ↔ mail autorisé (ops) ; sindia×sindia ; mail×mail
TRANSITION_CROSS = (
    (AGENDA_SLOTS, MAIL_SLOTS),
    (MAIL_SLOTS, AGENDA_SLOTS),
)

# Buffer transitions en mémoire processus : {user_id: [{slot_id, mesure_at, ...}]}
_transition_events: dict[str, list[dict]] = {}
_dernieres_transitions: dict[str, datetime] = {}

# Dernière observation par user (anti-spam intervalle, mémoire de processus)
_dernieres: dict[str, datetime] = {}


def _paire_autorisee(met_a: str, met_b: str) -> bool:
    """True si la paire est domaine×domaine ou machine×machine."""
    a_dom, b_dom = met_a in DOMAIN_METRICS, met_b in DOMAIN_METRICS
    a_mach, b_mach = met_a in MACHINE_METRICS, met_b in MACHINE_METRICS
    if a_dom and b_dom:
        return True
    if a_mach and b_mach:
        return True
    return False


def _slot_group(slot_id: str) -> str | None:
    if slot_id in MAIL_SLOTS:
        return "mail"
    if slot_id in SINDIA_SLOTS:
        return "sindia"
    if slot_id in AGENDA_SLOTS:
        return "agenda"
    return None


def paire_slots_autorisee(slot_a: str, slot_b: str) -> bool:
    """True si transition A→B est dans l'allowlist slots (pas machine↔domaine)."""
    if slot_a == slot_b:
        return False
    if slot_a not in TRANSITION_SLOT_IDS or slot_b not in TRANSITION_SLOT_IDS:
        return False
    ga, gb = _slot_group(slot_a), _slot_group(slot_b)
    if ga and gb and ga == gb:
        return True
    for left, right in TRANSITION_CROSS:
        if slot_a in left and slot_b in right:
            return True
    return False


def _as_dt(v) -> datetime | None:
    if isinstance(v, datetime):
        return v
    if isinstance(v, str):
        try:
            return datetime.fromisoformat(v)
        except ValueError:
            return None
    return None


# -------------------------------------------------------------- logique pure

def bords_montants(mesures: list[dict]) -> list[datetime]:
    """Instants de passage normal → anomalie d'une série (triée par temps).

    Une anomalie déjà installée en tête de fenêtre compte comme un bord
    (on ne connaît pas son passé) — limite documentée de la fenêtre.
    """
    bords: list[datetime] = []
    en_anomalie = False
    for m in mesures:  # attendues triées par mesure_at croissant
        t = _as_dt(m.get("mesure_at"))
        if t is None:
            continue
        flag = bool(m.get("anomalie"))
        if flag and not en_anomalie:
            bords.append(t)
        en_anomalie = flag
    return bords


def apparier(
    bords_a: list[datetime], bords_b: list[datetime], fenetre_s: int
) -> tuple[int, int, float]:
    """Pour chaque bord de A, le premier bord de B dans (t, t + fenêtre].

    Retourne (occurrences_confirmées, occasions, délai_moyen_s).
    """
    confirmes: list[float] = []
    for ta in bords_a:
        borne = ta + timedelta(seconds=fenetre_s)
        apres = [tb for tb in bords_b if ta < tb <= borne]
        if apres:
            confirmes.append((min(apres) - ta).total_seconds())
    if not bords_a:
        return 0, 0, 0.0
    moyenne = sum(confirmes) / len(confirmes) if confirmes else 0.0
    return len(confirmes), len(bords_a), moyenne


def candidats_depuis_mesures(
    mesures: list[dict],
    seuils: dict[str, float],
    min_support: int | None = None,
    min_confiance: float | None = None,
    fenetre_s: int | None = None,
) -> list[dict]:
    """Candidates « A anomalie → B anomalie » détectées dans les mesures.

    Logique pure : mesures = une ligne {metrique, anomalie, mesure_at} ;
    seuils = seuils capteur (métrique → seuil) pour remplir seuil_a/seuil_b.
    Les bornes None relisent les constantes env (testables au monkeypatch).
    """
    min_support = MIN_SUPPORT if min_support is None else min_support
    min_confiance = MIN_CONFIANCE if min_confiance is None else min_confiance
    fenetre_s = FENETRE_S if fenetre_s is None else fenetre_s
    par_metrique: dict[str, list[dict]] = {}
    for m in mesures:
        metrique = m.get("metrique")
        if metrique and _as_dt(m.get("mesure_at")) is not None:
            par_metrique.setdefault(metrique, []).append(m)

    bords = {
        metrique: bords_montants(
            sorted((dict(l) for l in lignes), key=lambda m: _as_dt(m["mesure_at"]))
        )
        for metrique, lignes in par_metrique.items()
    }
    bords = {k: v for k, v in bords.items() if v}

    out: list[dict] = []
    for met_a in sorted(bords):
        for met_b in sorted(bords):
            if met_a == met_b:
                continue
            if not _paire_autorisee(met_a, met_b):
                continue
            occurrences, occasions, delai = apparier(
                bords[met_a], bords[met_b], fenetre_s
            )
            if occasions == 0 or occurrences < min_support:
                continue
            taux = occurrences / occasions
            if taux < min_confiance:
                continue
            out.append({
                "metrique_a": met_a,
                "metrique_b": met_b,
                "op": ">",
                "seuil_a": float(seuils.get(met_a, 0.0)),
                "seuil_b": float(seuils.get(met_b, 0.0)),
                "periodes": 1,
                "occurrences": occurrences,
                "occasions": occasions,
                "taux": round(taux, 3),
                "delai_moyen_s": int(round(delai)),
                "fenetre_s": fenetre_s,
            })
    return out


def candidats_depuis_transitions(
    events: list[dict],
    *,
    min_support: int | None = None,
    min_confiance: float | None = None,
    fenetre_s: int | None = None,
) -> list[dict]:
    """Candidates « slot A change → slot B change » depuis un journal d'événements.

    events = [{slot_id|metrique, mesure_at, to?}] — logique pure.
    """
    min_support = MIN_SUPPORT if min_support is None else min_support
    min_confiance = MIN_CONFIANCE if min_confiance is None else min_confiance
    fenetre_s = FENETRE_S if fenetre_s is None else fenetre_s

    # Convertir en pseudo-mesures anomalie=True à chaque changement
    mesures: list[dict] = []
    for ev in events:
        sid = ev.get("slot_id") or ev.get("metrique")
        t = _as_dt(ev.get("mesure_at") or ev.get("t"))
        if not sid or t is None:
            continue
        if sid not in TRANSITION_SLOT_IDS:
            continue
        mesures.append({
            "metrique": sid,
            "anomalie": True,
            "mesure_at": t,
            "valeur": ev.get("to"),
        })

    # Grouper : pour bords_montants il faut aussi des False entre True
    # → chaque event = bord isolé (False puis True à t)
    expanded: list[dict] = []
    for m in sorted(mesures, key=lambda r: _as_dt(r["mesure_at"]) or datetime.min):
        t = _as_dt(m["mesure_at"])
        assert t is not None
        expanded.append({
            "metrique": m["metrique"],
            "anomalie": False,
            "mesure_at": t - timedelta(milliseconds=1),
        })
        expanded.append(m)

    # seuils : valeur « to » ou 0
    seuils: dict[str, float] = {}
    for m in mesures:
        try:
            seuils[m["metrique"]] = float(m.get("valeur") if m.get("valeur") is not None else 0.0)
        except (TypeError, ValueError):
            seuils[m["metrique"]] = 0.0

    # Appariement direct avec allowlist slots (pas _paire_autorisee machine/domaine)
    par: dict[str, list[datetime]] = {}
    for m in expanded:
        if not m.get("anomalie"):
            continue
        t = _as_dt(m.get("mesure_at"))
        if t is None:
            continue
        par.setdefault(str(m["metrique"]), []).append(t)

    out: list[dict] = []
    for met_a in sorted(par):
        for met_b in sorted(par):
            if not paire_slots_autorisee(met_a, met_b):
                continue
            occ, occas, delai = apparier(par[met_a], par[met_b], fenetre_s)
            if occas == 0 or occ < min_support:
                continue
            taux = occ / occas
            if taux < min_confiance:
                continue
            out.append({
                "metrique_a": met_a,
                "metrique_b": met_b,
                "op": ">",
                "seuil_a": float(seuils.get(met_a, 0.0)),
                "seuil_b": float(seuils.get(met_b, 0.0)),
                "periodes": 1,
                "occurrences": occ,
                "occasions": occas,
                "taux": round(taux, 3),
                "delai_moyen_s": int(round(delai)),
                "fenetre_s": fenetre_s,
            })
    return out


# -------------------------------------------------------------- orchestration

def observation(
    user_id: str,
    seuils: dict[str, float] | None = None,
    now: datetime | None = None,
    force: bool = False,
) -> dict:
    """Un tour du watcher : lit les mesures récentes, propose les candidates.

    `seuils` ={métrique → seuil} du job capteur (fusion avec les défauts fait
    par l'appelant) ; `force` court-circuite l'anti-spam intervalle (tests).
    Défensif : jamais d'exception vers l'appelant (hook de tick perceptif).
    """
    try:
        return _observation_interne(user_id, seuils or {}, now, force)
    except Exception as e:
        return {"ok": False, "error": str(e)}


def observation_transitions(
    user_id: str,
    changed: list[dict] | None,
    *,
    now: datetime | None = None,
    force: bool = False,
) -> dict:
    """Apprend A→B depuis delta_slots (source learn:delta_slots). Défensif."""
    try:
        return _observation_transitions_interne(user_id, changed or [], now, force)
    except Exception as e:
        return {"ok": False, "error": str(e)}


def clear_transition_buffer(user_id: str | None = None) -> None:
    """Reset buffer transitions (tests)."""
    if user_id is None:
        _transition_events.clear()
        _dernieres_transitions.clear()
        return
    _transition_events.pop(user_id, None)
    _dernieres_transitions.pop(user_id, None)


def _observation_interne(
    user_id: str, seuils: dict[str, float], now: datetime | None, force: bool
) -> dict:
    if not ACTIVE:
        return {"ok": False, "error": "apprentissage désactivé (CAUSAL_LEARN_ACTIVE)"}
    now = now or datetime.now()
    if not force:
        dernier = _dernieres.get(user_id)
        if dernier is not None and (now - dernier).total_seconds() < INTERVALLE_S:
            return {"ok": True, "proposees": [], "antispam": True}
    _dernieres[user_id] = now

    depuis = _as_dt(now) - timedelta(hours=HISTOIRE_H)
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT metrique, anomalie, mesure_at FROM mesures
            WHERE user_id = %s AND mesure_at >= %s
            ORDER BY mesure_at
            """,
            (user_id, depuis),
        ).fetchall()
        existantes = conn.execute(
            "SELECT metrique_a, metrique_b FROM causal_candidates WHERE user_id = %s",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    deja = {(r["metrique_a"], r["metrique_b"]) for r in existantes or []}
    cands = [
        c for c in candidats_depuis_mesures(list(rows or []), seuils)
        if (c["metrique_a"], c["metrique_b"]) not in deja
    ]
    if not cands:
        return {"ok": True, "proposees": []}

    conn = get_connection()
    proposees: list[dict] = []
    try:
        for c in cands:
            try:
                row = conn.execute(
                    """
                    INSERT INTO causal_candidates (
                        user_id, metrique_a, metrique_b, op, seuil_a, seuil_b,
                        periodes, occurrences, occasions, taux,
                        delai_moyen_s, fenetre_s, source
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'learn:mesures')
                    ON CONFLICT (user_id, metrique_a, metrique_b, statut) DO NOTHING
                    RETURNING id
                    """,
                    (
                        user_id, c["metrique_a"], c["metrique_b"], c["op"],
                        c["seuil_a"], c["seuil_b"], c["periodes"],
                        c["occurrences"], c["occasions"], c["taux"],
                        c["delai_moyen_s"], c["fenetre_s"],
                    ),
                ).fetchone()
                if row:
                    proposees.append({"id": str(row["id"]), **c})
            except Exception:
                continue
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    # Phase 13 — auto-accept des corrélations très solides
    auto_ids: list[str] = []
    if proposees:
        try:
            from memory.auto_accept import try_auto_accept_causal

            for p in proposees:
                ar = try_auto_accept_causal(user_id, p["id"])
                if ar.get("accepted"):
                    auto_ids.append(p["id"])
        except Exception:
            pass
    return {"ok": True, "proposees": proposees, "auto_accepted": auto_ids}


def _observation_transitions_interne(
    user_id: str,
    changed: list[dict],
    now: datetime | None,
    force: bool,
) -> dict:
    if not ACTIVE:
        return {"ok": False, "error": "apprentissage désactivé (CAUSAL_LEARN_ACTIVE)"}
    now = now or datetime.now()
    if not force:
        dernier = _dernieres_transitions.get(user_id)
        if dernier is not None and (now - dernier).total_seconds() < INTERVALLE_S:
            return {"ok": True, "proposees": [], "antispam": True}
    _dernieres_transitions[user_id] = now

    buf = list(_transition_events.get(user_id) or [])
    for row in changed:
        sid = str(row.get("id") or row.get("slot_id") or "").strip()
        if not sid or sid not in TRANSITION_SLOT_IDS:
            continue
        buf.append({
            "slot_id": sid,
            "from": row.get("from"),
            "to": row.get("to"),
            "mesure_at": now,
        })
    # Trim histoire
    borne = now - timedelta(hours=HISTOIRE_H)
    buf = [
        e for e in buf
        if (_as_dt(e.get("mesure_at")) or borne) >= borne
    ]
    _transition_events[user_id] = buf[-500:]

    if len(buf) < 2:
        return {"ok": True, "proposees": [], "buffered": len(buf)}

    conn = get_connection()
    try:
        existantes = conn.execute(
            "SELECT metrique_a, metrique_b FROM causal_candidates WHERE user_id = %s",
            (user_id,),
        ).fetchall()
    finally:
        conn.close()

    deja = {(r["metrique_a"], r["metrique_b"]) for r in existantes or []}
    cands = [
        c for c in candidats_depuis_transitions(buf)
        if (c["metrique_a"], c["metrique_b"]) not in deja
    ]
    if not cands:
        return {"ok": True, "proposees": [], "buffered": len(buf)}

    conn = get_connection()
    proposees: list[dict] = []
    try:
        for c in cands:
            try:
                row = conn.execute(
                    """
                    INSERT INTO causal_candidates (
                        user_id, metrique_a, metrique_b, op, seuil_a, seuil_b,
                        periodes, occurrences, occasions, taux,
                        delai_moyen_s, fenetre_s, source
                    )
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'learn:delta_slots')
                    ON CONFLICT (user_id, metrique_a, metrique_b, statut) DO NOTHING
                    RETURNING id
                    """,
                    (
                        user_id, c["metrique_a"], c["metrique_b"], c["op"],
                        c["seuil_a"], c["seuil_b"], c["periodes"],
                        c["occurrences"], c["occasions"], c["taux"],
                        c["delai_moyen_s"], c["fenetre_s"],
                    ),
                ).fetchone()
                if row:
                    proposees.append({"id": str(row["id"]), **c, "source": "learn:delta_slots"})
            except Exception:
                continue
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()

    auto_ids: list[str] = []
    if proposees:
        try:
            from memory.auto_accept import try_auto_accept_causal

            for p in proposees:
                ar = try_auto_accept_causal(user_id, p["id"])
                if ar.get("accepted"):
                    auto_ids.append(p["id"])
        except Exception:
            pass
    return {
        "ok": True,
        "proposees": proposees,
        "auto_accepted": auto_ids,
        "buffered": len(buf),
        "source": "learn:delta_slots",
    }


# --------------------------------------------------------------------- file

def list_candidates(user_id: str, statut: str = "pending", limit: int = 100) -> dict:
    if statut not in ("pending", "accepted", "rejected"):
        return {"ok": False, "error": "statut invalide"}
    conn = get_connection()
    try:
        rows = conn.execute(
            """
            SELECT id, user_id, metrique_a, metrique_b, op, seuil_a, seuil_b,
                   periodes, occurrences, occasions, taux, delai_moyen_s,
                   fenetre_s, statut, rule_id, source, created_at, decided_at
            FROM causal_candidates WHERE user_id = %s AND statut = %s
            ORDER BY created_at DESC LIMIT %s
            """,
            (user_id, statut, limit),
        ).fetchall()
        data = []
        for r in rows or []:
            r = dict(r)
            r["id"] = str(r["id"])
            r["rule_id"] = str(r["rule_id"]) if r.get("rule_id") else None
            for cle in ("created_at", "decided_at"):
                if r.get(cle) is not None and hasattr(r[cle], "isoformat"):
                    r[cle] = r[cle].isoformat()
            data.append(r)
        return {"ok": True, "data": data}
    except Exception as e:
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def decide_candidate(user_id: str, candidate_id: str, accept: bool) -> dict:
    """Grève : accept → règle causale écrite (confiance 0.30) ; reject → retirée."""
    conn = get_connection()
    try:
        cand = conn.execute(
            """
            SELECT id, user_id, metrique_a, metrique_b, op, seuil_a, seuil_b,
                   periodes, occurrences, occasions, taux, delai_moyen_s,
                   fenetre_s, statut, source
            FROM causal_candidates WHERE user_id = %s AND id = %s
            """,
            (user_id, candidate_id),
        ).fetchone()
        if not cand:
            return {"ok": False, "error": "candidate introuvable"}
        if cand["statut"] != "pending":
            return {"ok": False, "error": f"déjà tranchée ({cand['statut']})"}
    finally:
        conn.close()

    if not accept:
        conn = get_connection()
        try:
            conn.execute(
                """
                UPDATE causal_candidates
                SET statut = 'rejected', decided_at = CURRENT_TIMESTAMP
                WHERE id = %s
                """,
                (candidate_id,),
            )
            conn.commit()
        finally:
            conn.close()
        return {"ok": True, "data": {"id": candidate_id, "statut": "rejected"}}

    # Écriture de la règle via le store de Phase 4 : « anomalie de A →
    # prédire B au-dessus de son seuil dans ~délai observé » (vérification
    # déterministe metrique_sup → le cycle des verdicts affine la confiance).
    regle = _regle_de_candidate(cand)
    from causality.engine import upsert_regle

    res = upsert_regle(
        user_id=user_id,
        metrique=cand["metrique_a"],
        op=cand["op"],
        seuil=cand["seuil_a"],
        periodes=int(cand["periodes"]),
        action_kind="predire",
        prediction=regle["prediction"],
        delai_s=regle["delai_s"],
        verification=regle["verification"],
        anti_spam_s=300,
        confiance=CONFIANCE_INITIALE,
    )
    if not res.get("ok"):
        # La candidate reste collée : pas de règle écrite
        return {**res, "candidate_id": candidate_id}

    conn = get_connection()
    try:
        conn.execute(
            """
            UPDATE causal_candidates
            SET statut = 'accepted', rule_id = %s, decided_at = CURRENT_TIMESTAMP
            WHERE id = %s
            """,
            (res["id"], candidate_id),
        )
        conn.commit()
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()
    return {
        "ok": True,
        "data": {"id": candidate_id, "statut": "accepted", "rule_id": res["id"]},
    }


def _is_slot_id(metrique: str) -> bool:
    return "." in str(metrique or "")


def _regle_de_candidate(cand: dict) -> dict:
    delai = int(cand["delai_moyen_s"]) or max(60, int(cand["fenetre_s"]))
    source = str(cand.get("source") or "")
    slot_mode = source.startswith("learn:delta_slots") or _is_slot_id(
        cand.get("metrique_a", "")
    ) or _is_slot_id(cand.get("metrique_b", ""))
    if slot_mode:
        prediction = (
            f"slot {cand['metrique_b']} pourrait monter (≥ {_fmt_seuil(cand['seuil_b'])}) "
            f"~{_fmt_delai(delai)} après un changement de {cand['metrique_a']} "
            f"(transitions : {cand['occurrences']}/{cand['occasions']}, "
            f"taux {round(100 * float(cand['taux']))} %)"
        )
        verification = {
            "type": "slot_sup",
            "slot_id": cand["metrique_b"],
            "seuil": float(cand["seuil_b"]),
        }
    else:
        prediction = (
            f"{cand['metrique_b']} pourrait passer au-dessus de "
            f"{_fmt_seuil(cand['seuil_b'])} ~{_fmt_delai(delai)} après une anomalie de "
            f"{cand['metrique_a']} (appris : {cand['occurrences']}/"
            f"{cand['occasions']} occasions, taux "
            f"{round(100 * float(cand['taux']))} %)"
        )
        verification = {
            "type": "metrique_sup",
            "metrique": cand["metrique_b"],
            "seuil": float(cand["seuil_b"]),
        }
    return {
        "prediction": prediction,
        "delai_s": delai,
        "verification": verification,
    }


def _fmt_seuil(seuil: float) -> str:
    s = float(seuil)
    return f"{s:g}"


def _fmt_delai(secondes: int) -> str:
    if secondes < 60:
        return f"{secondes}s"
    minutes = round(secondes / 60)
    return f"{minutes} min"
