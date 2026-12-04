"""Phase 3 — moteur de perception : capteur « machine », anomalies, journal.

Tout est déterministe : les mesures brutes vont dans `mesures`, une anomalie
(seuil déclaratif franchi) écrit un ÉVÉNEMENT daté (Phase 8, table `events`,
source `capteur`, jamais via le parsing LLM). Principe bord montant : le
fait n'est écrit qu'au passage normal → anormal, pas à chaque mesure.
"""

from __future__ import annotations

import os
from datetime import datetime
from json import dumps

from db import get_connection
from memory.events import create_event
from core.identity import DEFAULT_USER_ID

# Seuils déclaratifs par défaut (surchargeables par job via JSONB)
SEUILS_DEFAUT = {"ram_pct": 90.0, "disk_pct": 95.0, "swap_pct": 90.0, "cpu_pct": 95.0}

# Métriques relevées dans le snapshot system_snapshot()
_METRIQUES = (
    ("cpu_pct", "cpu_pct", "%"),
    ("ram_pct", "ram_pct", "%"),
    ("swap_pct", "swap_pct", "%"),
    ("disk_pct", "disk_pct", "%"),
    ("load5", "load5", ""),
)

TTL_JOURS = int(os.getenv("PERCEPTION_TTL_JOURS", "7"))

# Les faits capteur portent sur le programme (la machine backend), pas sur
# l'utilisateur : écrits dans un espace système pour ne jamais polluer le
# recall personnel (« qu'as-tu retenu de moi ? ») ni la mémoire de Moïse.
SYSTEM_USER_ID = os.getenv("PERCEPTION_SYSTEM_USER_ID", "sindia-system")


def anomalies_de(snapshot: dict, seuils: dict | None = None) -> list[dict]:
    """Logique pure : liste des métriques au-dessus de leur seuil déclaratif."""
    regles = {**SEUILS_DEFAUT, **(seuils or {})}
    out = []
    for metrique, cle_snapshot, unite in _METRIQUES:
        seuil = regles.get(metrique)
        valeur = snapshot.get(cle_snapshot)
        if seuil is None or valeur is None:
            continue
        if float(valeur) > float(seuil):
            out.append({
                "metrique": metrique,
                "valeur": round(float(valeur), 1),
                "seuil": float(seuil),
                "unite": unite,
            })
    return out


def enregistrer_mesures(
    conn,
    user_id: str,
    capteur: str,
    snapshot: dict,
    anomalieMetriques: set[str],
) -> int:
    """Écrit les mesures brutes flaggées (une ligne par métrique)."""
    n = 0
    for metrique, cle_snapshot, unite in _METRIQUES:
        valeur = snapshot.get(cle_snapshot)
        if valeur is None:
            continue
        conn.execute(
            """
            INSERT INTO mesures (user_id, capteur, metrique, valeur, unite, anomalie)
            VALUES (%s, %s, %s, %s, %s, %s)
            """,
            (
                user_id,
                capteur,
                metrique,
                float(valeur),
                unite,
                metrique in anomalieMetriques,
            ),
        )
        n += 1
    purge_mesures(conn, user_id)
    return n


def purge_mesures(conn, user_id: str, jours: int = TTL_JOURS) -> None:
    """TTL applicatif + rollup (Phase 8) : les mesures plus vieilles que `jours`
    sont agrégées à l'heure dans `mesures_rollups` (buckets non encore agrégés)
    puis effacées — `mesures` reste plafonnée, la trace statistique survit."""
    conn.execute(
        """
        INSERT INTO mesures_rollups
            (user_id, capteur, metrique, bucket, nb, vmin, vmax, vmoy, nb_anomalies)
        SELECT m.user_id, m.capteur, m.metrique, date_trunc('hour', m.mesure_at),
               count(*), min(m.valeur), max(m.valeur), avg(m.valeur),
               count(*) FILTER (WHERE m.anomalie)
        FROM mesures m
        WHERE m.user_id = %s
          AND m.mesure_at < CURRENT_TIMESTAMP - (%s || ' days')::interval
          AND NOT EXISTS (
              SELECT 1 FROM mesures_rollups r
              WHERE r.user_id = m.user_id AND r.metrique = m.metrique
                AND r.bucket = date_trunc('hour', m.mesure_at)
          )
        GROUP BY m.user_id, m.capteur, m.metrique, date_trunc('hour', m.mesure_at)
        ON CONFLICT (user_id, metrique, bucket) DO NOTHING
        """,
        (user_id, jours),
    )
    conn.execute(
        "DELETE FROM mesures WHERE user_id = %s AND mesure_at < CURRENT_TIMESTAMP - (%s || ' days')::interval",
        (user_id, jours),
    )


def anomalie_nouvelle(conn, user_id: str, capteur: str, metrique: str) -> bool:
    """Bord montant : TRUE si la mesure précédente de cette métrique était normale."""
    prev = conn.execute(
        """
        SELECT anomalie FROM mesures
        WHERE user_id = %s AND capteur = %s AND metrique = %s
        ORDER BY mesure_at DESC LIMIT 1
        """,
        (user_id, capteur, metrique),
    ).fetchone()
    return prev is None or not bool(prev["anomalie"])


def collect_machine(
    user_id: str,
    capteur: str = "machine",
    seuils: dict | None = None,
    snapshot_fn=None,
) -> dict:
    """Un cycle du capteur machine : mesure → journal → faits sur anomalie.

    snapshot_fn injectable pour les tests (sans psutil).
    """
    if snapshot_fn is None:
        from tools.sysmon import system_snapshot as snapshot_fn
    snapshot = snapshot_fn()
    if not snapshot.get("ok"):
        return {"ok": False, "error": snapshot.get("error", "snapshot indisponible")}

    anomalies = anomalies_de(snapshot, seuils)
    evenements: list[str] = []

    conn = get_connection()
    try:
        # Bord montant évalué AVANT l'insertion du tour : sinon la mesure
        # qu'on vient d'écrire (anomalie=True) masquerait son propre fait.
        nouvelles = [
            a for a in anomalies
            if anomalie_nouvelle(conn, user_id, capteur, a["metrique"])
        ]
        enregistrer_mesures(
            conn, user_id, capteur, snapshot,
            {a["metrique"] for a in anomalies},
        )
        conn.commit()
        for a in nouvelles:
            detail = (
                f"{a['metrique']} = {a['valeur']} {a['unite']} "
                f"(seuil {a['seuil']})"
            ).replace(" %", " %")
            # Phase 8 : une observation ponctuelle datée → événement (table
            # events), plus un « fait » à validité — le cloisonnement du
            # recall personnel reste identique.
            rep = create_event(
                contenu=f"anomalie machine : {detail}",
                user_id=SYSTEM_USER_ID,
                source=f"capteur:{capteur}",
                tags=["perception", "machine"],
                metrique=a["metrique"],
                valeur=a["valeur"],
                unite=a["unite"],
                seuil=a["seuil"],
                conn=conn,
            )
            if rep.get("ok"):
                evenements.append(rep["data"]["id"])
        conn.commit()
    finally:
        conn.close()

    return {
        "ok": True,
        "capteur": capteur,
        "mesures": len(_METRIQUES),
        "anomalies": anomalies,
        "evenements": evenements,
    }


# ------------------------------------------------------------------- jobs

def upsert_job(
    user_id: str,
    capteur: str,
    intervalle_s: int = 300,
    seuils: dict | None = None,
    active: bool = True,
) -> dict:
    """Crée ou met à jour le job d'un capteur (unique par (user, capteur))."""
    conn = get_connection()
    try:
        row = conn.execute(
            """
            INSERT INTO perception_jobs (user_id, capteur, intervalle_s, seuils, active)
            VALUES (%s, %s, %s, %s::jsonb, %s)
            ON CONFLICT (user_id, capteur)
            DO UPDATE SET intervalle_s = EXCLUDED.intervalle_s,
                          seuils = EXCLUDED.seuils,
                          active = EXCLUDED.active
            RETURNING id, user_id, capteur, intervalle_s, active, seuils,
                      created_at, dernier_run
            """,
            (user_id, capteur, int(intervalle_s), dumps(seuils or {}), active),
        ).fetchone()
        conn.commit()
        return {"ok": True, "data": _job_iso(row)}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def delete_job(user_id: str, job_id: str) -> dict:
    conn = get_connection()
    try:
        row = conn.execute(
            "DELETE FROM perception_jobs WHERE user_id = %s AND id = %s RETURNING id",
            (user_id, job_id),
        ).fetchone()
        if not row:
            return {"ok": False, "error": "job introuvable"}
        conn.commit()
        return {"ok": True, "id": str(row["id"])}
    except Exception as e:
        conn.rollback()
        return {"ok": False, "error": str(e)}
    finally:
        conn.close()


def job_est_du(job: dict, now: datetime) -> bool:
    """Logique pure : le job doit-il tourner maintenant ?"""
    if not job["active"]:
        return False
    dernier = job.get("dernier_run")
    if dernier is None:
        return True
    if isinstance(dernier, str):
        dernier = datetime.fromisoformat(dernier)
    elapsed = (now - dernier).total_seconds()
    return elapsed >= float(job["intervalle_s"])


def _capteurs_registry() -> dict:
    """Registre des capteurs (lazy pour éviter import circulaire)."""
    from perception import sensors as soft
    from perception import channels as ch

    return {
        "machine": collect_machine,
        "horloge": soft.collect_horloge,
        "sindia": soft.collect_sindia,
        "session": soft.collect_session,
        "reseau": soft.collect_reseau,
        "meteo": soft.collect_meteo,
        "agenda": soft.collect_agenda,
        "mail_replies": soft.collect_mail_replies,
        "mail_inbox": ch.collect_mail_inbox,
        "slack": ch.collect_slack,
    }


# Dict mutable dès l'import (tests monkeypatch.setitem) ; rempli au 1er tick.
_CAPTEURS: dict = {}


def tick(now: datetime | None = None, snapshot_fn=None) -> list[dict]:
    """Un tour du scheduler : exécute chaque job actif arrivé à échéance.

    Après la collecte, l'agenda causal (Phase 4) est évalué : règles
    satisfaites déclenchées, prédictions échues jugées.
    """
    now = now or datetime.now()
    rapport: list[dict] = []
    conn = get_connection()
    try:
        jobs = conn.execute(
            "SELECT id, user_id, capteur, intervalle_s, active, seuils, dernier_run"
            " FROM perception_jobs WHERE active ORDER BY created_at"
        ).fetchall()
    finally:
        conn.close()

    global _CAPTEURS
    if not _CAPTEURS:
        _CAPTEURS = _capteurs_registry()

    for job in jobs or []:
        job = dict(job)
        if not job_est_du(job, now):
            rapport.append({"job": str(job["id"]), "capteur": job["capteur"], "run": False})
            continue
        capteur_fn = _CAPTEURS.get(job["capteur"])
        if capteur_fn is None:
            rapport.append({
                "job": str(job["id"]), "capteur": job["capteur"],
                "run": False, "error": "capteur inconnu",
            })
            continue
        try:
            res = capteur_fn(
                job["user_id"], capteur=job["capteur"],
                seuils=job.get("seuils") or {}, snapshot_fn=snapshot_fn,
            )
        except Exception as e:
            res = {"ok": False, "error": str(e)}
        _marquer_run(job["id"])
        if res.get("ok"):
            # Phase 4 : anomalies fraîches → agenda causal (règles + verdicts).
            res["causalite"] = _causalite_evaluer(job["user_id"], res.get("anomalies"))
            # Phase 7 : les mesures fraîches nourrissent le watcher qui apprend
            # des candidates causales (file de validation humaine).
            res["apprentissage"] = _causalite_apprendre(
                job["user_id"], {**SEUILS_DEFAUT, **(job.get("seuils") or {})}
            )
        rapport.append(
            {
                "job": str(job["id"]),
                "capteur": job["capteur"],
                "user_id": job["user_id"],
                "run": True,
                **res,
            }
        )

    # P1 — world model : projecteurs post-tick → s_t continue (+ snapshots TTL opt.)
    # Résultat gardé hors du rapport jobs (non-régression tests Phase 4/7).
    try:
        from world.continuous import after_perception_tick

        tick._last_continuous = after_perception_tick(rapport)  # type: ignore[attr-defined]
    except Exception as e:
        tick._last_continuous = {"ok": False, "error": str(e)}  # type: ignore[attr-defined]
    return rapport


def _causalite_evaluer(user_id: str, anomalies: list[dict] | None) -> dict:
    """Hook causal défensif : une panne du module ne bloque pas la perception."""
    try:
        from causality.engine import evaluer as causality_evaluer

        return causality_evaluer(user_id, anomalies=anomalies)
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _causalite_apprendre(user_id: str, seuils: dict) -> dict:
    """Hook apprentissage (Phase 7) défensif : une panne du module ne bloque
    pas la perception ; désactivable via CAUSAL_LEARN_ACTIVE=0."""
    try:
        from causality.learn import observation

        return observation(user_id, seuils=seuils)
    except Exception as e:
        return {"ok": False, "error": str(e)}


def _marquer_run(job_id: str) -> None:
    conn = get_connection()
    try:
        conn.execute(
            "UPDATE perception_jobs SET dernier_run = CURRENT_TIMESTAMP WHERE id = %s",
            (job_id,),
        )
        conn.commit()
    finally:
        conn.close()


def _job_iso(row: dict | None) -> dict | None:
    if row is None:
        return None
    row = dict(row)
    row["id"] = str(row["id"])
    for key in ("created_at", "dernier_run"):
        if row.get(key) is not None and hasattr(row[key], "isoformat"):
            row[key] = row[key].isoformat()
    return row


def bootstrap_software_sensors(
    user_id: str = DEFAULT_USER_ID,
    intervalle_s: int = 120,
    include_meteo: bool | None = None,
) -> dict:
    """Phase 11 : active les jobs capteurs logiciels (horloge, sindia, session, reseau).

    Les mesures sont rattachées à `user_id` (pour la causalité / le journal) ;
    les événements d'anomalie restent cloisonnés sous SYSTEM_USER_ID.
    """
    from perception import sensors as soft

    include_meteo = (
        soft.METEO_ENABLED if include_meteo is None else bool(include_meteo)
    )
    created = []
    for capteur, iv, seuils in (
        ("horloge", intervalle_s, None),
        (
            "sindia",
            max(intervalle_s, 180),
            {"mail_utile_pending": 0.0, "candidates_pending": 5.0},
        ),
        ("session", intervalle_s, None),
        ("reseau", max(intervalle_s, 60), None),
        (
            "agenda",
            max(intervalle_s, 300),
            {"agenda_events_today": 0.0, "agenda_soon_h": 0.0},
        ),
        # Fils mail : sync réponses Gmail (moins fréquent)
        ("mail_replies", max(intervalle_s, 300), None),
        # Inbox Gmail (non lus)
        ("mail_inbox", max(intervalle_s, 180), None),
    ):
        res = upsert_job(
            user_id=user_id,
            capteur=capteur,
            intervalle_s=iv,
            seuils=seuils,
            active=True,
        )
        created.append({"capteur": capteur, **res})
    # Machine : seuils alignés règles manuelles Phase 5 (RAM/disque)
    res = upsert_job(
        user_id=user_id,
        capteur="machine",
        intervalle_s=max(intervalle_s, 60),
        seuils={"ram_pct": 85.0, "disk_pct": 90.0, "cpu_pct": 95.0, "swap_pct": 90.0},
        active=True,
    )
    created.append({"capteur": "machine", **res})
    # Slack : seulement si token présent dans .env
    from perception.channels import SLACK_TOKEN

    if SLACK_TOKEN:
        res = upsert_job(
            user_id=user_id,
            capteur="slack",
            intervalle_s=max(intervalle_s, 120),
            seuils={"slack_new": 0.0, "codeur_offers_new": 0.0},
            active=True,
        )
        created.append({"capteur": "slack", **res})
    if include_meteo:
        res = upsert_job(
            user_id=user_id,
            capteur="meteo",
            intervalle_s=max(intervalle_s, 600),
            active=True,
        )
        created.append({"capteur": "meteo", **res})
    return {"ok": True, "jobs": created}


def journal(user_id: str, limit: int = 50) -> dict:
    """Journal « activité récente » : mesures récentes + anomalies + jobs."""
    conn = get_connection()
    try:
        mesures = conn.execute(
            """
            SELECT id, capteur, metrique, valeur, unite, anomalie, mesure_at
            FROM mesures WHERE user_id = %s
            ORDER BY mesure_at DESC LIMIT %s
            """,
            (user_id, limit),
        ).fetchall()
        jobs = conn.execute(
            """
            SELECT id, capteur, intervalle_s, active, seuils, dernier_run
            FROM perception_jobs WHERE user_id = %s ORDER BY created_at
            """,
            (user_id,),
        ).fetchall()
    finally:
        conn.close()
    return {
        "ok": True,
        "data": {
            "mesures": [_mesure_iso(m) for m in mesures or []],
            "jobs": [_job_iso(j) for j in jobs or []],
        },
    }


def _mesure_iso(row: dict) -> dict:
    row = dict(row)
    row["id"] = int(row["id"])
    if hasattr(row.get("mesure_at"), "isoformat"):
        row["mesure_at"] = row["mesure_at"].isoformat()
    return row
