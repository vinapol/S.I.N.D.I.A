"""Handler `POST /causality`."""
from __future__ import annotations

from fastapi import File, Form, HTTPException, Request, Response, UploadFile
from pydantic import BaseModel, Field

from api._deps import *  # noqa: F403

def causality_rule_create(body: CausalRuleCreate):
    """Crée une règle causale (si métrique op seuil → action)."""
    return causality_engine.upsert_regle(
        user_id=body.user_id,
        metrique=body.metrique,
        seuil=body.seuil,
        action_kind=body.action_kind,
        op=body.op,
        declencheur=body.declencheur,
        periodes=body.periodes,
        evenement=body.evenement,
        tool_name=body.tool_name,
        args_json=body.args_json,
        prediction=body.prediction,
        delai_s=body.delai_s or None,
        verification=body.verification or None,
        anti_spam_s=body.anti_spam_s,
        active=body.active,
    )
