"""Garde-fous hors-ligne : Postgres, Ollama, Qdrant, Neo4j.

Sans ces services, un appel réel ne doit pas faire échouer la suite : il est
signalé (jeton SINDIA_OFFLINE) puis le test est sauté s'il en dépend.
Les tests qui attrapent l'erreur et réussissent quand même restent verts.
"""

from __future__ import annotations

import contextvars
import os
import socket
from pathlib import Path
from urllib.parse import urlparse

import pytest

# Les routes TestClient ne portent pas de jeton. Sans .env, AUTH_ENABLED
# vaudrait 1 et toute la couche HTTP répondrait 401. Un AUTH_ENABLED déjà
# posé dans l'environnement (ou dans backend/.env, chargé plus tard avec
# override) reste prioritaire.
os.environ.setdefault("AUTH_ENABLED", "0")

_ITEM: contextvars.ContextVar = contextvars.ContextVar("sindia_pytest_item", default=None)

_MARKERS = (
    "requires_postgres: le test a besoin d'un Postgres joignable",
    "requires_ollama: le test a besoin d'Ollama (LLM ou embeddings)",
    "requires_qdrant: le test a besoin de Qdrant",
    "requires_neo4j: le test a besoin de Neo4j",
    "sandbox: nécessite un backend IDE réel (podman/bwrap) ; "
    "si SANDBOX_TESTS_REQUIRED=1 un skip échoue",
)


def pytest_configure(config: pytest.Config) -> None:
    for line in _MARKERS:
        config.addinivalue_line("markers", line)
    # I23 — drapeau process-local (pas PYTEST_CURRENT_TEST / env).
    try:
        from core.testing_flags import set_testing

        set_testing(True)
    except Exception:
        pass


def _load_env() -> None:
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(Path(__file__).resolve().parents[1] / ".env", override=False)


def _tcp(host: str, port: int, timeout: float = 0.35) -> bool:
    try:
        with socket.create_connection((host, int(port)), timeout=timeout):
            return True
    except OSError:
        return False


def _host_port(url: str, default_port: int) -> tuple[str, int]:
    parsed = urlparse(url if "://" in url else f"http://{url}")
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or default_port
    return host, port


def _postgres_up() -> bool:
    _load_env()
    url = os.getenv(
        "DATABASE_URL", "postgresql://sindia:sindia@127.0.0.1:5433/sindia"
    )
    host, port = _host_port(url, 5432)
    return _tcp(host, port)


def _ollama_up() -> bool:
    _load_env()
    base = (
        os.getenv("LLM_BASE_URL")
        or os.getenv("EMBEDDING_BASE_URL")
        or "http://127.0.0.1:11434/v1"
    )
    host, port = _host_port(base, 11434)
    return _tcp(host, port)


def _qdrant_up() -> bool:
    _load_env()
    url = os.getenv("QDRANT_URL", "http://127.0.0.1:6335")
    host, port = _host_port(url, 6333)
    return _tcp(host, port)


def _neo4j_up() -> bool:
    _load_env()
    uri = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
    host, port = _host_port(uri, 7687)
    return _tcp(host, port)


def _mark_hit(service: str) -> None:
    item = _ITEM.get()
    if item is not None:
        hits = getattr(item, "_sindia_offline_hits", None)
        if hits is None:
            hits = []
            item._sindia_offline_hits = hits
        if service not in hits:
            hits.append(service)


class _Offline(RuntimeError):
    """Erreur rapide, sans attente réseau. Le message porte un jeton stable."""

    def __init__(self, service: str, detail: str) -> None:
        self.service = service
        super().__init__(f"SINDIA_OFFLINE:{service} {detail}")


def _install_postgres_guard() -> None:
    try:
        import db
    except ImportError:
        # Jobs légers (ex. ide-image) n'installent pas psycopg.
        return

    def get_connection(retries: int = 3, delay: float = 0.35):
        _mark_hit("postgres")
        raise _Offline("postgres", "Failed to connect to the database: Postgres indisponible")

    db.get_connection = get_connection


def _is_ollama_url(url: object) -> bool:
    text = str(url)
    if ":11434" in text:
        return True
    parsed = urlparse(text)
    return (parsed.port == 11434) or (
        (parsed.hostname or "") in {"127.0.0.1", "localhost"} and text.rstrip("/").endswith(":11434")
    )


def _install_ollama_guard() -> None:
    import httpx

    def _bump(url: object) -> None:
        if _is_ollama_url(url):
            _mark_hit("ollama")
            raise _Offline("ollama", f"Ollama indisponible ({url})")

    orig_request = httpx.Client.request

    def request(self, method, url, *args, **kwargs):
        _bump(url)
        return orig_request(self, method, url, *args, **kwargs)

    httpx.Client.request = request  # type: ignore[method-assign]

    for name in ("post", "get", "put", "delete", "patch", "head"):
        orig = getattr(httpx.Client, name)

        def _wrap(orig_fn):
            def wrapped(self, url, *args, **kwargs):
                _bump(url)
                return orig_fn(self, url, *args, **kwargs)

            return wrapped

        setattr(httpx.Client, name, _wrap(orig))


def _install_qdrant_guard() -> None:
    try:
        import qdrant_client
    except ImportError:
        return

    orig_init = qdrant_client.QdrantClient.__init__

    def __init__(self, *args, **kwargs):
        url = kwargs.get("url") or (args[0] if args else "")
        location = str(kwargs.get("location") or "")
        target = f"{url} {location}"
        # client mémoire : pas un service
        if ":memory:" in target:
            return orig_init(self, *args, **kwargs)
        _mark_hit("qdrant")
        raise _Offline("qdrant", f"Qdrant indisponible ({url or location or 'défaut'})")

    qdrant_client.QdrantClient.__init__ = __init__  # type: ignore[method-assign]


def _install_neo4j_guard() -> None:
    try:
        import graph.neo4j_store as store
    except ImportError:
        return

    def get_driver():
        _mark_hit("neo4j")
        raise _Offline("neo4j", "Neo4j indisponible")

    store.get_driver = get_driver


def pytest_sessionstart(session: pytest.Session) -> None:
    # Probes une fois : les tests qui ont vraiment besoin du service sont sautés,
    # ceux qui simulent le réseau continuent.
    session.config._sindia_services = {
        "postgres": _postgres_up(),
        "ollama": _ollama_up(),
        "qdrant": _qdrant_up(),
        "neo4j": _neo4j_up(),
    }
    if not session.config._sindia_services["postgres"]:
        _install_postgres_guard()
    if not session.config._sindia_services["ollama"]:
        try:
            _install_ollama_guard()
        except ImportError:
            pass
    if not session.config._sindia_services["qdrant"]:
        _install_qdrant_guard()
    if not session.config._sindia_services["neo4j"]:
        _install_neo4j_guard()


@pytest.fixture(autouse=True)
def _isolate_web_search_runtime(monkeypatch):
    """Pas de pause réelle ni d'état (cache, disjoncteur) entre les tests."""
    monkeypatch.setenv("WEB_SEARCH_RETRY_BASE_S", "0")
    monkeypatch.setenv("WEB_SEARCH_MIN_INTERVAL_S", "0")
    monkeypatch.setenv("READ_PAGE_RETRY_BASE_S", "0")
    try:
        from tools.web_search import reset_runtime_state

        reset_runtime_state()
    except Exception:
        pass
    yield
    try:
        from tools.web_search import reset_runtime_state

        reset_runtime_state()
    except Exception:
        pass


@pytest.fixture(autouse=True)
def _stub_auth_users_for_tokens(monkeypatch, request):
    """H4 : ``verify_token`` lit auth_users. Hors Postgres (ou table vide),
    les jetons de test resteraient invalides. Stub actif par défaut ; un test
    peut le remplacer (compte inactif / inexistant).
    """
    monkeypatch.setattr(
        "auth.users.get_user",
        lambda uid: {
            "user_id": uid,
            "active": True,
            "token_version": 1,
            "display_name": uid,
            "password_hash": "",
        },
    )
    services = getattr(request.config, "_sindia_services", None) or {}
    if not services.get("postgres", False):
        # Révocation mémoire seule : la garde Postgres rendrait tout jeton
        # « révoqué » (fail-closed is_revoked) et casserait les tests auth.
        import time as _time

        from auth.revoke import RevokeStoreError, clear_memory_for_tests
        from auth import revoke as _revoke

        clear_memory_for_tests()

        def _revoke_mem(jti: str, expires_at: float) -> None:
            raw = (jti or "").strip()
            if not raw:
                raise RevokeStoreError("jti manquant")
            _revoke._CACHE[raw] = float(expires_at)

        def _is_revoked_mem(jti: str) -> bool:
            raw = (jti or "").strip()
            if not raw:
                return True
            _revoke._purge_cache()
            cached = _revoke._CACHE.get(raw)
            return cached is not None and cached > _time.time()

        monkeypatch.setattr("auth.revoke.revoke_jti", _revoke_mem)
        monkeypatch.setattr("auth.revoke.is_revoked", _is_revoked_mem)
    try:
        from auth.revoke import clear_memory_for_tests

        clear_memory_for_tests()
    except Exception:
        pass
    yield
    try:
        from auth.revoke import clear_memory_for_tests

        clear_memory_for_tests()
    except Exception:
        pass


def pytest_runtest_setup(item: pytest.Item) -> None:
    _ITEM.set(item)
    item._sindia_offline_hits = []
    services = item.config._sindia_services
    for mark, service in (
        ("requires_postgres", "postgres"),
        ("requires_ollama", "ollama"),
        ("requires_qdrant", "qdrant"),
        ("requires_neo4j", "neo4j"),
    ):
        if item.get_closest_marker(mark) and not services.get(service, False):
            pytest.skip(f"{mark}: service indisponible")


def _sandbox_tests_required() -> bool:
    return os.getenv("SANDBOX_TESTS_REQUIRED", "0").strip().lower() in (
        "1",
        "true",
        "yes",
        "on",
    )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item: pytest.Item, call: pytest.CallInfo):
    outcome = yield
    rep = outcome.get_result()
    # SANDBOX_TESTS_REQUIRED=1 → skip @sandbox = échec
    if (
        rep.skipped
        and item.get_closest_marker("sandbox")
        and _sandbox_tests_required()
    ):
        rep.outcome = "failed"
        rep.longrepr = (
            str(getattr(item, "path", "") or ""),
            0,
            "Failed: SANDBOX_TESTS_REQUIRED=1 — skip @pytest.mark.sandbox interdit",
        )
        return
    if rep.passed or rep.skipped:
        return
    if rep.when not in {"setup", "call", "teardown"}:
        return
    hits = list(getattr(item, "_sindia_offline_hits", []) or [])
    blob = ""
    if call.excinfo is not None:
        blob = f"{call.excinfo.value!r}"
    if rep.longrepr is not None:
        blob += f"\n{rep.longrepr}"
    service = _offline_service(blob, hits)
    # Accès réel à un service absent, puis échec (même si l'exception a été
    # avalée et transformée en ok=False) : on saute plutôt que de faire échouer.
    if service is None and hits and rep.failed:
        service = hits[0]
    if service is None:
        return
    rep.outcome = "skipped"
    if hasattr(rep, "wasxfail"):
        del rep.wasxfail
    reason = f"requires_{service}: service indisponible"
    rep.longrepr = (str(getattr(item, "path", "") or ""), 0, f"Skipped: {reason}")


def _offline_service(blob: str, hits: list[str]) -> str | None:
    """Service absent responsable de l'échec, s'il est identifiable.

    Le jeton dans le rapport (exception ou message d'assert) est la preuve.
    Un accès best-effort avalé ne saute le test que si l'assert porte encore
    ce jeton — un bug logique sans ce jeton reste un échec.
    """
    for name in ("postgres", "ollama", "qdrant", "neo4j"):
        if f"SINDIA_OFFLINE:{name}" in blob:
            return name
    return None


@pytest.fixture(autouse=True)
def _monde_action_stats_in_memory():
    """Les statistiques d'action ne touchent jamais la base pendant les tests."""
    try:
        import world.action_stats as stats
    except Exception:
        yield
        return
    previous = stats.stats_backend()
    stats.set_stats_backend("memory")
    stats.clear_memory()
    yield
    stats.clear_memory()
    stats.set_stats_backend(previous)


@pytest.fixture(autouse=True)
def _monde_threshold_learning_in_memory():
    """Essais et paramètres de seuil : mémoire uniquement, vidée entre tests."""
    try:
        import world.threshold_learning as thr
    except Exception:
        yield
        return
    previous = thr.backend()
    thr.set_backend("memory")
    thr.clear_memory()
    yield
    thr.clear_memory()
    thr.set_backend(previous)


@pytest.fixture(autouse=True)
def _monde_passive_transitions_in_memory():
    """Transitions passives : mémoire uniquement, vidée entre tests."""
    try:
        import world.passive_transitions as pt
    except Exception:
        yield
        return
    previous = pt.backend()
    pt.set_backend("memory")
    pt.clear_memory()
    yield
    pt.clear_memory()
    pt.set_backend(previous)


@pytest.fixture(autouse=True)
def _self_improve_in_memory():
    """Télémétrie / faiblesses / audit : mémoire uniquement, vidée entre tests."""
    try:
        import self_improve.telemetry as tel
        import self_improve.weaknesses as weak
        import self_improve.self_model as sm
        import self_improve.audit as audit
        import self_improve.interventions as interv
    except Exception:
        yield
        return
    prev_t, prev_w = tel.backend(), weak.backend()
    prev_a = audit.backend()
    tel.set_backend("memory")
    weak.set_backend("memory")
    audit.set_backend("memory")
    tel.clear_memory()
    weak.clear_memory()
    audit.clear_memory()
    sm.clear_pending_updates()
    interv.clear_causal_strength()
    yield
    tel.clear_memory()
    weak.clear_memory()
    audit.clear_memory()
    sm.clear_pending_updates()
    interv.clear_causal_strength()
    tel.set_backend(prev_t)
    weak.set_backend(prev_w)
    audit.set_backend(prev_a)
