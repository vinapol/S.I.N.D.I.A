"""Passerelle MCP (Model Context Protocol) pour SINDIA.

Configure des serveurs MCP locaux dans backend/mcp_servers.json :

    {
      "défaut_timeout_s": 60,
      "serveurs": {
        "fetch":    {"commande": ["uvx", "mcp-server-fetch"]},
        "fichiers": {"commande": ["npx", "-y",
                                  "@modelcontextprotocol/server-filesystem",
                                  "/home/moi/Documents"],
                     "env": {}}
      }
    }

Deux tools SINDIA exposent le tout :
  - mcp_list(user_id)                 → serveurs configurés + leurs outils
  - mcp_call(user_id, server, tool,   → exécute un outil MCP
             arguments)

Transports : stdio (commande locale) ou HTTP streamable (`url` + `headers` optionnels).
Un process / session MCP par appel : simple, sans état caché.
Les headers d'un serveur déclaré dans le fichier peuvent référencer une
variable d'env allowlistée pour un hôte précis, par exemple
``${GITHUB_MCP_PAT}`` vers ``api.githubcopilot.com``. Une config écrite par
l'API (``trust_env: false``) n'est jamais expansée : les secrets du
processus ne partent pas vers une URL fournie par le client.
"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

CONFIG_FILE = Path(__file__).parent.parent / "mcp_servers.json"
DEFAULT_TIMEOUT = float(os.getenv("MCP_TIMEOUT", "60"))
_ENV_REF_RE = re.compile(r"\$\{(?:env:)?([A-Za-z_][A-Za-z0-9_]*)\}")


def load_config() -> dict[str, Any]:
    """Lit mcp_servers.json ; {} si absent (aucun serveur)."""
    if not CONFIG_FILE.is_file():
        return {}
    try:
        return json.loads(CONFIG_FILE.read_text())
    except Exception:
        return {}


def _write_config(cfg: dict[str, Any]) -> None:
    CONFIG_FILE.write_text(
        json.dumps(cfg, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


_NAME_RE = re.compile(r"^[A-Za-z0-9_-]{1,40}$")

# ${VAR} n'est résolu que pour ces hôtes, et seulement pour ces noms.
# Tout autre endpoint reçoit le placeholder tel quel (pas la valeur d'env).
_HEADER_ENV_ALLOW: dict[str, frozenset[str]] = {
    "api.githubcopilot.com": frozenset({"GITHUB_MCP_PAT", "GITHUB_TOKEN"}),
    "api.github.com": frozenset({"GITHUB_MCP_PAT", "GITHUB_TOKEN"}),
}


def _allowed_header_env(url: str) -> frozenset[str]:
    host = (urlparse(url or "").hostname or "").lower().rstrip(".")
    return _HEADER_ENV_ALLOW.get(host, frozenset())


def _expand_header_value(value: str, *, allowed: frozenset[str]) -> str:
    """Remplace ${VAR} seulement si le nom est allowlisté pour cet hôte."""

    def repl(m: re.Match[str]) -> str:
        name = m.group(1)
        if name not in allowed:
            return m.group(0)
        return os.environ.get(name, "")

    return _ENV_REF_RE.sub(repl, value)


def _resolve_headers(cfg: dict) -> dict[str, str]:
    raw = cfg.get("headers") or {}
    if not isinstance(raw, dict):
        return {}
    # Absent = fichier local (confiance limitée à l'allowlist).
    # False = config reçue par l'API : aucune lecture de l'environnement.
    trust_env = cfg.get("trust_env", True) is not False
    allowed = _allowed_header_env(str(cfg.get("url") or "")) if trust_env else frozenset()
    out: dict[str, str] = {}
    for k, v in raw.items():
        if not k or v is None:
            continue
        out[str(k)] = _expand_header_value(str(v), allowed=allowed)
    return out


def mcp_servers() -> list[dict[str, Any]]:
    """Config lisible de chaque serveur (sans lancer de process)."""
    serveurs = load_config().get("serveurs") or {}
    return [
        {
            "name": name,
            "commande": scfg.get("commande") or [],
            "url": scfg.get("url"),
            "headers": sorted((scfg.get("headers") or {}).keys()),
            "env": scfg.get("env") or {},
            "timeout": scfg.get("timeout"),
        }
        for name, scfg in serveurs.items()
    ]


def mcp_save(
    name: str,
    commande: list[str] | None = None,
    env: dict | None = None,
    timeout: float | None = None,
    url: str | None = None,
    headers: dict | None = None,
) -> dict:
    """Ajoute ou remplace un serveur dans mcp_servers.json.

    Deux formes acceptées : locale (« commande » = liste de chaînes, transport
    stdio) ou distante (« url » = http(s)://…, transport streamable HTTP).
    """
    name = (name or "").strip()
    if not _NAME_RE.match(name):
        return {"ok": False, "error": "nom invalide (lettres, chiffres, - et _ ; max 40)"}
    scfg: dict[str, Any] = {}
    if url:
        url = str(url).strip()
        if not url.startswith(("http://", "https://")):
            return {"ok": False, "error": "« url » doit commencer par http:// ou https://"}
        scfg["url"] = url
        # Jamais d'expansion d'env pour une config écrite par le code / l'API.
        scfg["trust_env"] = False
        if headers:
            scfg["headers"] = {str(k): str(v) for k, v in headers.items() if str(k)}
    else:
        cmd = [c.strip() for c in (commande or []) if isinstance(c, str) and c.strip()]
        if not cmd:
            return {"ok": False, "error": "fournir « commande » (ex. npx -y …) ou « url » (http://…)"}
        scfg["commande"] = cmd
        if env:
            scfg["env"] = {str(k): str(v) for k, v in env.items() if str(k)}
    try:
        if timeout is not None:
            scfg["timeout"] = max(1.0, float(timeout))
    except (TypeError, ValueError):
        return {"ok": False, "error": "timeout invalide"}
    try:
        cfg = load_config()
        cfg.setdefault("serveurs", {})[name] = scfg
        _write_config(cfg)
    except Exception as e:
        return {"ok": False, "error": f"sauvegarde impossible : {e}"}
    # Cartographie auto → graphe d'outils + triggers lecture
    catalog_out: dict | None = None
    try:
        from world.mcp_catalog import index_mcp_server

        catalog_out = index_mcp_server(name)
    except Exception as e:
        catalog_out = {"ok": False, "error": str(e)}
    return {"ok": True, "server": name, "catalog": catalog_out}


def mcp_delete(name: str) -> dict:
    """Retire un serveur de mcp_servers.json."""
    cfg = load_config()
    serveurs = cfg.get("serveurs") or {}
    if name not in serveurs:
        return {"ok": False, "error": f"serveur « {name} » inconnu"}
    del serveurs[name]
    cfg["serveurs"] = serveurs
    try:
        _write_config(cfg)
    except Exception as e:
        return {"ok": False, "error": f"sauvegarde impossible : {e}"}
    return {"ok": True, "server": name}


def _fmt_exc(exc: BaseException) -> str:
    """Aplatit ExceptionGroup / TaskGroup pour un message actionnable."""
    if isinstance(exc, BaseExceptionGroup):
        parts = [_fmt_exc(e) for e in exc.exceptions]
        return "; ".join(p for p in parts if p) or str(exc)
    cause = getattr(exc, "__cause__", None) or getattr(exc, "__context__", None)
    msg = str(exc).strip() or type(exc).__name__
    if cause and cause is not exc:
        return f"{msg} ({_fmt_exc(cause)})"
    return msg


def mcp_probe(name: str) -> dict:
    """Se connecte à un serveur et retourne ses outils (ou l'erreur)."""
    scfg = (load_config().get("serveurs") or {}).get(name)
    if scfg is None:
        return {"ok": False, "error": f"serveur « {name} » inconnu (mcp_servers.json)"}
    spec, timeout = _resolve_server(name, scfg)
    if spec is None:
        return {"ok": False, "error": str(timeout)}
    try:
        return {
            "ok": True,
            "name": name,
            "tools": asyncio.run(_async_list_tools(spec, timeout)),
        }
    except Exception as e:
        return {"ok": False, "error": _fmt_exc(e)}


def _server_params(name: str, cfg: dict) -> tuple:
    """Serveur stdio : (StdioServerParameters, timeout) ou (None, message d'erreur)."""
    from mcp_policy import reject_stdio_command

    cmd = cfg.get("commande") or cfg.get("command")
    if not cmd or not isinstance(cmd, list) or not cmd[0]:
        return None, f"serveur « {name} » : ni « commande » ni « url » valide dans mcp_servers.json"
    refused = reject_stdio_command([c for c in cmd if isinstance(c, str)])
    if refused:
        return None, f"serveur « {name} » : {refused}"
    from mcp import StdioServerParameters

    if not shutil.which(cmd[0]):
        return None, f"serveur « {name} » : exécutable « {cmd[0]} » introuvable sur le PATH"
    env = cfg.get("env") or None
    params = StdioServerParameters(command=cmd[0], args=[str(a) for a in cmd[1:]], env=env)
    timeout = float(cfg.get("timeout", load_config().get("défaut_timeout_s", DEFAULT_TIMEOUT)))
    return params, timeout


def _resolve_server(name: str, cfg: dict) -> tuple:
    """('stdio', params) ou ('http', {url, headers}) avec timeout, ou (None, erreur)."""
    url = cfg.get("url")
    if url:
        if not isinstance(url, str) or not str(url).strip().startswith(("http://", "https://")):
            return None, f"serveur « {name} » : « url » doit commencer par http:// ou https://"
        timeout = float(cfg.get("timeout", load_config().get("défaut_timeout_s", DEFAULT_TIMEOUT)))
        headers = _resolve_headers(cfg)
        # Bearer vide → erreur claire (PAT manquant)
        auth = headers.get("Authorization") or headers.get("authorization") or ""
        if "Authorization" in (cfg.get("headers") or {}) and not auth.replace("Bearer", "").strip():
            return (
                None,
                f"serveur « {name} » : header Authorization vide "
                "(définis GITHUB_MCP_PAT dans backend/.env puis redémarre l'API)",
            )
        return ("http", {"url": str(url).strip(), "headers": headers}), timeout
    params, timeout = _server_params(name, cfg)
    if params is None:
        return None, timeout
    return ("stdio", params), timeout


async def _async_list_tools(spec: tuple, timeout: float) -> list[dict]:
    from mcp import ClientSession

    async with _open_session(spec) as session:
        await asyncio.wait_for(session.initialize(), timeout)
        res = await asyncio.wait_for(session.list_tools(), timeout)
        return [
            {
                "name": tl.name,
                "description": (tl.description or "").strip(),
            }
            for tl in res.tools
        ]


async def _async_call_tool(spec: tuple, tool: str, arguments: dict, timeout: float) -> dict:
    from mcp import ClientSession

    async with _open_session(spec) as session:
        await asyncio.wait_for(session.initialize(), timeout)
        res = await asyncio.wait_for(
            session.call_tool(tool, arguments or {}), timeout
        )
    textes = [c.text for c in (res.content or []) if getattr(c, "text", None)]
    out: dict[str, Any] = {
        "mcp_is_error": bool(getattr(res, "is_error", False) or getattr(res, "isError", False)),
        "text": "\n".join(t for t in textes if t).strip(),
    }
    structured = getattr(res, "structured_content", None) or getattr(
        res, "structuredContent", None
    )
    if structured:
        out["structured"] = structured
    return out


@asynccontextmanager
async def _open_session(spec: tuple):
    """ClientSession MCP selon le transport ('stdio', params) ou ('http', {url, headers})."""
    from mcp import ClientSession

    kind, payload = spec
    if kind == "http":
        from mcp.client.streamable_http import streamable_http_client

        url = payload["url"] if isinstance(payload, dict) else str(payload)
        headers = payload.get("headers") if isinstance(payload, dict) else None
        # Client dédié : headers d'auth + trust_env=False pour ignorer un
        # HTTP(S)_PROXY local qui sinon bloque (ProxyError 403) des MCP distants.
        # Timeout outil géré par asyncio.wait_for autour de initialize/call_tool.
        import httpx

        http_client = httpx.AsyncClient(headers=headers or None, trust_env=False)
        try:
            async with streamable_http_client(url, http_client=http_client) as streams:
                async with ClientSession(*streams) as session:
                    yield session
        finally:
            await http_client.aclose()
    else:
        from mcp.client.stdio import stdio_client

        async with stdio_client(payload) as streams:
            async with ClientSession(*streams) as session:
                yield session


def mcp_list(user_id: str) -> dict:
    """Liste les serveurs MCP configurés et leurs outils."""
    cfg = load_config()
    serveurs = cfg.get("serveurs") or {}
    if not serveurs:
        return {
            "ok": False,
            "error": "aucun serveur MCP configuré (backend/mcp_servers.json)",
        }
    data, erreurs = [], {}
    for name, scfg in serveurs.items():
        spec, timeout = _resolve_server(name, scfg)
        if spec is None:
            erreurs[name] = timeout
            continue
        try:
            tools = asyncio.run(_async_list_tools(spec, timeout))
            data.append({"server": name, "tools_count": len(tools), "tools": tools})
        except Exception as e:
            erreurs[name] = _fmt_exc(e)
    return {"ok": bool(data), "user_id": user_id, "count": len(data), "data": data, "errors": erreurs}


def mcp_call(user_id: str, server: str, tool: str, arguments: dict | None = None) -> dict:
    """Exécute un outil d'un serveur MCP (process éphémère ou session HTTP)."""
    cfg = load_config()
    serveurs = cfg.get("serveurs") or {}
    scfg = serveurs.get(server)
    if scfg is None:
        return {"ok": False, "error": f"serveur MCP « {server} » inconnu (mcp_servers.json)"}
    spec, timeout = _resolve_server(server, scfg)
    if spec is None:
        return {"ok": False, "error": str(timeout)}
    try:
        res = asyncio.run(_async_call_tool(spec, tool, arguments or {}, timeout))
    except Exception as e:
        return {"ok": False, "error": f"MCP {server}.{tool} : {_fmt_exc(e)}"}
    if res.get("mcp_is_error"):
        return {"ok": False, "error": res.get("text") or "erreur renvoyée par le serveur MCP"}
    return {
        "ok": True,
        "user_id": user_id,
        "server": server,
        "tool": tool,
        "count": 1 if res.get("text") else 0,
        "result": res.get("text") or "",
        "structured": res.get("structured"),
    }
