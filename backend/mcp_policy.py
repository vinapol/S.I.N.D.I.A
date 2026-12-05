"""Garde MCP : l'API HTTP ne crée ni ne modifie un serveur.

Une commande stdio enregistrée via POST /mcp/servers est sondée dès
l'enregistrement et s'exécute donc sur l'hôte. Les serveurs se déclarent
dans backend/mcp_servers.json, édité localement, pas par un client HTTP.
"""

from __future__ import annotations

from pathlib import Path

API_MCP_MUTATION_DETAIL = (
    "Création et modification de serveurs MCP via l'API refusées. "
    "Déclarez le serveur dans backend/mcp_servers.json (édité localement). "
    "Aucune commande stdio n'est lancée depuis une requête."
)

# Exécutables acceptés dans mcp_servers.json. Un shell ou « python -c » ne l'est pas.
_STDIO_ALLOW = frozenset(
    {"npx", "npm", "uvx", "uv", "node", "deno", "bun", "python", "python3", "docker"}
)
_SHELLS = frozenset(
    {
        "sh",
        "bash",
        "dash",
        "zsh",
        "ksh",
        "fish",
        "ash",
        "busybox",
        "cmd",
        "powershell",
        "pwsh",
    }
)
_EVAL_FLAGS = frozenset({"-c", "-lc", "-e", "--eval", "--command"})
_INTERPRETERS = frozenset({"python", "python3", "node", "deno", "bun"})


def _exe_name(command: str) -> str:
    name = Path(command).name.lower()
    return name[:-4] if name.endswith(".exe") else name


def reject_stdio_command(commande: list) -> str | None:
    """None si la commande peut être lancée, sinon la raison du refus."""
    if not commande or not isinstance(commande, list) or not isinstance(commande[0], str):
        return "commande stdio vide"
    exe = _exe_name(commande[0].strip())
    if not exe:
        return "commande stdio vide"
    if exe in _SHELLS:
        return f"interpréteur de shell refusé ({exe})"
    if exe not in _STDIO_ALLOW:
        return f"exécutable non allowlisté ({exe})"
    args = [a for a in commande[1:] if isinstance(a, str)]
    if exe in _INTERPRETERS and any(arg in _EVAL_FLAGS for arg in args):
        return "option d'évaluation refusée (-c / -e)"
    return None
