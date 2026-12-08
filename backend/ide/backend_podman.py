"""Backend podman — profil durci, réseau off, pas de privileged / keep-id."""

from __future__ import annotations

import math
import shutil
import subprocess
import time
import uuid
from typing import Any

from ide import config
from ide.backend_base import ExecBackend
from ide.paths import PathError, ensure_workspace_dir, resolve_in_workspace, validate_slug
from ide.quota import quota_snapshot
from ide.types import error_result, make_result

# Interdits explicites (ne jamais ajouter) :
# - --userns=keep-id
# - --privileged
# - montage du socket podman


def container_name_for(slug: str, suffix: str | None = None) -> str:
    """Nom unique ``sindia-ide-<slug>-<uuid>`` (DNS-safe)."""
    safe = validate_slug(slug).replace("_", "-")
    token = (suffix or uuid.uuid4().hex)[:12]
    return f"sindia-ide-{safe}-{token}"


def _podman_container_exists(name: str, *, timeout: float = 5.0) -> bool:
    """True si un conteneur portant exactement ``name`` existe encore."""
    if not name:
        return False
    try:
        proc = subprocess.run(
            ["podman", "container", "exists", name],
            capture_output=True,
            timeout=timeout,
            check=False,
        )
        return proc.returncode == 0
    except Exception:  # noqa: BLE001
        return False


def podman_rm_force(
    name: str,
    *,
    timeout: float = 10.0,
    retries: int = 3,
    retry_sleep_s: float = 0.25,
) -> None:
    """Arrêt/nettoyage forcé — utilisé après timeout ou stop explicite.

    Retries avec ``podman kill`` puis ``rm -f``, et vérifie que le
    conteneur a disparu (évite les orphelins si ``rm`` est trop tôt).
    """
    if not name:
        return
    attempts = max(1, int(retries))
    for attempt in range(attempts):
        try:
            if attempt > 0:
                subprocess.run(
                    ["podman", "kill", name],
                    capture_output=True,
                    timeout=timeout,
                    check=False,
                )
            subprocess.run(
                ["podman", "rm", "-f", name],
                capture_output=True,
                timeout=timeout,
                check=False,
            )
        except Exception:  # noqa: BLE001
            pass
        if not _podman_container_exists(name, timeout=min(5.0, timeout)):
            return
        if attempt + 1 < attempts:
            time.sleep(retry_sleep_s)


class PodmanBackend(ExecBackend):
    name = "podman"

    def __init__(self, image: str | None = None) -> None:
        try:
            self.image = config.resolve_ide_image(image)
        except ValueError:
            # Conservé pour status/probe ; exec refusera via resolve.
            self.image = (image or config.IDE_IMAGE or config.DEFAULT_IDE_IMAGE).strip()

    def _base_run_args(
        self,
        ws_host: str,
        *,
        name: str | None = None,
        network: str = "none",
    ) -> list[str]:
        mem = f"{int(config.IDE_MEMORY_MB)}m"
        args = [
            "podman",
            "run",
            "--pull=never",
            "--rm",
            "--network",
            network if network else "none",
            "--read-only",
            "--cap-drop",
            "ALL",
            "--security-opt",
            "no-new-privileges",
            "--pids-limit",
            str(int(config.IDE_PIDS)),
            "--memory",
            mem,
            "--cpus",
            str(config.IDE_CPUS),
            "-v",
            f"{ws_host}:/ws:rw",
            "--tmpfs",
            "/tmp:rw,size=64m",
            "-e",
            "PATH=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin",
            "-e",
            "HOME=/ws/.home",
            "-e",
            "LANG=C.UTF-8",
            "-w",
            "/ws",
        ]
        if name:
            # Après 'run' : --name avant les autres options (--pull reste juste après run)
            insert_at = args.index("--pull=never") + 1
            args[insert_at:insert_at] = ["--name", name]
        return args

    def exec(
        self,
        slug: str,
        argv: list[str],
        *,
        cwd: str = ".",
        stdin: str | None = None,
        timeout_s: float | None = None,
        env: dict[str, str] | None = None,
        network: str = "none",
    ) -> dict[str, Any]:
        t0 = time.monotonic()
        name = container_name_for(slug)
        try:
            if not shutil.which("podman"):
                return error_result("podman introuvable", duration_ms=_ms(t0))
            if not argv:
                return error_result("argv vide", duration_ms=_ms(t0))
            try:
                self.image = config.resolve_ide_image(self.image)
            except ValueError as exc:
                return error_result(str(exc), duration_ms=_ms(t0))
            ws = ensure_workspace_dir(slug)
            # Valide cwd relatif (anti-escape) sans l'utiliser côté hôte pour exec
            try:
                resolve_in_workspace(slug, cwd or ".", must_exist=False)
            except PathError as exc:
                return error_result(str(exc), duration_ms=_ms(t0))

            container_cwd = "/ws" if (cwd or ".") in (".", "", "/") else f"/ws/{cwd.lstrip('/')}"
            # Runtime : none. pasta uniquement via exec_npm_ci (+ proxy filtrant).
            net = "pasta" if network == "pasta" else "none"
            cmd = self._base_run_args(str(ws.resolve()), name=name, network=net)
            if env:
                for k, v in env.items():
                    cmd.extend(["-e", f"{k}={v}"])
            # Pendant npm ci (pasta) : écrase .npmrc workspace (Ultron).
            if net == "pasta":
                try:
                    npmrc = ws / ".npmrc"
                    if npmrc.exists() or npmrc.is_symlink():
                        cmd.extend(["-v", "/dev/null:/ws/.npmrc:ro"])
                except OSError:
                    pass

            timeout = (
                float(timeout_s)
                if timeout_s is not None
                else float(config.IDE_EXEC_TIMEOUT_S)
            )
            timeout = min(timeout, float(config.IDE_EXEC_TIMEOUT_S))
            # Runtime kill même si le client Python meurt / TimeoutExpired
            # arrive avant le nettoyage.
            runtime_timeout = max(1, int(math.ceil(timeout)) + 1)
            cmd.extend(["--timeout", str(runtime_timeout)])
            cmd.extend(["-w", container_cwd, self.image, *([str(a) for a in argv])])

            run_kwargs: dict[str, Any] = {
                "capture_output": True,
                "text": True,
                "timeout": timeout,
                "check": False,
            }
            if stdin is None:
                run_kwargs["stdin"] = subprocess.DEVNULL
            else:
                run_kwargs["input"] = stdin
            try:
                proc = subprocess.run(cmd, **run_kwargs)
            except subprocess.TimeoutExpired as exc:
                podman_rm_force(name)
                return make_result(
                    status="error",
                    exit_code=None,
                    stdout=_trunc(_as_str(exc.stdout)),
                    stderr=_trunc(_as_str(exc.stderr) or "timeout"),
                    duration_ms=_ms(t0),
                    quota=quota_snapshot(ws),
                    error="timeout",
                    container_name=name,
                )
            except OSError as exc:
                podman_rm_force(name)
                return error_result(
                    f"podman run échoué: {exc}",
                    duration_ms=_ms(t0),
                    quota=quota_snapshot(ws),
                )

            return make_result(
                status="ok" if proc.returncode == 0 else "error",
                exit_code=proc.returncode,
                stdout=_trunc(proc.stdout or ""),
                stderr=_trunc(proc.stderr or ""),
                duration_ms=_ms(t0),
                quota=quota_snapshot(ws),
                error=None if proc.returncode == 0 else f"exit {proc.returncode}",
                container_name=name,
            )
        except Exception as exc:  # noqa: BLE001
            podman_rm_force(name)
            return error_result(str(exc), duration_ms=_ms(t0))

    def search(
        self,
        slug: str,
        pattern: str,
        *,
        path: str = ".",
        max_hits: int = 200,
    ) -> dict[str, Any]:
        # rg uniquement via podman exec/run — pas de rg hôte vers /ws
        rel = (path or ".").strip() or "."
        argv = [
            "rg",
            "--line-number",
            "--no-heading",
            "--color",
            "never",
            "-m",
            str(max(1, int(max_hits))),
            pattern,
            rel,
        ]
        return self.exec(slug, argv, cwd=".")

    def exec_npm_ci(
        self,
        slug: str,
        argv: list[str],
        *,
        env: dict[str, str] | None = None,
        timeout_s: float | None = None,
    ) -> dict[str, Any]:
        """Phase install : proxy filtrant registry.npmjs.org via env HTTP(S)_PROXY.

        Architecture (Ultron / choix B — risque résiduel accepté) :
        - proxy HTTP(S) allowlist sur 127.0.0.1 (hôte) ;
        - conteneur en ``--network pasta`` pour joindre ce proxy (gateway) ;
          **pas** de filtrage kernel / CNI : pasta conserve une route hôte/LAN ;
        - ``HTTPS_PROXY`` / ``npm_config_*_proxy`` forcés ; ``NO_PROXY`` vide ;
        - runtime hors install : ``--network none`` (``exec`` par défaut).

        Risque résiduel : un binaire qui **ignore** les variables de proxy
        peut sortir librement via pasta. Atténuations : ``npm ci
        --ignore-scripts``, validation des ``resolved`` (registry.npmjs.org),
        ignore ``.npmrc`` workspace, HITL lié au SHA-256 du lockfile.
        Ne pas prétendre à un réseau « none » ou « filtré au kernel » ici.

        Le proxy refuse tout hôte hors ``registry.npmjs.org`` (CONNECT/GET)
        **uniquement** pour le trafic qui le traverse.
        """
        from ide.filtering_proxy import FilteringProxy
        from ide.proxy_allowlist import NPM_CI_ALLOWLIST, is_npm_ci_url_allowed

        base_env = dict(env or {})
        registry = str(base_env.get("npm_config_registry") or "")
        if not is_npm_ci_url_allowed(registry):
            return error_result(
                "egress npm ci refusé (seul registry.npmjs.org est autorisé)"
            )

        # Vérifie npm dans l'image avant de marquer quoi que ce soit.
        probe = self.exec(
            slug,
            ["sh", "-c", "command -v npm >/dev/null && npm --version"],
            timeout_s=min(30.0, float(timeout_s) if timeout_s else 30.0),
            network="none",
        )
        if not isinstance(probe, dict) or probe.get("status") != "ok":
            return error_result(
                "npm indisponible dans le bac à sable",
                npm_unavailable=True,
                probe=probe if isinstance(probe, dict) else None,
            )

        with FilteringProxy(allowlist=NPM_CI_ALLOWLIST, npm_ci_only=True) as proxy:
            # Gateway hôte visible depuis pasta (pas de LAN libre côté appli :
            # tout HTTP(S) doit passer le proxy filtrant).
            proxy_url = proxy.url
            # Depuis le conteneur pasta, 127.0.0.1 est le conteneur — on expose
            # le proxy via l'IP gateway host.containers.internal uniquement pour
            # le proxy (destinations filtrées ensuite).
            container_proxy = f"http://host.containers.internal:{proxy.port}"
            run_env = {
                **base_env,
                "HTTP_PROXY": container_proxy,
                "HTTPS_PROXY": container_proxy,
                "ALL_PROXY": container_proxy,
                "http_proxy": container_proxy,
                "https_proxy": container_proxy,
                "all_proxy": container_proxy,
                "NO_PROXY": "",
                "no_proxy": "",
                "npm_config_proxy": container_proxy,
                "npm_config_https_proxy": container_proxy,
                "npm_config_noproxy": "",
                "npm_config_userconfig": "/dev/null",
                "npm_config_globalconfig": "/dev/null",
                "NPM_CONFIG_USERCONFIG": "/dev/null",
                "NPM_CONFIG_GLOBALCONFIG": "/dev/null",
                # Garde-fou : n'autorise pas un registry alternatif via env.
                "npm_config_registry": "https://registry.npmjs.org/",
            }
            # pasta: map gateway pour joindre le proxy hôte ; pas d'egress
            # applicatif hors proxy (lockfile pré-validé + proxy deny).
            result = self.exec(
                slug,
                argv,
                env=run_env,
                timeout_s=timeout_s,
                network="pasta",
            )
            out = dict(result) if isinstance(result, dict) else error_result("exec invalide")
            out["network_install"] = "filtering_proxy"
            # Choix B : pasta + proxy env — pas de isolation kernel.
            out["network_install_mode"] = "pasta_proxy_env"
            out["network_residual_risk"] = (
                "pasta_full_egress_if_proxy_ignored"
            )
            out["proxy_url_host"] = proxy_url
            out["proxy_denied"] = list(proxy.denied)
            out["proxy_allowed_count"] = len(proxy.allowed)
            out["install_egress"] = ["registry.npmjs.org"]
            out["network_runtime"] = "none"
            if proxy.denied and out.get("status") == "ok":
                # Des tentatives hors allowlist ont été vues — signaler.
                out["proxy_violations"] = list(proxy.denied)
            return out


def _ms(t0: float) -> int:
    return int((time.monotonic() - t0) * 1000)


def _as_str(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _trunc(text: str) -> str:
    limit = int(config.IDE_OUTPUT_MAX_BYTES)
    raw = text.encode("utf-8", errors="replace")
    if len(raw) <= limit:
        return text
    return raw[:limit].decode("utf-8", errors="replace") + "\n…[truncated]"
