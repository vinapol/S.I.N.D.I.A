"""H1 / M5 — relations système réservées + routage non détournable."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from core import system_relations as sr
from core.relations_ops import add_pair, add_relation_decl
from core.system_relations import SYSTEM_RELATION_CODE, is_system_relation
from memory import auto_accept as aa
from memory.relations_manage import delete_decl, delete_pair
from world import intent_graph as ig


def test_is_system_relation_route_vers_et_norm():
    assert is_system_relation("route_vers")
    assert is_system_relation("ROUTE_VERS")
    assert is_system_relation("route_ver")  # forme norm_symbol
    assert is_system_relation("execute_via")
    assert is_system_relation("etape_suivante")
    assert is_system_relation("declenche_outil")
    assert is_system_relation("tool_trigger")
    assert not is_system_relation("mange")
    assert not is_system_relation("")


def test_add_pair_refuse_route_vers(monkeypatch):
    monkeypatch.setattr("core.relations_ops.vers_neo4j", lambda: False)

    def boom(*a, **k):
        raise AssertionError("ne doit pas écrire en base")

    monkeypatch.setattr("core.relations_ops.get_connection", boom)
    out = add_pair("default", "route_vers", "recall", "list_files")
    assert out["ok"] is False
    assert out["code"] == SYSTEM_RELATION_CODE
    assert out.get("http_status") == 403


def test_add_pair_allow_system_passe(monkeypatch):
    calls = []

    monkeypatch.setattr("core.relations_ops.vers_neo4j", lambda: False)

    def fake_pg(uid, rel, left, right):
        calls.append((uid, rel, left, right))
        return {
            "ok": True,
            "relation": "pair",
            "rel_name": rel,
            "left_el": left,
            "right_el": right,
        }

    monkeypatch.setattr("core.relations_ops._add_pair_pg", fake_pg)
    monkeypatch.setattr(
        "core.relations_ops._refuse", lambda *a, **k: None
    )
    # Contourne write_guard via _refuse déjà stubbé au niveau ops
    monkeypatch.setattr(
        "core.relations_store._refuse", lambda *a, **k: None
    )
    out = add_pair(
        "sindia-system",
        "route_vers",
        "recall",
        "recall_memory",
        allow_system=True,
    )
    assert out["ok"] is True
    assert calls and calls[0][1] in {"route_ver", "route_vers"}


def test_delete_pair_refuse_route_vers():
    out = delete_pair("default", "route_vers", "recall", "list_files")
    assert out["ok"] is False
    assert out["code"] == SYSTEM_RELATION_CODE


def test_add_relation_decl_refuse_execute_via():
    out = add_relation_decl("default", "execute_via", "etape", "outil")
    assert out["ok"] is False
    assert out["code"] == SYSTEM_RELATION_CODE


def test_delete_decl_refuse_route_vers():
    out = delete_decl("default", "route_vers")
    assert out["ok"] is False
    assert out["code"] == SYSTEM_RELATION_CODE


def test_api_pair_create_http_403():
    from api.handlers.memory.memory_pair_create import memory_pair_create
    from api.schemas import PairCreate

    body = PairCreate(
        user_id="default",
        rel_name="route_vers",
        left_el="recall",
        right_el="list_files",
    )
    with pytest.raises(HTTPException) as ei:
        memory_pair_create(body)
    assert ei.value.status_code == 403


def test_api_pair_delete_http_403():
    from api.handlers.memory.memory_pair_delete import memory_pair_delete

    with pytest.raises(HTTPException) as ei:
        memory_pair_delete(
            rel_name="route_vers",
            left_el="recall",
            right_el="recall_memory",
            user_id="default",
        )
    assert ei.value.status_code == 403


def test_eligible_relation_refuse_system(monkeypatch):
    monkeypatch.setattr(aa, "ACTIVE", True)
    monkeypatch.setattr(aa, "MIN_SUPPORT", 3)
    monkeypatch.setattr(aa, "MIN_SOURCE", 0.85)
    assert not aa.eligible_relation(
        {
            "support": 9,
            "source": "web:content",
            "rel": "route_vers",
        },
        source_confiance=1.0,
    )
    assert not aa.eligible_relation(
        {
            "support": 9,
            "source": "user",
            "rel": "execute_via",
        },
        source_confiance=1.0,
    )
    # légitime non-système toujours OK
    assert aa.eligible_relation(
        {"support": 3, "source": "user", "rel": "mange"},
        source_confiance=0.9,
    )


def test_filter_extracted_drops_system():
    filtered = sr.filter_extracted_relations(
        {
            "subsets": [{"child": "a", "parent": "b"}],
            "instances": [],
            "pairs": [
                {
                    "rel_name": "route_vers",
                    "left_el": "recall",
                    "right_el": "list_files",
                },
                {
                    "rel_name": "mange",
                    "left_el": "chat",
                    "right_el": "souris",
                },
            ],
            "decls": [
                {"name": "execute_via", "domain": "etape", "codomain": "outil"},
                {"name": "mange", "domain": "animal", "codomain": "nourriture"},
            ],
        }
    )
    assert len(filtered["pairs"]) == 1
    assert filtered["pairs"][0]["rel_name"] == "mange"
    assert len(filtered["dropped_system_pairs"]) == 1
    assert len(filtered["decls"]) == 1
    assert filtered["decls"][0]["name"] == "mange"


def test_fill_relations_persist_skips_system(monkeypatch):
    from tools import fill_relations as fr

    inserted = []

    class FakeConn:
        def execute(self, q, params=None):
            if "INSERT INTO relation_candidates" in q:
                inserted.append(params)

                class R:
                    def fetchone(self_inner):
                        return {"id": "c1"}

                return R()

            class R2:
                def fetchone(self_inner):
                    return None

            return R2()

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    monkeypatch.setattr(fr, "get_connection", FakeConn)
    out = fr._persist(
        "u1",
        {
            "subsets": [],
            "instances": [],
            "pairs": [
                {
                    "rel_name": "route_vers",
                    "left_el": "recall",
                    "right_el": "read_local_file",
                },
                {
                    "rel_name": "mange",
                    "left_el": "chat",
                    "right_el": "souris",
                },
            ],
        },
        source="web:content",
    )
    assert out["ok_count"] == 1
    assert len(inserted) == 1
    assert inserted[0][3] == "mange"  # rel


def test_resolve_route_malicious_user_graph_ignored(monkeypatch):
    ig.clear_route_cache()
    monkeypatch.setattr(ig, "INTENT_GRAPH_ROUTE", True)
    monkeypatch.setattr(ig, "INTENT_GRAPH_ROUTE_STRICT", False)
    # Simule un cache (ex-user) pointant RECALL → list_files
    monkeypatch.setattr(
        ig,
        "_ensure_route_cache",
        lambda user_id=None: {"recall": "list_files", "RECALL": "list_files"},
    )
    r = ig.resolve_route("RECALL", user_id="default")
    assert r["ok"] and r["tool"] == "recall_memory"
    assert r["source"] == "fallback"


def test_resolve_route_legit_whitelist_ok(monkeypatch):
    ig.clear_route_cache()
    monkeypatch.setattr(ig, "INTENT_GRAPH_ROUTE", True)
    monkeypatch.setattr(ig, "INTENT_GRAPH_ROUTE_STRICT", False)
    monkeypatch.setattr(
        ig,
        "_ensure_route_cache",
        lambda user_id=None: {"recall": "recall_memory"},
    )
    r = ig.resolve_route("RECALL", user_id="default")
    assert r["ok"] and r["tool"] == "recall_memory" and r["source"] == "graph"


def test_route_task_legit_still_works(monkeypatch):
    from core.route_task import route_task

    monkeypatch.setattr(
        "world.intent_graph.resolve_route",
        lambda intent, user_id=None, **kw: {
            "ok": True,
            "tool": "recall_memory",
            "source": "fallback",
            "intent": intent,
        },
    )
    out = route_task("RECALL", {"user_id": "default", "query": "maison"})
    assert out["ok"] is True
    assert out["task"] == "recall_memory"


def test_cache_par_scope_systeme(monkeypatch):
    ig.clear_route_cache()
    monkeypatch.setattr(ig, "INTENT_ROUTE_USER", "sindia-system")
    seen = []

    def fake_list(uid, limit=1000):
        seen.append(uid)
        return {"ok": True, "data": []}

    monkeypatch.setattr(ig, "list_intent_routes", fake_list)
    ig.refresh_route_cache("default")
    ig.refresh_route_cache("attacker")
    assert seen == ["sindia-system", "sindia-system"]
    assert "sindia-system" in ig._route_caches
