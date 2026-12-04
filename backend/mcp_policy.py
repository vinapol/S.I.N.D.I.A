"""Garde MCP : l'API HTTP ne crée ni ne modifie un serveur.

Une commande stdio enregistrée via POST /mcp/servers est sondée dès
l'enregistrement et s'exécute donc sur l'hôte. Les serveurs se déclarent
dans backend/mcp_servers.json, édité localement, pas par un client HTTP.
"""

from __future__ import annotations

API_MCP_MUTATION_DETAIL = (
    "Création et modification de serveurs MCP via l'API refusées. "
    "Déclarez le serveur dans backend/mcp_servers.json (édité localement). "
    "Aucune commande stdio n'est lancée depuis une requête."
)
