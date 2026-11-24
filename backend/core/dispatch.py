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
from core.tool_triggers import AUTO_SAFE_TOOLS, auto_args_for, deduce_tools
from input.chitchat import chitchat
from input.narrate import _plage, narrate
from memory.recall_memory import recall_memory
from tools.inference_tools import derive_graph
from tools.registry import get_tool, is_enabled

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

_CHAIN_BUDGET = 2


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
    d = derive_graph(args.get("user_id", "moise"), cap=None, new_only=False)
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


def _run_chain(task: str, result: dict, args: dict) -> dict:
    """Exécute les étapes déduites par plan_next (déterministe, sans boucle)."""
    # dédoublonnage par (tool, args) : le même tool peut revenir avec d'autres args
    seen: set[tuple[str, str]] = {(task, "")}
    for _ in range(_CHAIN_BUDGET):
        if not result.get("ok"):
            break
        candidates = plan_next(task, result)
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
        if fn is None:
            break
        sargs = {"user_id": args.get("user_id", "moise"), **(step.get("args") or {})}
        res = fn(**prepare_args(step["task"], sargs))
        seen.add((step["task"], json.dumps(step.get("args") or {}, sort_keys=True)))

        entry: dict = {"tool": step["task"], "ok": bool(res.get("ok"))}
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
        if not entry["ok"] and step["task"] != "read_page":
            break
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
    user_id = args.get("user_id", "moise")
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
    """Faits du graphe dérivé pertinents pour le message (rien → liste vide)."""
    if not _AUTO_INFER:
        return []
    d = derive_graph(user_id, cap=500, new_only=False)
    if not d.get("ok"):
        return []

    tokens = {norm_symbol(w) for w in re.split(r"\W+", message or "")}
    tokens.discard("")
    if not tokens:
        return []

    def relevant(row) -> bool:
        return any(norm_symbol(s) in tokens for s in row)

    lines = [
        {"content": f"{el} est un(e) {s} (vérifié par le graphe)"}
        for el, s in d.get("instances") or []
        if relevant((el, s))
    ]
    lines += [
        {"content": f"{child} est une sous-catégorie de {parent} (vérifié par le graphe)"}
        for child, parent in d.get("subsets") or []
        if relevant((child, parent))
    ]
    lines += [
        {"content": f"{l} et {r} sont liés ({rel}) (vérifié par le graphe)"}
        for rel, l, r in d.get("pairs") or []
        if relevant((l, r))
    ]
    lines += [
        {"content": f"{l} n'est pas {r} (négation explicite)"}
        for kind, l, r in d.get("negatives") or []
        if kind == "not_instance" and relevant((l, r))
    ]
    lines += [
        {"content": f"{l} n'est pas {r} (négation explicite)"}
        for kind, l, r in d.get("negatives") or []
        if kind == "not_subset" and relevant((l, r))
    ]
    return lines[:6]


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
    user_id = args.get("user_id", "moise")
    tools = _triggered_of_message(user_id, user_message, args)
    if not tools:
        return result

    already_run = {c.get("tool") for c in result.get("chain") or [] if isinstance(c, dict)}
    executed: list[str] = []
    available_not_run: list[str] = []
    for tool in tools:
        if tool in already_run:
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
            res = t_fn(**prepare_args(tool, {"user_id": user_id, **t_args}))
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
        return {
            "ok": False,
            "reply": narrate(
                user_message,
                task=task,
                result={"ok": False, "error": f"outil inconnu: {task}"},
            ),
        }

    call_args = prepare_args(task, args)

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
        _inject_graph_facts(result, query, call_args.get("user_id", "moise"))

    if _AUTO_INFER and task != "suggest_tools":
        result = _run_triggered_tools(result, call_args, user_message)

    # Données brutes + voix naturelle
    spoken = narrate(user_message, task=task, result=result)
    out = dict(result)
    out["reply"] = spoken
    return out


_CODE_SNIPPET_ASK = re.compile(
    r"(?i)\b("
    r"montre|donn(?:e|er)|affiche|code|fonction|snippet|"
    r"comment\s+(?:tu|on)|impl[eé]ment|"
    r"tri(?:er|s)?|occurrences?|aplatir|palindrome|premier|"
    r"inverser|extraire|compter"
    r")\b"
)


def _reply_from_snippet(snip: dict) -> str:
    """Réponse déterministe à partir d'un snippet prouvé par exécution."""
    sujet = snip.get("sujet") or "code"
    desc = (snip.get("description") or "").strip()
    code = (snip.get("code") or "").strip()
    lines = [
        f"Snippet validé par exécution (Niveau 2 — sujet : {sujet}).",
        "",
    ]
    if desc:
        lines.append(desc)
        lines.append("")
    lines.append("```python")
    lines.append(code)
    lines.append("```")
    return "\n".join(lines)


def dispatch(
    intent: str,
    payload: dict,
    message: str,
    history: list[dict[str, Any]] | None = None,
) -> dict:
    user_id = payload.get("user_id", "moise")

    # Priorité : snippets de code prouvés (N2) avant le LLM générique
    if intent in {"CHITCHAT", "RECALL"} and message and _CODE_SNIPPET_ASK.search(message):
        try:
            from exploration.snippet_store import find_matching_snippets

            hits = find_matching_snippets(user_id, message, limit=1, min_score=2)
            if hits:
                return {
                    "ok": True,
                    "reply": _reply_from_snippet(hits[0]),
                    "source": "exploration:level2",
                    "snippet_id": hits[0].get("id"),
                    "deterministic": True,
                }
        except Exception:
            pass

    if intent == "CHITCHAT" and _PERSONAL_RECALL.search(message or ""):
        intent = "RECALL"
        payload = {**payload, "query": payload.get("query") or message}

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
        memory_facts: list[dict] = []
        try:
            hit = recall_memory(user_id=user_id, query=message)
            if hit.get("ok"):
                memory_facts = list(hit.get("data") or [])[:4]
        except Exception:
            memory_facts = []

        memory_facts = _graph_context(user_id, message) + memory_facts

        if _AUTO_INFER:
            for tool in _triggered_of_message(user_id, message, payload):
                memory_facts.append(
                    {
                        "content": f"(déclencheur appris : l'outil {tool} est "
                        "autorisé pour ce genre de sujet)"
                    }
                )

        return chitchat(
            message,
            user_id=user_id,
            history=history,
            memory_facts=memory_facts[:8],
        )

    return _run_tool(task, args, message)
