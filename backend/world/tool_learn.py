"""Apprentissage outils — poids sur condition → tool (triggers).

Seed de déclencheurs utiles + bump au succès / échec d'exécution déclenchée.
"""

from __future__ import annotations

from typing import Any

from core.relations_store import (
    add_tool_trigger,
    bump_tool_trigger,
    list_tool_triggers,
    norm_symbol,
)
from core.tool_triggers import AUTO_SAFE_TOOLS

DELTA_SUCCESS = 0.15
DELTA_ERROR = -0.2
MIN_POIDS_USE = 0.4

# Seeds : (condition, tool) — lecture seule / sûrs
DEFAULT_TRIGGERS: list[tuple[str, str]] = [
    ("agenda", "agenda_list"),
    ("calendrier", "agenda_list"),
    ("reunion", "agenda_list"),
    ("rdv", "agenda_list"),
    ("mail", "mail_list"),
    ("inbox", "mail_list"),
    ("courriel", "mail_list"),
    ("email", "mail_list"),
    ("document", "list_documents"),
    ("fichier", "list_files"),
    ("dossier", "list_files"),
    ("facture", "read_pdf_invoice"),
    ("invoice", "read_pdf_invoice"),
    ("pdf", "read_pdf_invoice"),
    ("générer facture", "generate_invoice_pdf"),
    ("genere facture", "generate_invoice_pdf"),
    ("émettre facture", "generate_invoice_pdf"),
    ("emettre facture", "generate_invoice_pdf"),
    ("nouvelle facture", "generate_invoice_pdf"),
    ("exécuter python", "run_python"),
    ("execute python", "run_python"),
    ("run python", "run_python"),
    ("snippet python", "run_python"),
    ("ocr", "ocr_pdf"),
    ("meteo", "weather_free"),
    ("weather", "weather_free"),
    ("github", "github_rest"),
    ("issue", "github_rest"),
    ("whisper", "whisper_speech"),
    ("transcription", "speech_text"),
    ("recherche", "web_search"),
    ("cherche", "web_search"),
    ("google", "web_search"),
    ("web", "web_search"),
    ("souvenir", "recall_memory"),
    ("memoire", "recall_memory"),
    ("rappel", "recall_memory"),
    ("cpu", "system_stats"),
    ("ram", "system_stats"),
    ("machine", "system_stats"),
    ("systeme", "system_stats"),
    ("page", "read_page"),
    ("lien", "read_page"),
    ("url", "read_page"),
    ("article", "read_page"),
]


def seed_tool_triggers(user_id: str) -> dict[str, Any]:
    created = 0
    for cond, tool in DEFAULT_TRIGGERS:
        if tool not in AUTO_SAFE_TOOLS:
            continue
        r = add_tool_trigger(user_id, cond, tool)
        if r.get("ok"):
            created += 1
            bump_tool_trigger(user_id, cond, tool, 0.0)  # assure poids=1
    return {
        "ok": True,
        "seeded": created,
        "triggers": list_tool_triggers(user_id, limit=100),
    }


def learn_from_dispatch(
    user_id: str,
    *,
    tool: str,
    ok: bool,
    message: str = "",
) -> dict[str, Any]:
    """Renforce les triggers dont la condition matche le message."""
    tool = (tool or "").strip()
    if not tool:
        return {"ok": False, "error": "tool requis"}
    tokens = {norm_symbol(w) for w in (message or "").replace("/", " ").split() if len(w) > 2}
    bumps = []
    for t in list_tool_triggers(user_id, limit=200):
        if t.get("tool_name") != tool:
            continue
        cond = t.get("condition") or ""
        if cond and cond in tokens:
            delta = DELTA_SUCCESS if ok else DELTA_ERROR
            bumps.append(bump_tool_trigger(user_id, cond, tool, delta))
    return {"ok": True, "bumps": bumps}


def train_from_facts(user_id: str) -> dict[str, Any]:
    """Mine les faits loop:mail / assist pour renforcer triggers fréquents."""
    from db import get_connection

    seed = seed_tool_triggers(user_id)
    conn = get_connection()
    learned = 0
    try:
        rows = conn.execute(
            """
            SELECT content, source FROM facts
            WHERE user_id = %s
              AND (
                source LIKE 'loop:%%'
                OR source LIKE 'assist:%%'
                OR tags && ARRAY['mail','agenda','plan']::text[]
              )
            ORDER BY created_at DESC
            LIMIT 120
            """,
            (user_id,),
        ).fetchall()
    except Exception as e:
        return {"ok": False, "error": str(e), "seed": seed}
    finally:
        conn.close()

    for r in rows or []:
        content = (r["content"] if isinstance(r, dict) else r[0]) or ""
        low = content.casefold()
        for cond, tool in DEFAULT_TRIGGERS:
            if cond in low and tool in AUTO_SAFE_TOOLS:
                bump_tool_trigger(user_id, cond, tool, DELTA_SUCCESS * 0.5)
                learned += 1
    return {
        "ok": True,
        "seed": seed,
        "fact_bumps": learned,
        "triggers": list_tool_triggers(user_id, limit=40),
    }
