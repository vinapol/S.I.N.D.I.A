"""Dispatch : route_task → tool → dérivations du moteur → narration (ou chitchat)."""

from __future__ import annotations

import json
import os
import re
from typing import Any

from core.plan_next import plan_next
from core.replies import prepare_args
from core.relations_store import get_graph, get_tool_triggers, norm_symbol
from core.route_task import route_task
from core.tool_triggers import AUTO_SAFE_TOOLS, auto_args_for, deduce_tools, is_auto_safe_tool
from input.chitchat import chitchat
from input.narrate import _plage, narrate
from memory.recall_memory import recall_memory
from tools.inference_tools import derive_graph
from memory.create_memory import create_memory as create_memory_server
from tools.registry import get_tool, is_enabled
from core.identity import DEFAULT_USER_ID

# AUTO_INFER=1 : le moteur tourne sans qu'on lui demande — dérivations après
# chaque assertion/fill_relations, et graphe dérivé injecté dans le chitchat.
_AUTO_INFER = os.getenv("AUTO_INFER", "1") == "1"

_ASSERTION_TOOLS = frozenset(
    {
        "assert_subset",
        "assert_instance",
        "assert_set_op",
        "assert_relation",
        "assert_pair",
        "assert_negative",
        "fill_relations",
    }
)

_PERSONAL_RECALL = re.compile(
    r"(?i)\b("
    r"mon\s+nom|ma\s+nom|m['’]appelle|"
    r"quel(?:le)?\s+(?:est\s+)?mon\b|"
    r"qu['’]est[- ]ce que je\b|"
    r"quel(?:le)?\s+sport\b|"
    r"tu te souviens\b|"
    r"rappelle[- ]moi\b"
    r")"
)

# Recall « flou » : l'utilisateur veut tout ce qui existe, pas une recherche ciblée.
_BROAD_RECALL = re.compile(r"(?i)\b(souviens|rappelle[- ]?moi|de quoi|mémoire)\b")


def _recall_broad(user_message: str | None) -> bool:
    """Recall flou : tout ramener, la filtration fine se fait ensuite.

    Deux cas : demande explicite (« souviens-tu », « mémoire ») OU question
    à plage temporelle (« ce matin », « hier », « depuis … ») — pour celles-ci
    la filtration pertinent/temporel se fait à la narration (Phase 6),
    pré-filtrer ici par tokens de query viderait la plage.
    """
    if not user_message:
        return False
    if _BROAD_RECALL.search(user_message):
        return True
    from core.horloge import maintenant

    return _plage(user_message, maintenant()) is not None


def _relevant_rows(rows: list, query: str) -> list:
    """Faits mémoire partageant au moins un token avec la requête, ou déjà
    scorés sémantiquement par le RAG (recall_memory pré-filtre à 0.4)."""
    tokens = {
        t for t in re.split(r"\W+", (query or "").casefold()) if len(t) > 2
    }
    if not tokens:
        return list(rows)
    out = []
    for r in rows:
        if isinstance(r, dict):
            try:
                if float(r.get("score") or 0.0) >= 0.4:
                    out.append(r)
                    continue
            except ValueError:
                pass
            words = set(re.split(r"\W+", (r.get("content") or "").casefold()))
            if tokens & words:
                out.append(r)
    return out


def _inject_graph_facts(result: dict, query: str, user_id: str) -> None:
    """RECALL : complète les faits mémoire par les relations du graphe connues
    pour les mêmes termes (le graphe est une source que la mémoire SQL/Qdrant
    ne voit jamais). Marqués source=graphe."""
    lines = _graph_context(user_id, query or "")
    if lines:
        for line in lines:
            line["source"] = "graphe"
        result["data"] = list(result.get("data") or []) + lines


_ARG_SYMBOL_KEYS = (
    "element", "set_name", "child", "parent", "result", "left", "right",
    "rel_name", "left_el", "right_el", "name", "domain", "codomain",
    "condition", "conclusion", "exception",
)

# Assertions dont la nouveauté peut être tranchée par le graphe avant écriture.
_PRE_CHECK = frozenset({"assert_instance", "assert_subset"})

# web_search → 2× read_page (+ remember post-chaîne) ; pdf/ocr → create_memory
_CHAIN_BUDGET = 3


def _symbols_of(task: str, args: dict) -> tuple[str, str]:
    """Paire de symboles (normalisés) concernée par une assertion."""
    if task == "assert_instance":
        return (norm_symbol(args.get("element") or ""), norm_symbol(args.get("set_name") or ""))
    return (norm_symbol(args.get("child") or ""), norm_symbol(args.get("parent") or ""))


def _already_known(task: str, args: dict) -> bool | None:
    """Routage guidé par le graphe : l'assertion est-elle déjà dérivable ?

    True  → écriture inutile, on répond depuis le graphe (idempotent en mieux).
    None  → graphe indisponible ou assertion pas vérifiable à l'avance.
    """
    if not _AUTO_INFER or task not in _PRE_CHECK:
        return None
    element, target = _symbols_of(task, args)
    if not element or not target:
        return None
    d = derive_graph(args.get("user_id", DEFAULT_USER_ID), cap=None, new_only=False)
    if not d.get("ok"):
        return None
    if task == "assert_instance":
        known = {tuple(map(norm_symbol, r)) for r in d.get("instances") or []}
    else:
        known = {tuple(map(norm_symbol, r)) for r in d.get("subsets") or []}
    return (element, target) in known


def _known_result(task: str, args: dict) -> dict:
    """Résultat déterministe quand le graphe connaît déjà l'assertion."""
    element, target = _symbols_of(task, args)
    if task == "assert_instance":
        return {"ok": True, "element": element, "set_name": target, "already_known": True}
    return {"ok": True, "child": element, "parent": target, "already_known": True}


def _chain_auto_remember_pages(result: dict, args: dict) -> dict:
    """Après web→pages : un seul create_memory à partir des textes lus."""
    from core.plan_next import _auto_remember_enabled, plan_next

    if not _auto_remember_enabled():
        return result
    chain = result.get("chain") or []
    if any(
        isinstance(c, dict) and c.get("tool") == "create_memory" for c in chain
    ):
        return result
    pages: list[dict] = []
    for c in chain:
        if not isinstance(c, dict) or c.get("tool") != "read_page" or not c.get("ok"):
            continue
        for p in c.get("pages") or []:
            if isinstance(p, dict) and (p.get("text") or "").strip():
                pages.append(p)
    if not pages:
        return result
    steps = plan_next("read_page", {"ok": True, "data": pages[:2]})
    if not steps:
        return result
    step = steps[0]
    if step.get("task") != "create_memory" or not is_enabled("create_memory"):
        return result
    # Identité session en dernier : un user_id dans step.args ne doit jamais
    # remplacer l'identité authentifiée (isolation workspaces / IDOR).
    # Canal serveur : plan_next a déjà fixé source web:/doc: (#45).
    step_args = dict(step.get("args") or {})
    step_args.pop("user_id", None)
    step_args.pop("channel", None)
    sargs = {**step_args, "user_id": args.get("user_id", DEFAULT_USER_ID)}
    try:
        call_args = prepare_args("create_memory", sargs)
        call_args.pop("channel", None)
        res = create_memory_server(**call_args, channel="server")
    except Exception as e:
        result.setdefault("chain", []).append(
            {"tool": "create_memory", "ok": False, "error": str(e)}
        )
        return result
    result.setdefault("chain", []).append(
        {
            "tool": "create_memory",
            "ok": bool(res.get("ok")),
            "remembered": True,
            "content": (sargs.get("content") or "")[:160],
        }
    )
    return result


def _run_chain(task: str, result: dict, args: dict) -> dict:
    """Exécute les étapes déduites par plan_next (déterministe, sans boucle)."""
    # dédoublonnage par (tool, args) : le même tool peut revenir avec d'autres args
    seen: set[tuple[str, str]] = {(task, "")}
    current_task = task
    current_result = result
    for _ in range(_CHAIN_BUDGET):
        # read_page en échec : on continue pour tenter l'URL suivante (web_search)
        if not current_result.get("ok"):
            if not (task == "web_search" and current_task == "read_page"):
                break
        # web_search : toujours planifier depuis le résultat search (multi-URL)
        plan_task = task if task == "web_search" else current_task
        plan_res = result if task == "web_search" else current_result
        # Contexte multi-instructions (facture) : flags du message initial
        # + ceux propagés par l'étape courante (auto_send_to après finalize).
        chain_args = dict(args or {})
        if isinstance(current_result, dict):
            for k in ("auto_finalize", "auto_send_to", "to"):
                if current_result.get(k) and not chain_args.get(k):
                    chain_args[k] = current_result[k]
        candidates = plan_next(plan_task, plan_res, args=chain_args)
        step = next(
            (
                s
                for s in candidates
                if (s["task"], json.dumps(s.get("args") or {}, sort_keys=True))
                not in seen
            ),
            None,
        )
        if step is None:
            break
        if not is_enabled(step["task"]):
            seen.add((step["task"], json.dumps(step.get("args") or {}, sort_keys=True)))
            continue
        fn = get_tool(step["task"])
        if fn is None and step["task"] != "create_memory":
            break
        step_args = dict(step.get("args") or {})
        step_args.pop("user_id", None)
        sargs = {**step_args, "user_id": args.get("user_id", DEFAULT_USER_ID)}
        call_args = prepare_args(step["task"], sargs)
        if step["task"] == "create_memory":
            # plan_next fixe source web:/doc: — canal serveur (#45)
            call_args.pop("channel", None)
            res = create_memory_server(**call_args, channel="server")
        else:
            if fn is None:
                break
            res = fn(**call_args)
        seen.add((step["task"], json.dumps(step.get("args") or {}, sort_keys=True)))

        entry: dict = {"tool": step["task"], "ok": bool(res.get("ok"))}
        if step["task"] in {
            "finalize_invoice_draft",
            "send_invoice",
            "generate_invoice_pdf",
        }:
            if isinstance(res, dict):
                if res.get("invoice_number"):
                    entry["invoice_number"] = res["invoice_number"]
                if res.get("to"):
                    entry["to"] = res["to"]
                if res.get("media_uri"):
                    entry["media_uri"] = res["media_uri"]
                if res.get("pending_send_invoice") or res.get("hitl_pending"):
                    entry["hitl_pending"] = True
                # propager auto_send_to pour l'étape suivante
                if sargs.get("auto_send_to") and not res.get("auto_send_to"):
                    res = {**res, "auto_send_to": sargs["auto_send_to"]}
                if sargs.get("to") and not res.get("to") and step["task"] != "send_invoice":
                    res = {**res, "to": sargs["to"]}
        data = res.get("data") or []
        if step["task"] == "read_page":
            # Le texte lu doit remonter à la narration (snippets sinon trop maigres)
            narrate_cap = int(os.getenv("READ_PAGE_NARRATE_CHARS", "4000"))
            entry["pages"] = [
                {
                    "title": (r.get("title") or "")[:120],
                    "url": r.get("url"),
                    "text": (r.get("text") or "")[:narrate_cap],
                }
                for r in data
                if isinstance(r, dict)
            ]
        if step["task"] == "create_memory":
            entry["remembered"] = True
            entry["content"] = (sargs.get("content") or "")[:160]
        if step["task"] == "recall_memory":
            entry["query"] = sargs.get("query")
            if sargs.get("query"):
                tokens = {
                    t
                    for t in re.split(r"\W+", (sargs.get("query") or "").casefold())
                    if t
                }

                def relevant(r) -> bool:
                    if not isinstance(r, dict):
                        return False
                    words = set(
                        re.split(r"\W+", (r.get("content") or "").casefold())
                    )
                    return bool(tokens & words)

                kept = [r for r in data if relevant(r)]
                if not kept:
                    # rappel vide ou hors sujet → recall large,
                    # filtré pareil (sinon bruit générique pour narrate)
                    wider = {**sargs, "query": None}
                    res = fn(**prepare_args(step["task"], wider))
                    wdata = res.get("data") or []
                    kept = [r for r in wdata if relevant(r)]
                    entry["fallback"] = True
                data = kept
            entry["hits"] = [
                (r.get("content") or "")[:160]
                for r in data[:4]
                if isinstance(r, dict)
            ]
        result.setdefault("chain", []).append(entry)
        current_task = step["task"]
        current_result = res if isinstance(res, dict) else {"ok": False}
        if not entry["ok"] and step["task"] != "read_page":
            break

    if task == "web_search":
        result = _chain_auto_remember_pages(result, args)
    return result


def _focus_symbols(args: dict) -> set[str]:
    """Symboles concernés par l'assertion en cours (normalisés comme le graphe)."""
    vals = set()
    for k in _ARG_SYMBOL_KEYS:
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            vals.add(norm_symbol(v))
    return vals


def _attach_derived(result: dict, args: dict) -> None:
    """Ajoute ce que le moteur déduit APRÈS l'assertion, lié à ses termes.

    Seules les déductions touchant aux symboles de l'assertion sont renvoyées
    (rejet du bruit d'anciennes données), bornées par un cap anti-flood.
    """
    user_id = args.get("user_id", DEFAULT_USER_ID)
    focus = _focus_symbols(args)
    d = derive_graph(user_id, cap=500, new_only=False)
    if not d.get("ok"):
        return

    derived = {
        "new_subsets": [
            r for r in d.get("new_subsets") or [] if any(s in focus for s in r)
        ][:15],
        "new_instances": [
            r for r in d.get("new_instances") or [] if any(s in focus for s in r)
        ][:15],
        "new_pairs": [
            r for r in d.get("new_pairs") or [] if any(s in focus for s in r)
        ][:15],
    }
    if any(derived.values()):
        result["derived"] = derived


def _graph_context(user_id: str, message: str) -> list[dict]:
    """Faits graphe pertinents — pairs nommées d'abord, filtre bruit code."""
    if not _AUTO_INFER:
        return []
    try:
        from world.graph_prior import recall_lines

        rows = recall_lines(user_id, message, limit=24)
        out: list[dict] = []
        for r in rows:
            content = str(r.get("content") or "").strip()
            if not content:
                continue
            if "(vérifié par le graphe)" not in content and "⊆" not in content:
                content = f"{content} (vérifié par le graphe)"
            out.append({**r, "content": content, "source": "graphe"})
        return out
    except Exception:
        return []


def _triggered_of_message(user_id: str, message: str, args: dict) -> list[str]:
    """Outils « en plus » déduits des déclencheurs appris pour ce message."""
    try:
        g = get_graph(user_id)
        triggers = get_tool_triggers(user_id)
    except Exception:
        return []
    if not triggers:
        return []
    return deduce_tools(g, triggers, message, _focus_symbols(args))


def _summarize_triggered(tool: str, res: dict) -> list[dict]:
    """Résumé léger du résultat d'un tool déclenché (pour narration/contexte)."""
    rows = [
        r
        for r in (res.get("data") or [])
        if isinstance(r, dict)
    ]
    out: list[dict] = []
    keep = {
        "web_search": ("snippet", "url"),
        "read_page": ("title", "url"),
        "mail_list": ("subject", "from", "date"),
        "agenda_list": ("title", "start"),
        "list_documents": ("title",),
        "recall_memory": ("content",),
        "list_files": ("name",),
        "read_pdf_invoice": ("title", "amount", "date", "invoice_number", "vendor"),
        "generate_invoice_pdf": (
            "invoice_number",
            "client",
            "total_ttc",
            "media_uri",
            "path",
        ),
        "ocr_pdf": ("title", "text", "path"),
        "system_stats": ("cpu", "ram", "disk"),
    }.get(tool, ())
    if not keep:
        return out
    for r in rows[:3]:
        line = {k: r[k] for k in keep if k in r and r[k]}
        if line:
            for k in line:
                if isinstance(line[k], str) and len(line[k]) > 120:
                    line[k] = line[k][:120] + "…"
            out.append(line)
    return out


def _run_triggered_tools(result: dict, args: dict, user_message: str) -> dict:
    """Exécute les tools sûrs déduits des déclencheurs ; liste les autres.

    Les tools à effet (mail_send, agenda_create, create_file…) ne sont
    jamais lancés d'eux-mêmes : signalés comme disponibles seulement.
    """
    if not result.get("ok"):
        return result
    user_id = args.get("user_id", DEFAULT_USER_ID)
    tools = _triggered_of_message(user_id, user_message, args)
    if not tools:
        return result

    already_run = {c.get("tool") for c in result.get("chain") or [] if isinstance(c, dict)}
    executed: list[str] = []
    available_not_run: list[str] = []
    for tool in tools:
        if tool in already_run:
            continue
        # MCP lecture (`mcp.server.tool`) ou outils natifs AUTO_SAFE
        if tool.startswith("mcp."):
            if not is_auto_safe_tool(tool):
                if tool not in available_not_run:
                    available_not_run.append(tool)
                continue
            t_args = auto_args_for(tool, user_message)
            if t_args is None:
                if tool not in available_not_run:
                    available_not_run.append(tool)
                continue
            try:
                from tools.mcp_client import mcp_call

                res = mcp_call(
                    str(user_id),
                    str(t_args.get("server") or ""),
                    str(t_args.get("tool") or ""),
                    t_args.get("arguments")
                    if isinstance(t_args.get("arguments"), dict)
                    else {},
                )
            except Exception:
                if tool not in available_not_run:
                    available_not_run.append(tool)
                continue
            ok = bool(isinstance(res, dict) and res.get("ok"))
            result.setdefault("chain", []).append(
                {"tool": tool, "ok": ok, "triggered": True}
            )
            if ok and res.get("result"):
                text = str(res.get("result") or "")
                result.setdefault("triggered_data", []).append(
                    {"mcp": tool, "text": text[:400]}
                )
            executed.append(tool)
            try:
                from world.tool_learn import learn_from_dispatch

                learn_from_dispatch(
                    str(user_id), tool=tool, ok=ok, message=user_message or ""
                )
            except Exception:
                pass
            continue

        if tool not in AUTO_SAFE_TOOLS or not is_enabled(tool):
            if tool not in available_not_run:
                available_not_run.append(tool)
            continue
        t_args = auto_args_for(tool, user_message)
        t_fn = get_tool(tool)
        if t_fn is None or t_args is None:
            if tool not in available_not_run:
                available_not_run.append(tool)
            continue
        try:
            safe_t_args = dict(t_args or {})
            safe_t_args.pop("user_id", None)
            res = t_fn(**prepare_args(tool, {**safe_t_args, "user_id": user_id}))
        except Exception:
            if tool not in available_not_run:
                available_not_run.append(tool)
            continue
        ok = bool(isinstance(res, dict) and res.get("ok"))
        result.setdefault("chain", []).append({"tool": tool, "ok": ok, "triggered": True})
        summary = _summarize_triggered(tool, res) if ok else []
        if summary:
            result.setdefault("triggered_data", []).extend(summary)
        executed.append(tool)
        try:
            from world.tool_learn import learn_from_dispatch

            learn_from_dispatch(
                str(user_id), tool=tool, ok=ok, message=user_message or ""
            )
        except Exception:
            pass

    if executed or available_not_run:
        result["deduced_tools"] = {
            "executed": executed,
            "disponibles_non_lancés": available_not_run,
        }
    return result


def _run_tool(task: str, args: dict, user_message: str) -> dict:
    if not is_enabled(task):
        return {
            "ok": False,
            "tool": task,
            "disabled": True,
            "reply": f"L'outil « {task} » est désactivé — réactive-le dans la liste des outils.",
        }
    fn = get_tool(task)
    if fn is None:
        try:
            from world.tool_request import note_missing_tool

            req = note_missing_tool(
                str(args.get("user_id") or DEFAULT_USER_ID),
                task,
                message=user_message or "",
            )
        except Exception:
            req = None
        extra = ""
        if isinstance(req, dict) and req.get("ok"):
            extra = f" Demande d'outil ouverte : voir Suivi → Outils (`{req.get('data', {}).get('name_slug')}`)."
        return {
            "ok": False,
            "reply": narrate(
                user_message,
                task=task,
                result={"ok": False, "error": f"outil inconnu: {task}"},
            )
            + extra,
            "tool_request": req,
        }

    call_args = prepare_args(task, args)

    # Projet actif → tag mémoire (boucle pro : faits rattachés au projet)
    pid = args.get("project_id")
    if task == "create_memory" and pid:
        tags = list(call_args.get("tags") or [])
        ptag = f"project:{pid}"
        if ptag not in tags:
            tags.append(ptag)
        call_args["tags"] = tags

    # Routage guidé par le graphe : assertion déjà dérivable → pas d'écriture.
    if _already_known(task, call_args):
        result = _known_result(task, call_args)
        result["reply"] = narrate(user_message, task=task, result=result)
        return result

    result = fn(**call_args)

    if _AUTO_INFER and result.get("ok") and task in _ASSERTION_TOOLS:
        _attach_derived(result, args)

    # Le résultat déduit l'outil suivant (chaîne déterministe, bornée).
    result = _run_chain(task, result, args)

    if task == "recall_memory" and result.get("ok"):
        query = call_args.get("query") or user_message
        broad = _recall_broad(user_message)
        if not broad and call_args.get("query"):
            # requête ciblée : les hits (RAG inclus) doivent coller aux termes ;
            # sinon on ne garde rien de la mémoire (le graphe prend le relais)
            result["data"] = _relevant_rows(result.get("data") or [], query)
        if not (result.get("data") or []) and call_args.get("query"):
            # rappel vide → recall large ; filtré sur la query sauf demande floue
            # (« rappelle-moi tout ») qui veut tout ce qui existe
            wider = dict(call_args)
            wider["query"] = None
            wide = fn(**wider)
            wdata = wide.get("data") or []
            wide["data"] = wdata if broad else _relevant_rows(wdata, query)
            result = wide
        _inject_graph_facts(result, query, call_args.get("user_id", DEFAULT_USER_ID))

    if _AUTO_INFER and task != "suggest_tools":
        result = _run_triggered_tools(result, call_args, user_message)

    # Données brutes + voix naturelle
    spoken = narrate(user_message, task=task, result=result)
    out = dict(result)
    out["reply"] = spoken
    return out


def dispatch(
    intent: str,
    payload: dict,
    message: str,
    history: list[dict[str, Any]] | None = None,
) -> dict:
    # Identité : jeton lié uniquement (jamais spoof payload seul sous auth).
    user_id = DEFAULT_USER_ID
    try:
        from auth.bind_user import peek_bound_user
        from auth.config import AUTH_ENABLED

        bound = peek_bound_user()
        if bound:
            user_id = bound
        elif AUTH_ENABLED:
            return {
                "ok": False,
                "reply": "Authentification requise.",
                "source": "dispatch",
                "error": "auth_required",
            }
        else:
            claimed = str((payload or {}).get("user_id") or "").strip()
            user_id = claimed or DEFAULT_USER_ID
    except Exception as exc:
        from auth.config import AUTH_ENABLED

        if AUTH_ENABLED:
            return {
                "ok": False,
                "reply": "Authentification indisponible.",
                "source": "dispatch",
                "error": f"auth_bind_failed:{type(exc).__name__}",
            }
        claimed = str((payload or {}).get("user_id") or "").strip()
        user_id = claimed or DEFAULT_USER_ID


    from session.llm_scope import conversation_llm_scope

    with conversation_llm_scope(
        user_id, (payload or {}).get("session_id")
    ):
        return _dispatch_routed(
            intent, payload, message, history, user_id
        )


def _dispatch_routed(
    intent: str,
    payload: dict,
    message: str,
    history: list[dict[str, Any]] | None,
    user_id: str,
) -> dict:

    # Création réelle de fichier (écrit sur disque, pas seulement un fence)
    if intent == "CREATE_FILE" and message:
        try:
            from session.file_create import handle_create_file

            # content du payload = corps explicite seulement (pas le message user)
            raw_content = payload.get("content")
            if isinstance(raw_content, str) and raw_content.strip() == (message or "").strip():
                raw_content = None
            return handle_create_file(
                user_id,
                message,
                path=payload.get("path"),
                content=raw_content,
            )
        except Exception as exc:
            return {
                "ok": False,
                "reply": f"Création de fichier impossible : {exc}",
                "source": "file_create",
            }

    # Assistance code multi-projets (HITL)
    if message:
        try:
            from session.code_edit import handle_code_assist, is_code_assist_utterance

            if intent == "ASSIST_CODE" or is_code_assist_utterance(message):
                return handle_code_assist(user_id, message)
        except Exception:
            pass

    # L3 — contestation faisabilité (« si, c'est faisable »)
    # I13 — n'intercepter que s'il y a eu un refus récent (sinon laisser le chat).
    if message:
        try:
            from core.lexicon_hitl import is_feasibility_contest, on_feasibility_contest

            if is_feasibility_contest(message):
                hitl = on_feasibility_contest(str(user_id), message)
                if hitl.get("skipped") or hitl.get("error") == "pas_de_refus_recent":
                    pass
                else:
                    return {
                        "ok": bool(hitl.get("ok")),
                        "reply": hitl.get("reply")
                        or hitl.get("error")
                        or "contestation enregistrée",
                        "lexicon_hitl": hitl,
                        "deterministic": True,
                        **({} if hitl.get("ok") else {"error": hitl.get("error")}),
                    }
        except Exception:
            pass

    # Snippets N2 : plus injectés dans le chat (panneaux « Créer le fichier »
    # trompeurs). Ils restent dans le panneau Exploration.

    if intent == "CHITCHAT" and _PERSONAL_RECALL.search(message or ""):
        intent = "RECALL"
        payload = {**payload, "query": payload.get("query") or message}

    # Phase 12 — simulation même si le LLM a classé CHITCHAT
    if intent in {"CHITCHAT", "RECALL", "SIMULATE"} and message:
        from world.simulate import is_simulate_utterance

        if intent == "SIMULATE" or is_simulate_utterance(message):
            intent = "SIMULATE"
            payload = {
                **payload,
                "text": payload.get("text") or message,
                "user_id": user_id,
            }

    # L3 — question verbe non routée + règle utilisateur → candidate hitl
    if intent in {"CHITCHAT", "RECALL"} and message:
        try:
            from core.lexicon_hitl import on_unrouted_verb_question

            verb_hitl = on_unrouted_verb_question(str(user_id), message)
            if verb_hitl.get("ok") and (verb_hitl.get("entry") or verb_hitl.get("duplicate")):
                return {
                    "ok": True,
                    "reply": verb_hitl.get("reply")
                    or "Candidate lexique créée (verbe manquant).",
                    "lexicon_hitl": verb_hitl,
                    "deterministic": True,
                }
        except Exception:
            pass

    # Errance ciblée : « explore le sujet X »
    if intent == "EXPLORE_SUJETS":
        from exploration import engine as exploration_engine

        sujets = payload.get("sujets") or []
        if isinstance(sujets, str):
            sujets = [sujets]
        st = exploration_engine.set_sujets(list(sujets))
        if not st.get("active"):
            st = exploration_engine.start(sujets=list(sujets))
        labels = ", ".join(st.get("sujets") or []) or "(aucun)"
        return {
            "ok": True,
            "reply": (
                f"Errance recentrée sur : {labels}. "
                f"{st.get('total_remaining', 0)} fichier(s) restant(s) "
                f"dans le périmètre "
                f"({st.get('total_discovered', 0)} découvert(s))."
            ),
            "exploration": st,
            "deterministic": True,
        }

    # Renommage / rattachement conversation
    if intent == "RENAME_CONVERSATION":
        from session.history import update_conversation

        sid = payload.get("session_id")
        title = (payload.get("title") or "").strip()
        if not sid:
            return {
                "ok": False,
                "reply": "Session inconnue — impossible de renommer.",
                "deterministic": True,
            }
        if not title:
            return {
                "ok": False,
                "reply": "Indique le nouveau titre : « renomme la conversation en … ».",
                "deterministic": True,
            }
        res = update_conversation(sid, title=title)
        if not res.get("ok"):
            return {
                "ok": False,
                "reply": res.get("error") or "Renommage impossible.",
                "deterministic": True,
            }
        return {
            "ok": True,
            "reply": f"Conversation renommée : « {title} ».",
            "session": res.get("data"),
            "deterministic": True,
        }

    if intent == "ATTACH_CONVERSATION":
        from session.history import update_conversation

        sid = payload.get("session_id")
        pid = payload.get("project_id")
        if not sid:
            return {
                "ok": False,
                "reply": "Session inconnue — impossible de rattacher.",
                "deterministic": True,
            }
        if not pid:
            return {
                "ok": False,
                "reply": (
                    "Aucun projet actif. Active un projet dans Workspace → Projet, "
                    "puis dis « ajoute cette conversation au projet »."
                ),
                "deterministic": True,
            }
        res = update_conversation(sid, project_id=str(pid))
        if not res.get("ok"):
            return {
                "ok": False,
                "reply": res.get("error") or "Rattachement impossible.",
                "deterministic": True,
            }
        return {
            "ok": True,
            "reply": "Conversation rattachée au projet actif.",
            "session": res.get("data"),
            "deterministic": True,
        }

    # Assistante — brouillon mail / confirmation / prospection
    if intent == "DRAFT_MAIL":
        from session.assist import build_mail_draft

        return build_mail_draft(
            message,
            user_id=user_id,
            project_id=payload.get("project_id"),
        )

    if intent == "CONFIRM_MAIL":
        from session.assist import confirm_mail_send

        return confirm_mail_send(
            user_id=user_id,
            message=message,
            project_id=payload.get("project_id"),
        )

    if intent == "MAIL_TRIAGE":
        from session.mail_triage import format_triage_reply, run_triage

        res = run_triage(user_id, force=True)
        return {
            "ok": bool(res.get("ok")),
            "reply": format_triage_reply(res),
            "triage": res,
            "plan": res.get("plan"),
            "deterministic": True,
            **({} if res.get("ok") else {"error": res.get("error")}),
        }

    if intent == "MAIL_FOLLOW":
        from memory.mail_threads import (
            due_relances,
            format_due_reply,
            list_threads,
            sync_replies,
        )

        sync = sync_replies(user_id)
        replied_rows = sync.get("data") or []
        parts: list[str] = []
        if replied_rows:
            bits = [
                f"{r.get('subject')} ({r.get('reply_from') or 'réponse'})"
                for r in replied_rows[:4]
            ]
            parts.append(
                f"{len(replied_rows)} nouvelle{'s' if len(replied_rows) > 1 else ''} "
                f"réponse{'s' if len(replied_rows) > 1 else ''} : " + "; ".join(bits) + "."
            )

        due = due_relances(user_id)
        if due.get("count"):
            parts.append(format_due_reply(due))

        if parts:
            return {
                "ok": True,
                "reply": " ".join(parts),
                "relances": due,
                "sync": sync,
                "deterministic": True,
            }

        listed = list_threads(user_id, limit=8)
        rows = listed.get("data") or []
        if not rows:
            return {
                "ok": True,
                "reply": "Aucun fil mail suivi pour l'instant. Envoie un brouillon pour en ouvrir un.",
                "threads": listed,
                "sync": sync,
                "deterministic": True,
            }
        bits = [
            f"{r.get('subject')} → {r.get('to_addr') or r.get('to')} "
            f"[{r.get('statut')}]"
            for r in rows[:5]
        ]
        return {
            "ok": True,
            "reply": "Fils suivis : " + "; ".join(bits) + ".",
            "threads": listed,
            "relances": due,
            "sync": sync,
            "deterministic": True,
        }

    if intent == "PROSPECT":
        from session.assist import prospect_assist

        return prospect_assist(user_id, message)

    # Exploration web → liste de besoins d'outils (sans bruter le graphe)
    try:
        from world.tool_explore import explore_tool_needs, is_tool_explore_utterance

        if is_tool_explore_utterance(message):
            res = explore_tool_needs(user_id, max_propose=6)
            return {
                "ok": bool(res.get("ok")),
                "reply": res.get("reply") or "exploration terminée",
                "tool_explore": res,
                "deterministic": True,
                **({} if res.get("ok") else {"error": res.get("error")}),
            }
    except Exception:
        pass

    # Demande d'outil explicite (Sindia → Cursor)
    try:
        from world.tool_request import handle_utterance, is_tool_request_utterance

        if is_tool_request_utterance(message):
            res = handle_utterance(user_id, message)
            return {
                "ok": bool(res.get("ok")),
                "reply": res.get("reply") or res.get("error") or "demande enregistrée",
                "tool_request": res.get("data") or res,
                "deterministic": True,
                **({} if res.get("ok") else {"error": res.get("error")}),
            }
    except Exception:
        pass

    # Reprise HITL tableur (ex. réponse « Priorité » après ask_user)
    try:
        from tools.sheet_query import peek_pending_sheet, resume_sheet_filter_answer

        sid = str((payload or {}).get("session_id") or "").strip()
        if sid and peek_pending_sheet(sid) and intent != "SHEET_QUERY":
            resumed = resume_sheet_filter_answer(user_id, sid, message or "")
            if resumed is not None:
                return resumed
    except Exception:
        pass

    # Tableur déterministe : propose filtre (LLM borné aux en-têtes) + sheet_query
    if intent == "SHEET_QUERY":
        import re as _re

        from tools.sheet_query import (
            propose_sheet_filter,
            set_pending_sheet,
            sheet_query,
        )

        msg = str(message or payload.get("content") or "")
        m_file = _re.search(
            r"(?i)(?:\[joint:\s*([^|\]]+)|fichier\s+(\S+\.(?:xlsx|xlsm|csv|tsv))"
            r"|(/[\w./\- éèêëàâä ]+\.(?:xlsx|xlsm|csv|tsv)))",
            msg,
        )
        fichier = ""
        if m_file:
            fichier = (m_file.group(1) or m_file.group(2) or m_file.group(3) or "").strip()
        document_id = None
        m_id = _re.search(r"(?i)id\s*=\s*([0-9a-f-]{8,})", msg)
        if m_id:
            document_id = m_id.group(1)
            if not fichier:
                try:
                    from memory.documents import resolve_document_path

                    resolved = resolve_document_path(user_id, document_id)
                    if resolved.get("ok"):
                        fichier = str(resolved.get("path") or "")
                        if not fichier:
                            fichier = str(resolved.get("filename") or "")
                except Exception:
                    pass
        if not fichier and not document_id:
            return {
                "ok": False,
                "reply": "Indique le fichier tableur (chemin ou pièce jointe).",
                "deterministic": True,
            }
        prop = propose_sheet_filter(
            user_id,
            fichier=fichier,
            demande=msg,
            document_id=document_id,
        )
        if not prop.get("ok"):
            sid = str((payload or {}).get("session_id") or "").strip()
            if prop.get("ask_user") and sid:
                set_pending_sheet(
                    sid,
                    {
                        "user_id": user_id,
                        "fichier": fichier,
                        "document_id": document_id,
                        "headers": prop.get("headers") or [],
                        "demande": msg,
                    },
                )
            return {
                "ok": False,
                "reply": prop.get("reply") or prop.get("error") or "filtre impossible",
                "headers": prop.get("headers"),
                "ask_user": prop.get("ask_user"),
                "deterministic": True,
            }
        res = sheet_query(
            user_id,
            fichier=fichier,
            filtre=prop.get("filtre") or {},
            export_name="extrait_tableur.md",
            document_id=document_id,
        )
        out = {
            "ok": bool(res.get("ok")),
            "reply": res.get("reply")
            or res.get("error")
            or "export tableur",
            "path": res.get("path"),
            "n": res.get("n"),
            "filtre": prop.get("filtre"),
            "ask_user": res.get("ask_user"),
            "deterministic": True,
            **({} if res.get("ok") else {"error": res.get("error")}),
        }
        if res.get("document_id"):
            out["document_id"] = res["document_id"]
        return out

    # Phase 15 — plan dynamique HITL (LLM, sans templates)
    if intent == "PLANIFY":
        from world.plan import format_plan_reply, propose_plan
        from world.plan_generate import parse_doc_hints

        goal = payload.get("goal") or payload.get("content") or message
        doc_hints = {}
        if payload.get("document_id"):
            doc_hints["document_id"] = str(payload["document_id"]).strip()
        if payload.get("filename") or payload.get("title"):
            doc_hints["filename"] = str(
                payload.get("filename") or payload.get("title") or ""
            ).strip()
        # Marqueurs [joint:…] dans le message / goal
        parsed = parse_doc_hints(str(goal), doc_hints or None)
        if message and message != goal:
            parsed = parse_doc_hints(str(message), parsed)
        res = propose_plan(
            user_id, str(goal), doc_hints=parsed or None
        )
        return {
            "ok": bool(res.get("ok")),
            "reply": format_plan_reply(res),
            "plan": res.get("data") or res,
            "deterministic": True,
            **({} if res.get("ok") else {"error": res.get("error")}),
        }

    # Lucidité — registre des faiblesses (uid session uniquement)
    if intent == "SELF_WEAKNESSES":
        from self_improve.weaknesses import format_weaknesses_chat_reply

        reply = format_weaknesses_chat_reply(str(user_id))
        return {
            "ok": True,
            "reply": reply,
            "deterministic": True,
        }

    # L2 — lexiques (édition / décision) : gabarit, uid session uniquement
    if intent in ("LEXICON_EDIT", "LEXICON_DECIDE"):
        from core.lexicon_commands import handle_lexicon_intent, lexicon_commands_allowed

        raw = message or payload.get("text") or payload.get("content") or ""
        if not lexicon_commands_allowed(str(raw)):
            return {
                "ok": False,
                "reply": (
                    "Commande de lexique refusée : message issu d'un document, "
                    "d'un outil ou d'un flux non humain."
                ),
                "deterministic": True,
                "error": "lexicon_flow_refuse",
            }
        return handle_lexicon_intent(str(user_id), intent, payload or {})

    # Objectifs du jour + plans HITL pending (lecture seule)
    if intent == "DAY_STATUS":
        from world.day_status import format_day_status

        return {
            "ok": True,
            "reply": format_day_status(user_id),
            "deterministic": True,
        }

    # État du monde numérique (DigitalState s_t)
    if intent == "WORLD_STATUS":
        from world.world_status import format_world_status

        return {
            "ok": True,
            "reply": format_world_status(user_id),
            "deterministic": True,
        }

    # Roadmap technique plan-world-model (pas les plans HITL)
    if intent == "WORLD_MODEL_PLAN":
        from world.world_status import format_world_model_plan

        return {
            "ok": True,
            "reply": format_world_model_plan(user_id),
            "deterministic": True,
        }

    # Tickets Texer assignés (MCP list_tasks)
    if intent == "MY_TICKETS":
        from world.texer_tasks import format_my_texer_tasks

        return {
            "ok": True,
            "reply": format_my_texer_tasks(user_id),
            "deterministic": True,
        }

    # Errance web : « explore https://… » / collage d'URL
    if intent == "EXPLORE_WEB":
        from exploration import engine as exploration_engine
        from exploration.web_wander import extract_urls_from_text

        urls = payload.get("urls") or []
        if isinstance(urls, str):
            urls = [urls]
        if not urls:
            urls = extract_urls_from_text(
                str(payload.get("content") or message or "")
            )
        st = exploration_engine.add_web_links(list(urls), start_if_idle=True)
        added = int(st.get("links_added") or 0)
        web = st.get("web") or {}
        return {
            "ok": True,
            "reply": (
                f"{added} lien(s) ajouté(s) à l'errance web "
                f"({web.get('pending', 0)} en file, "
                f"{web.get('done', 0)} déjà lus). "
                "Je parcours les pages et j'extrais des faits sourcés."
            ),
            "exploration": st,
            "deterministic": True,
        }

    decision = route_task(intent, payload)
    if not decision["ok"]:
        err = decision.get("message") or decision.get("error") or "routage refusé"
        return {
            **decision,
            "reply": narrate(
                message,
                task=None,
                result={"ok": False, "error": err},
            ),
        }

    task = decision["task"]
    args = decision["args"] or {}

    if task is None:
        # Offre Codeur.com → analyse Texer + brouillon (graphe prioritaire)
        try:
            from world.codeur_offer import analyze_and_reply_codeur

            codeur = analyze_and_reply_codeur(message, user_id=user_id)
            if codeur and codeur.get("reply"):
                return codeur
        except Exception:
            pass

        # Offre collée + « écris une réponse » → LLM traducteur ancré sur le graphe
        try:
            from world.offer_reply import compose_offer_reply

            offer = compose_offer_reply(message, user_id=user_id)
            if offer and offer.get("reply"):
                return offer
        except Exception:
            pass

        memory_facts: list[dict] = []
        try:
            from world.graph_prior import seed_recall_message

            recall_q = seed_recall_message(message, history)
        except Exception:
            recall_q = message
        try:
            hit = recall_memory(user_id=user_id, query=recall_q)
            if hit.get("ok"):
                memory_facts = list(hit.get("data") or [])[:4]
        except Exception:
            memory_facts = []

        # Graphe d'abord (recall_lines : instances/pairs avant walk profil)
        memory_facts = _graph_context(user_id, recall_q) + memory_facts
        try:
            from world.graph_prior import walk_profile_for_message

            # Walk profil en complément (sans écraser les faits recall déjà en tête)
            existing = {
                (f.get("content") or "").casefold()
                for f in memory_facts
                if isinstance(f, dict)
            }
            for row in walk_profile_for_message(user_id, recall_q, limit=8):
                c = (row.get("content") or "").strip()
                if c and c.casefold() not in existing:
                    memory_facts.append({**row, "content": c, "source": "graphe"})
        except Exception:
            pass
        # Capteurs / état machine : en queue, budget serré — ne pas noyer le graphe
        try:
            from world.state import context_lines_for_recall

            sensors = context_lines_for_recall(user_id, recall_q)[:3]
            memory_facts = memory_facts + sensors
        except Exception:
            pass
        # Prior code (snippets / faits code:* / leçons) si la question y touche
        try:
            low = (message or "").casefold()
            if any(
                k in low
                for k in (
                    "code",
                    "fonction",
                    "fichier",
                    "python",
                    "snippet",
                    "projet",
                    "patch",
                    "module",
                )
            ):
                from world.code_prior import recall_code_lines

                memory_facts = recall_code_lines(user_id, message) + memory_facts
        except Exception:
            pass

        if _AUTO_INFER:
            for tool in _triggered_of_message(user_id, message, payload):
                memory_facts.append(
                    {
                        "content": f"(déclencheur appris : l'outil {tool} est "
                        "autorisé pour ce genre de sujet)",
                        "source": "graphe",
                    }
                )

        # chitchat filtre déjà les faits SQL non ancrés
        # project_id LLM : ContextVar (conversations.project_id), pas le payload client
        # Graphe / SQL d'abord : les capteurs ne doivent pas monopoliser le plafond
        return chitchat(
            message,
            user_id=user_id,
            history=history,
            memory_facts=memory_facts[:28],
        )

    return _run_tool(task, args, message)
