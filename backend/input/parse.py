"""Couche INPUT : texte libre → (intent, payload) symboliques."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

from dotenv import load_dotenv

from core.sets import INTENTS, LLM_BLOCKED_INTENTS
from input.models import get_llm_client
from input.ollama_chat import ollama_chat
from input.parse_guard import correct_intent, fast_path
from input.parse_prompt import SYSTEM_PROMPT
from core.identity import DEFAULT_USER_ID, InvalidUserId, prompt_safe_user_id

load_dotenv(Path(__file__).parent.parent / ".env", override=True)


# compat : d'autres modules font encore `from input.parse import get_llm_client`
__all__ = ["parse", "get_llm_client", "SYSTEM_PROMPT"]


_THINK_RE = re.compile(r"<think>.*?</think>", flags=re.S | re.I)


def _extract_json(text: str) -> dict:
    text = _THINK_RE.sub("", text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    if not text:
        raise json.JSONDecodeError("Expecting value", text, 0)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        # LLM parfois coupe / oublie des virgules — tente le 1er objet {...}
        m = re.search(r"\{.*\}", text, flags=re.S)
        if not m:
            raise
        blob = m.group(0)
        try:
            return json.loads(blob)
        except json.JSONDecodeError:
            # Virgules finales ; contrôles nuisibles dans les chaînes
            fixed = re.sub(r",\s*}", "}", blob)
            fixed = re.sub(r",\s*]", "]", fixed)
            fixed = fixed.replace("\r\n", "\\n").replace("\n", "\\n").replace("\r", "\\n")
            fixed = fixed.replace("\t", "\\t")
            try:
                return json.loads(fixed)
            except json.JSONDecodeError:
                # Décodage partiel du 1er objet (sortie tronquée)
                try:
                    obj, _ = json.JSONDecoder().raw_decode(fixed)
                    if isinstance(obj, dict):
                        return obj
                except json.JSONDecodeError:
                    pass
                raise


def _message_text(message) -> str:
    """Contenu utile : content, sinon reasoning/thinking (qwen3)."""
    raw = (getattr(message, "content", None) or "").strip()
    if raw:
        return raw
    for key in ("reasoning", "reasoning_content", "thinking"):
        alt = getattr(message, key, None)
        if isinstance(alt, str) and alt.strip():
            return alt.strip()
    extra = getattr(message, "model_extra", None) or {}
    if isinstance(extra, dict):
        for key in ("reasoning", "reasoning_content", "thinking"):
            alt = extra.get(key)
            if isinstance(alt, str) and alt.strip():
                return alt.strip()
    return ""


def _normalize_parse_data(data: dict) -> dict:
    """qwen3 dérive parfois du schéma (type/slots au lieu de intent/payload)."""
    out = dict(data)
    if not out.get("intent") and out.get("type"):
        out["intent"] = out["type"]
    if not out.get("payload"):
        if isinstance(out.get("slots"), dict):
            out["payload"] = out["slots"]
        elif isinstance(out.get("args"), dict):
            out["payload"] = out["args"]
    return out


def _canonicalize_intent(raw: object) -> str | None:
    """Normalise intent LLM (casse / snake_case / nom d'outil)."""
    if raw is None:
        return None
    s = str(raw).strip()
    if not s:
        return None
    upper = s.upper().replace("-", "_")
    if upper in INTENTS:
        return upper
    # "quant_query" → QUANT_QUERY
    snake = s.strip().casefold().replace("-", "_")
    from core.sets import ROUTE

    for intent, tool in (ROUTE or {}).items():
        if tool and str(tool).casefold() == snake:
            return intent
    # Dernier essai : snake → SCREAMING
    guess = snake.upper()
    if guess in INTENTS:
        return guess
    return s  # laisse tel quel → invalid intent plus bas


def _normalize_payload(intent: str, payload: dict) -> dict:
    """Corrige les confusions LLM child/parent ↔ element/set_name."""
    out = dict(payload)

    if intent in {"ASSERT_INSTANCE", "DEDUCE"}:
        if not out.get("element") and out.get("child"):
            out["element"] = out["child"]
        if not out.get("set_name") and out.get("parent"):
            out["set_name"] = out["parent"]

    if intent == "ASSERT_SUBSET":
        if not out.get("child") and out.get("element"):
            out["child"] = out["element"]
        if not out.get("parent") and out.get("set_name"):
            out["parent"] = out["set_name"]

    if intent in {"ASSERT_PAIR", "DEDUCE_PAIR", "COMMON_SET"}:
        if not out.get("rel_name") and out.get("name") and intent != "COMMON_SET":
            out["rel_name"] = out["name"]
        if not out.get("left_el") and out.get("element"):
            out["left_el"] = out["element"]
        if not out.get("right_el") and out.get("set_name"):
            out["right_el"] = out["set_name"]
        if not out.get("right_el") and out.get("related_element"):
            out["right_el"] = out["related_element"]

    if intent == "ASSERT_RELATION":
        if not out.get("name") and out.get("rel_name"):
            out["name"] = out["rel_name"]

    if intent == "ASSERT_SET_OP" and out.get("op"):
        out["op"] = str(out["op"]).strip().casefold()

    if intent == "ASSERT_NEGATIVE":
        if not out.get("kind"):
            out["kind"] = "not_subset" if out.get("child") or out.get("parent") else "not_instance"
        if not out.get("left_el"):
            out["left_el"] = out.get("child") or out.get("element")
        if not out.get("right_el"):
            out["right_el"] = out.get("parent") or out.get("set_name")

    if intent == "QUANT_QUERY" and out.get("mode"):
        out["mode"] = str(out["mode"]).strip().casefold()

    return out


def parse(message: str, user_id: str = DEFAULT_USER_ID) -> dict:
    """
    Texte user → { ok, intent, payload } ou { ok: False, error }.

    Phase 6 : chemin déterministe pré-LLM. Les messages reconnus à 100 %
    par pattern (fast_path) ne passent JAMAIS par le LLM — la latence ne
    dépend plus de l'inférence locale. Filtre muet → LLM comme avant.
    """
    # Identité jeton telle quelle ; claim client invalide → erreur (pas de repli propriétaire).
    try:
        user_id = prompt_safe_user_id(user_id)
    except InvalidUserId as exc:
        return {"ok": False, "error": str(exc) or "user_id invalide"}
    fp = fast_path(message, user_id=user_id)
    if fp is not None:
        intent, payload = fp
        try:
            from world.plan_gate import apply_plan_funnel

            intent, payload = apply_plan_funnel(intent, payload, message)
        except Exception:
            pass
        payload["user_id"] = user_id
        return {"ok": True, "intent": intent, "payload": payload, "fast_path": True}

    try:
        # /api/chat + think:false (l'endpoint OpenAI /v1 ignore think → ~20s de raisonnement)
        raw = ollama_chat(
            [
                {"role": "system", "content": SYSTEM_PROMPT},
                {
                    "role": "system",
                    "content": (
                        f"Contexte: user_id={user_id!r}. Recopie cette valeur dans payload.user_id. "
                        'Réponds UNIQUEMENT un objet JSON avec les clés "intent" et "payload" '
                        '(pas "type" / "slots").'
                    ),
                },
                {"role": "user", "content": message},
            ],
            role="parse",
            temperature=0.0,
            think=False,
            timeout=90.0,
        )
        data = _normalize_parse_data(_extract_json(raw))
    except Exception as e:
        # Filet : patterns déterministes même si le JSON LLM est cassé
        rescued, payload = correct_intent(message, "CHITCHAT", {})
        if rescued != "CHITCHAT":
            payload = _normalize_payload(rescued, payload)
            payload["user_id"] = user_id
            return {
                "ok": True,
                "intent": rescued,
                "payload": payload,
                "parse_rescue": True,
                "parse_error": str(e),
            }
        # Toujours CHITCHAT : « parse failed » en UI est inutilisable
        # (collage d'offre long + « écris une réponse… », timeout LLM, etc.)
        from input.parse_guard import _nulled

        payload = _nulled(content=message, text=message, query=None)
        payload["user_id"] = user_id
        return {
            "ok": True,
            "intent": "CHITCHAT",
            "payload": payload,
            "parse_rescue": True,
            "parse_error": str(e),
        }

    intent = data.get("intent")
    payload = data.get("payload") or {}
    if not isinstance(payload, dict):
        return {"ok": False, "error": "payload must be an object"}

    payload["user_id"] = user_id
    # LLM renvoie parfois "quant_query" / tool name au lieu de QUANT_QUERY
    intent = _canonicalize_intent(intent)
    # H2 : CONFIRM_MAIL (et assimilés) = fast_path / bouton seulement
    if intent in LLM_BLOCKED_INTENTS:
        intent = None
    if intent not in INTENTS:
        # 1) Rejouer le fast_path (intents inventés type list_objectives_and_hitl_plans)
        fp2 = fast_path(message, user_id=user_id)
        if fp2 is not None:
            intent2, payload2 = fp2
            try:
                from world.plan_gate import apply_plan_funnel

                intent2, payload2 = apply_plan_funnel(intent2, payload2, message)
            except Exception:
                pass
            payload2["user_id"] = user_id
            return {
                "ok": True,
                "intent": intent2,
                "payload": payload2,
                "fast_path": True,
                "parse_rescue": True,
                "llm_intent": data.get("intent"),
            }
        rescued, payload2 = correct_intent(message, "CHITCHAT", {})
        if rescued != "CHITCHAT" and rescued not in LLM_BLOCKED_INTENTS:
            payload2 = _normalize_payload(rescued, payload2)
            payload2["user_id"] = user_id
            return {
                "ok": True,
                "intent": rescued,
                "payload": payload2,
                "parse_rescue": True,
                "llm_intent": data.get("intent"),
            }
        # 2) Filet : jamais d'erreur brute sur un intent inventé → CHITCHAT
        from input.parse_guard import _nulled

        payload2 = _nulled(content=message, text=message, query=None)
        payload2["user_id"] = user_id
        return {
            "ok": True,
            "intent": "CHITCHAT",
            "payload": payload2,
            "parse_rescue": True,
            "llm_intent": data.get("intent"),
        }

    intent, payload = correct_intent(message, intent, payload)
    if intent in LLM_BLOCKED_INTENTS:
        from input.parse_guard import _nulled

        payload2 = _nulled(content=message, text=message, query=None)
        payload2["user_id"] = user_id
        return {
            "ok": True,
            "intent": "CHITCHAT",
            "payload": payload2,
            "parse_rescue": True,
            "llm_intent": data.get("intent"),
        }
    payload = _normalize_payload(intent, payload)
    # REMEMBER : content = texte source strippé (pas de reformulation LLM)
    if intent == "REMEMBER":
        from input.parse_guard import remember_content

        payload["content"] = remember_content(message)
        payload["text"] = payload["content"]
    payload["user_id"] = user_id
    return {"ok": True, "intent": intent, "payload": payload}
