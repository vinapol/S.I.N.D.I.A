"""
Registry des tools SINDIA.

Pour ajouter un tool :
  1. Implémenter la fonction (ex. memory/… ou tools/…).
  2. L’enregistrer dans TOOL_FUNCS.
  3. Déclarer intent + required args + ROUTE dans core/sets.py
     (ROUTE sert au seed graphe ; le runtime résout via route_vers).
  4. Étendre le prompt de input/parse.py (nouveaux symboles).
"""

from __future__ import annotations

import json
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

from memory.create_memory import create_memory as _create_memory_impl
from memory.conflicts import resolve_conflict
from memory.recall_memory import recall_memory


def create_memory(*args: Any, **kwargs: Any) -> dict[str, Any]:
    """Outil LLM : canal forcé ``llm`` — la source client/LLM est ignorée (#45)."""
    kwargs.pop("channel", None)
    return _create_memory_impl(*args, **kwargs, channel="llm")
from documents.structured import (
    apply_structured_document_actions,
    approve_structured_document,
    create_structured_document,
    list_structured_templates,
)
from tools.backup_secrets import backup_sindia_data, secrets_checklist
from tools.document_tools import (
    list_documents_tool,
    read_document_tool,
    save_document_text,
)
from tools.revise_document import revise_structured_document
from tools.fill_relations import fill_relations
from tools.file_ops import create_file, list_files, read_local_file
from tools.sheet_query import propose_sheet_filter, sheet_query
from tools.google_api import (
    agenda_create,
    agenda_list,
    drive_list,
    mail_list,
    mail_send,
    sheets_append,
    sheets_read,
)
from tools.mcp_client import mcp_call, mcp_list
from tools.sysmon import system_snapshot as _system_snapshot


from core.identity import DEFAULT_USER_ID
def system_stats(user_id: str = "") -> dict:
    """État de la machine — wrapper : dispatch injecte user_id (non utilisé)."""
    return _system_snapshot()


def journal_causal(user_id: str = "") -> dict:
    """Journal causal — capteurs + graphe (règles / applications / équiv)."""
    from causality.engine import journal as _causal_journal
    from causality.graph_causal import merge_causal_journals

    uid = user_id or DEFAULT_USER_ID
    sensor = _causal_journal(user_id=uid)
    return merge_causal_journals(sensor, uid)


def world_simulate(
    user_id: str = "",
    text: str | None = None,
    hypothesis: dict | None = None,
    horizon_s: int | None = None,
) -> dict:
    """Phase 12 — simulation « et si… » sans écriture mémoire."""
    from world.simulate import format_simulation_reply, simulate

    res = simulate(
        user_id=user_id or DEFAULT_USER_ID,
        hypothesis=hypothesis,
        text=text,
        horizon_s=horizon_s,
    )
    out = dict(res)
    out["reply"] = format_simulation_reply(res)
    return out


from tools.inference_tools import (
    assert_instance,
    assert_negative,
    assert_pair,
    assert_relation,
    assert_rule,
    assert_set_op,
    assert_subset,
    assert_tool_trigger,
    compute_arith,
    common_sets,
    deduce_membership,
    deduce_pair,
    quant_query,
    suggest_tools,
)
from tools.github_rest import github_rest
from tools.ocr_pdf import ocr_pdf, pdf_adobe
from tools.pdf_invoice import read_pdf_invoice
from tools.generate_invoice import generate_invoice_pdf
from tools.invoice_tools import (
    delete_invoice_draft_tool,
    finalize_invoice_draft_tool,
    generate_avoir_tool,
    get_invoice_tool,
    list_invoices_tool,
    refuse_invoice_delete_tool,
    send_invoice_tool,
)
from tools.prestations import list_prestations
from tools.run_python import run_python
from tools.speech_stt import speech_text, whisper_speech
from tools.weather import weather_free
from tools.research_document import research_and_document
from tools.web_read import read_page, read_site
from tools.web_search import web_search
from tools.notify import desktop_notify, ensure_world_plan
from tools.analyze_image import analyze_image
from tools.cad_tools import (
    cad_backends,
    cad_delete_mesh,
    cad_list_meshes,
    cad_make_box,
    cad_make_bracket,
    cad_mesh_info,
)
from tools.cad_atelier import (
    cad_atelier_backends,
    cad_atelier_export_step,
    cad_atelier_get,
    cad_atelier_list,
    cad_atelier_new,
    cad_atelier_op,
    cad_atelier_set_ops,
    cad_atelier_undo,
)
from world.daily_objectives import ensure_daily_objectives
from world.day_goal import (
    day_goal_status,
    increment_day_goal,
    list_day_opportunities,
    pause_day_goal,
    resume_day_goal,
    set_day_goal,
)
from world.decision import decide_next, decide_status
from world.agent_mode import agent_enable, agent_status, agent_tick_tool
from world.code_forge import (
    propose_code_forge_plan,
    reload_user_tools,
    scaffold_user_tool,
    write_code_plan,
)
from tools.ide_tools import (
    ide_clone_repo,
    ide_diagnostics,
    ide_exec,
    ide_export_patch,
    ide_fs_list,
    ide_fs_patch,
    ide_fs_read,
    ide_fs_search,
    ide_fs_write,
    ide_git,
    ide_install,
    ide_proc_list,
    ide_proc_logs,
    ide_proc_start,
    ide_proc_stop,
    ide_test,
    ide_workspace_create,
    ide_workspace_delete,
    ide_workspace_list,
)

ToolFn = Callable[..., dict[str, Any]]

TOOL_FUNCS: dict[str, ToolFn] = {
    "create_memory": create_memory,
    "recall_memory": recall_memory,
    "assert_subset": assert_subset,
    "assert_instance": assert_instance,
    "assert_set_op": assert_set_op,
    "assert_relation": assert_relation,
    "assert_pair": assert_pair,
    "assert_rule": assert_rule,
    "assert_negative": assert_negative,
    "resolve_conflict": resolve_conflict,
    "quant_query": quant_query,
    "compute_arith": compute_arith,
    "run_python": run_python,
    "assert_tool_trigger": assert_tool_trigger,
    "suggest_tools": suggest_tools,
    "deduce_membership": deduce_membership,
    "deduce_pair": deduce_pair,
    "common_sets": common_sets,
    "read_document": read_document_tool,
    "list_documents": list_documents_tool,
    "save_document_text": save_document_text,
    "create_structured_document": create_structured_document,
    "apply_structured_document_actions": apply_structured_document_actions,
    "approve_structured_document": approve_structured_document,
    "list_structured_templates": list_structured_templates,
    "web_search": web_search,
    "read_page": read_page,
    "read_site": read_site,
    "research_and_document": research_and_document,
    "revise_structured_document": revise_structured_document,
    "secrets_checklist": secrets_checklist,
    "backup_sindia_data": backup_sindia_data,
    "agenda_list": agenda_list,
    "agenda_create": agenda_create,
    "mail_list": mail_list,
    "mail_send": mail_send,
    "drive_list": drive_list,
    "sheets_read": sheets_read,
    "sheets_append": sheets_append,
    "fill_relations": fill_relations,
    "create_file": create_file,
    "read_local_file": read_local_file,
    "sheet_query": sheet_query,
    "propose_sheet_filter": propose_sheet_filter,
    "read_pdf_invoice": read_pdf_invoice,
    "generate_invoice_pdf": generate_invoice_pdf,
    "list_invoices": list_invoices_tool,
    "get_invoice": get_invoice_tool,
    "finalize_invoice_draft": finalize_invoice_draft_tool,
    "generate_avoir": generate_avoir_tool,
    "send_invoice": send_invoice_tool,
    "delete_invoice_draft": delete_invoice_draft_tool,
    "refuse_invoice_delete": refuse_invoice_delete_tool,
    "list_prestations": list_prestations,
    "ocr_pdf": ocr_pdf,
    "pdf_adobe": pdf_adobe,
    "github_rest": github_rest,
    "weather_free": weather_free,
    "whisper_speech": whisper_speech,
    "speech_text": speech_text,
    "list_files": list_files,
    "mcp_list": mcp_list,
    "mcp_call": mcp_call,
    "system_stats": system_stats,
    "journal_causal": journal_causal,
    "world_simulate": world_simulate,
    "desktop_notify": desktop_notify,
    "ensure_world_plan": ensure_world_plan,
    "ensure_daily_objectives": ensure_daily_objectives,
    "set_day_goal": set_day_goal,
    "increment_day_goal": increment_day_goal,
    "day_goal_status": day_goal_status,
    "list_day_opportunities": list_day_opportunities,
    "pause_day_goal": pause_day_goal,
    "resume_day_goal": resume_day_goal,
    "decide_next": decide_next,
    "decide_status": decide_status,
    "agent_tick": agent_tick_tool,
    "agent_status": agent_status,
    "agent_enable": agent_enable,
    "write_code_plan": write_code_plan,
    "scaffold_user_tool": scaffold_user_tool,
    "propose_code_forge_plan": propose_code_forge_plan,
    "reload_user_tools": reload_user_tools,
    "analyze_image": analyze_image,
    "cad_backends": cad_backends,
    "cad_list_meshes": cad_list_meshes,
    "cad_make_box": cad_make_box,
    "cad_make_bracket": cad_make_bracket,
    "cad_mesh_info": cad_mesh_info,
    "cad_delete_mesh": cad_delete_mesh,
    "cad_atelier_backends": cad_atelier_backends,
    "cad_atelier_new": cad_atelier_new,
    "cad_atelier_get": cad_atelier_get,
    "cad_atelier_list": cad_atelier_list,
    "cad_atelier_op": cad_atelier_op,
    "cad_atelier_undo": cad_atelier_undo,
    "cad_atelier_set_ops": cad_atelier_set_ops,
    "cad_atelier_export_step": cad_atelier_export_step,
    "ide_workspace_create": ide_workspace_create,
    "ide_workspace_list": ide_workspace_list,
    "ide_workspace_delete": ide_workspace_delete,
    "ide_fs_list": ide_fs_list,
    "ide_fs_read": ide_fs_read,
    "ide_fs_write": ide_fs_write,
    "ide_fs_patch": ide_fs_patch,
    "ide_fs_search": ide_fs_search,
    "ide_exec": ide_exec,
    "ide_test": ide_test,
    "ide_diagnostics": ide_diagnostics,
    "ide_git": ide_git,
    "ide_proc_start": ide_proc_start,
    "ide_proc_stop": ide_proc_stop,
    "ide_proc_list": ide_proc_list,
    "ide_proc_logs": ide_proc_logs,
    "ide_install": ide_install,
    "ide_export_patch": ide_export_patch,
    "ide_clone_repo": ide_clone_repo,
}


def get_tool(name: str) -> ToolFn | None:
    return TOOL_FUNCS.get(name)


def list_tools() -> list[str]:
    return sorted(TOOL_FUNCS)


# --- Catalogue lisible + activation/désactivation persistée ---

TOOL_META: dict[str, str] = {
    "create_memory": "Enregistrer un fait en mémoire (Postgres)",
    "recall_memory": "Retrouver des faits en mémoire (Postgres + RAG)",
    "assert_subset": "Déclarer un sous-ensemble (A ⊆ B)",
    "assert_instance": "Déclarer un élément dans un ensemble (x ∈ A)",
    "assert_set_op": "Définir un ensemble par opération (∪ ∩ ∖ ×)",
    "assert_relation": "Déclarer une relation R ⊆ A × B",
    "assert_pair": "Ajouter une paire (a, b) à une relation",
    "assert_rule": "Règle si/alors (tous les X sont Y, sauf Z)",
    "assert_negative": "Négation explicite (x ∉ A, A ⊄ B)",
    "resolve_conflict": "Trancher un conflit de mémoire depuis la conversation (« garde X » / « c'est faux, X »)",
    "quant_query": "Quantificateurs ∃ / ∀ / cardinal sur un ensemble",
    "compute_arith": "Calcul arithmétique sûr (+ − × ÷ % **)",
    "run_python": "Exécution Python via IDE sandbox si activé, sinon désactivée sur l'hôte",
    "assert_tool_trigger": "Lier un sujet à un outil local (« quand je parle de X, consulte mon agenda »)",
    "suggest_tools": "Déduire les outils utilisables selon le message",
    "deduce_membership": "Déduire un ∈ via la clôture du graphe",
    "deduce_pair": "Déduire une paire via la clôture du graphe",
    "common_sets": "Ensembles communs / plus petit ancêtre commun de deux éléments",
    "read_document": "Lire un document indexé",
    "list_documents": "Lister les documents indexés",
    "save_document_text": "Sauvegarder un texte comme document",
    "create_structured_document": "Créer un document structuré XML (CR, spec, note, brief, rapport, offre, checklist, RFC, présentation, …) → MD/HTML/PPTX/DOCX/PDF (+ agenda/plans)",
    "apply_structured_document_actions": "Appliquer les <action> d'un XML (agenda et/ou plans HITL)",
    "approve_structured_document": (
        "Approuver un plan HITL structured_docs (persiste le XML stocké)"
    ),
    "list_structured_templates": "Lister les templates XML structurés disponibles",
    "web_search": "Recherche web (Serper/Brave, fallback DuckDuckGo)",
    "read_page": "Lire le texte complet d'une page web",
    "read_site": "Lire un site (home + pages about/product same-origin)",
    "research_and_document": (
        "Recherche web (+ pages) → document structuré sourcé "
        "(research-notes / brief / rapport / présentation) → MD/HTML/PPTX/PDF"
    ),
    "revise_structured_document": (
        "Réviser un doc/PPTX : slide N, ton plus court, thème, layout — sans re-recherche"
    ),
    "secrets_checklist": "Checklist secrets / chemins .env (sans valeurs)",
    "backup_sindia_data": "Export chiffré data/factures/.env redacté (Fernet)",
    "agenda_list": "Google Agenda — événements à venir",
    "agenda_create": "Google Agenda — créer un événement",
    "mail_list": "Gmail — derniers mails / recherche",
    "mail_send": "Gmail — envoyer un mail",
    "drive_list": "Google Drive — lister les fichiers",
    "sheets_read": "Google Sheets — lire un classeur",
    "sheets_append": "Google Sheets — ajouter des lignes",
    "fill_relations": "Remplir les relations depuis un texte",
    "create_file": "Créer/écrire un fichier sur le disque",
    "read_local_file": "Lire un fichier du disque",
    "sheet_query": "Filtrer un tableur (xlsx/csv) et exporter un .md",
    "propose_sheet_filter": "Traduire une demande en filtre tableur (en-têtes réels)",
    "read_pdf_invoice": "Lire une facture PDF (texte + montant/date/n°)",
    "generate_invoice_pdf": "Générer une facture PDF (TJM / lignes / mentions FR)",
    "list_invoices": "Lister les factures du registre (n°, client, montants)",
    "finalize_invoice_draft": "Finaliser un brouillon BR-… en facture FAC-… immuable",
    "generate_avoir": "Émettre un avoir (annulation) sans supprimer la facture",
    "send_invoice": "Envoyer une facture/avoir/brouillon par mail (PDF joint)",
    "delete_invoice_draft": "Supprimer un brouillon BR-… uniquement",
    "refuse_invoice_delete": "Refuser la suppression d'une facture émise (immuable)",
    "get_invoice": "Retrouver une facture par n° (FAC-…)",
    "list_prestations": "Lister les prestations facturables (choix pour facture)",
    "ocr_pdf": "OCR / extraction texte d'un PDF (pypdf + tesseract si dispo)",
    "pdf_adobe": "PDF local type Adobe OCR (sans cloud Adobe)",
    "github_rest": "GitHub REST — lister / lire / chercher des issues",
    "weather_free": "Météo gratuite (Open-Meteo) pour une ville",
    "whisper_speech": "Speech-to-text Whisper (API ou CLI)",
    "speech_text": "Speech-to-text générique (même moteur que Whisper)",
    "list_files": "Lister un dossier du disque",
    "mcp_list": "Lister les serveurs MCP configurés et leurs outils",
    "mcp_call": "Exécuter un outil d'un serveur MCP",
    "system_stats": "État de la machine (CPU, RAM, disque, charge)",
    "journal_causal": "Journal causal — règles, prédictions (verdict), actions en attente",
    "world_simulate": "Simuler une hypothèse (et si…) sans écrire en mémoire",
    "desktop_notify": "Notification bureau (toast / notify-send)",
    "ensure_world_plan": "Plan HITL (déduplique si déjà pending)",
    "ensure_daily_objectives": "Pack d'objectifs du jour (business + auto-amélioration + veille)",
    "set_day_goal": "Pose un mandat de journée (exploration web continue + inbox)",
    "increment_day_goal": "Affine le mandat actif (ajoute topics / sources)",
    "day_goal_status": "Statut du mandat + aperçu inbox opportunités",
    "list_day_opportunities": "Liste les opportunités trouvées pour le mandat",
    "pause_day_goal": "Met le mandat en pause",
    "resume_day_goal": "Reprend le mandat et recentre l'exploration",
    "decide_next": "Autonomie : observe l'état, choisit 1 action (safe/HITL)",
    "decide_status": "Dernière décision DecideNext + observation",
    "agent_tick": "Mode agent borné : DecideNext + auto-exec plans allowlistés",
    "agent_status": "Statut mode agent (scopes, quota, dernier tick)",
    "agent_enable": "Active/coupe le mode agent (scopes optionnels)",
    "write_code_plan": "Écrire un plan de code markdown (data/code_plans)",
    "scaffold_user_tool": "Déposer une demande d'outil HITL (tool_request, pas de hot-reload)",
    "propose_code_forge_plan": "Plan de code + demande d'outil HITL (Cursor via PR)",
    "reload_user_tools": "Désactivé — hot-reload tools/user retiré (S0)",
    "analyze_image": "Vision : labels d'une image/obs → faits ou candidates HITL",
    "cad_backends": "État backends CAD (trimesh / cadquery)",
    "cad_list_meshes": "CAD : lister les pièces dans ~/.sindia/meshes",
    "cad_make_box": "CAD : générer une boîte/plaque paramétrique (STL)",
    "cad_make_bracket": "CAD : générer une équerre L paramétrique (STL)",
    "cad_mesh_info": "CAD : bbox / volume d'un mesh STL/OBJ/PLY",
    "cad_delete_mesh": "CAD : supprimer une pièce (mesh_id ou path)",
    "cad_atelier_backends": "Atelier CAD : état CadQuery + ops dispo",
    "cad_atelier_new": "Atelier : nouvelle pièce (box/bracket) avec historique d'ops",
    "cad_atelier_get": "Atelier : lire une pièce + stack d'ops",
    "cad_atelier_list": "Atelier : lister les pièces modelées",
    "cad_atelier_op": "Atelier : sketch/pad/cut, booléens, extrude, fillet, hole…",
    "cad_atelier_undo": "Atelier : annuler la dernière op",
    "cad_atelier_set_ops": "Atelier : remplacer/tronquer l'historique d'ops",
    "cad_atelier_export_step": "Atelier : exporter STEP",
    "ide_workspace_create": "IDE : créer un workspace sandbox",
    "ide_workspace_list": "IDE : lister les workspaces",
    "ide_workspace_delete": "IDE : supprimer un workspace (HITL)",
    "ide_fs_list": "IDE : lister un répertoire du workspace",
    "ide_fs_read": "IDE : lire un fichier du workspace",
    "ide_fs_write": "IDE : écrire un fichier du workspace",
    "ide_fs_patch": "IDE : appliquer un unified diff",
    "ide_fs_search": "IDE : chercher dans le workspace",
    "ide_exec": "IDE : exécuter une commande sandboxée",
    "ide_test": "IDE : lancer les tests du workspace",
    "ide_diagnostics": "IDE : diagnostics / linters",
    "ide_git": "IDE : git local (status/diff/commit/…)",
    "ide_proc_start": "IDE : démarrer un processus long",
    "ide_proc_stop": "IDE : arrêter un processus",
    "ide_proc_list": "IDE : lister les processus",
    "ide_proc_logs": "IDE : logs d'un processus",
    "ide_install": "IDE : installer des paquets (HITL + allowlist)",
    "ide_export_patch": "IDE : exporter un patch git (HITL, drapeaux sensibles)",
    "ide_clone_repo": "IDE : cloner URL/bundle dans un workspace (HITL réseau)",
}

_STATE_PATH_DEFAULT = str(Path(__file__).parent.parent / "data" / "tools_state.json")


def _state_path() -> Path:
    return Path(os.getenv("TOOLS_STATE_FILE") or _STATE_PATH_DEFAULT)


def _read_state() -> dict[str, bool]:
    try:
        raw = json.loads(_state_path().read_text())
        return {k: bool(v) for k, v in raw.items() if k in TOOL_FUNCS}
    except Exception:
        return {}


def is_enabled(name: str) -> bool:
    """Un tool absent de l'état sauvegardé est activé par défaut."""
    return _read_state().get(name, True)


def set_enabled(name: str, enabled: bool) -> dict[str, Any]:
    if name not in TOOL_FUNCS:
        return {"ok": False, "error": f"outil inconnu: {name}"}
    state = _read_state()
    state[name] = bool(enabled)
    try:
        _state_path().parent.mkdir(parents=True, exist_ok=True)
        _state_path().write_text(json.dumps(state, indent=2, sort_keys=True))
    except Exception as e:
        return {"ok": False, "error": f"sauvegarde impossible: {e}"}
    return {"ok": True, "tool": name, "enabled": bool(enabled)}


def tool_catalog() -> list[dict[str, Any]]:
    state = _read_state()
    return [
        {
            "name": name,
            "description": TOOL_META.get(name, ""),
            "enabled": state.get(name, True),
        }
        for name in sorted(TOOL_FUNCS)
    ]
