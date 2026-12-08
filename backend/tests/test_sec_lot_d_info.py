"""Lot D — correctifs Info I2–I24 (non-régression + correctifs)."""

from __future__ import annotations

import json
import os
from pathlib import Path

import pytest


# ---------------------------------------------------------------------------
# I2 / I3
# ---------------------------------------------------------------------------

def test_i2_source_absente_externe():
    from memory.conflicts import _conflict_between, _is_user_source, signature

    assert _is_user_source(None) is False
    assert _is_user_source("") is False
    assert _is_user_source("user") is True
    assert _conflict_between(
        signature("les dauphins sont des mammifères"),
        signature("les dauphins sont des poissons"),
        source_a="user",
        source_b=None,
    )


def test_i3_le_x_attribut_exclusif():
    from memory.conflicts import _conflict_between, signature

    a = signature("mon langage préféré est le python")
    b = signature("mon langage préféré est le rust")
    assert a["verbe"] == "est" and b["verbe"] == "est"
    assert _conflict_between(a, b, source_a="user", source_b="user")


# ---------------------------------------------------------------------------
# I4
# ---------------------------------------------------------------------------

def test_i4_min_len_selon_source():
    from world.graph_feed import is_ast_noise_candidate

    assert is_ast_noise_candidate("instance", "x", "", "a1", min_len=1) is False
    assert is_ast_noise_candidate("instance", "x", "", "a1", min_len=2) is True


# ---------------------------------------------------------------------------
# I5
# ---------------------------------------------------------------------------

def test_i5_tool_index_atomic_write(tmp_path, monkeypatch):
    from world import tool_index as ti

    target = tmp_path / "tool_index.json"
    monkeypatch.setattr(ti, "INDEX_PATH", target)
    ti._atomic_write_index({"ok": True, "tools": [{"id": "a"}]})
    data = json.loads(target.read_text(encoding="utf-8"))
    assert data["ok"] is True
    assert data["tools"][0]["id"] == "a"
    leftovers = list(tmp_path.glob("*.tmp"))
    assert leftovers == []


# ---------------------------------------------------------------------------
# I7
# ---------------------------------------------------------------------------

def test_i7_trigger_serveur_pas_client():
    from api.handlers.lexicons.lexicons_api import CandidateBody

    body = CandidateBody(grp="celestial", value="pluton", note="x" * 50)
    assert body.note is not None
    assert not hasattr(body, "trigger") or "trigger" not in body.model_fields or (
        body.model_fields.get("trigger") is None
        or "trigger" not in CandidateBody.model_fields
    )
    assert "trigger" not in CandidateBody.model_fields


# ---------------------------------------------------------------------------
# I8
# ---------------------------------------------------------------------------

def test_i8_lexicon_intents_blocked():
    from core.sets import LLM_BLOCKED_INTENTS

    assert "LEXICON_EDIT" in LLM_BLOCKED_INTENTS
    assert "LEXICON_DECIDE" in LLM_BLOCKED_INTENTS


# ---------------------------------------------------------------------------
# I9
# ---------------------------------------------------------------------------

def test_i9_cache_invalide_sur_version(monkeypatch):
    import core.lexicons as lex
    from core.lexicons import get_lexicon, reload

    reload()
    calls = {"n": 0}

    def fake_overlay(uid, name):
        calls["n"] += 1
        return {}, {}, calls["n"]  # version change à chaque appel

    monkeypatch.setattr(
        "core.lexicon_entries.active_overlay", fake_overlay
    )
    get_lexicon("plan_infeasible", "u-i9")
    n1 = calls["n"]
    get_lexicon("plan_infeasible", "u-i9")
    # Version différente → relecture overlay (pas de hit cache stale)
    assert calls["n"] > n1


def test_i9_overlay_erreur_chat_degrade(monkeypatch):
    """Chemin chat : overlay cassée → base commune, pas de crash."""
    from core.lexicons import get_lexicon, reload

    reload()
    monkeypatch.setattr(
        "core.lexicon_entries.active_overlay",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("db down")),
    )
    lex = get_lexicon("plan_infeasible", "u-chat")
    assert lex.name == "plan_infeasible"
    assert lex.user_version == 0


def test_i9_overlay_erreur_admin_fail_fast(monkeypatch):
    """Admin / écriture : overlay cassée → raise (strict_overlay)."""
    from core.lexicons import get_lexicon, reload

    reload()
    monkeypatch.setattr(
        "core.lexicon_entries.active_overlay",
        lambda *_a, **_k: (_ for _ in ()).throw(RuntimeError("db down")),
    )
    with pytest.raises(RuntimeError, match="db down"):
        get_lexicon("plan_infeasible", "u-admin", strict_overlay=True)


# ---------------------------------------------------------------------------
# I10 / I11
# ---------------------------------------------------------------------------

def test_i10_preuve_sans_valeur_none():
    from self_improve.lexicon_gaps import wrap_evidence_excerpt

    assert (
        wrap_evidence_excerpt(
            "texte sans rapport",
            url="https://example.invalid/a",
            value="mémoire",
        )
        is None
    )
    ok = wrap_evidence_excerpt(
        "La mémoire vive dépasse 90 %",
        url="https://example.invalid/b",
        value="mémoire",
    )
    assert ok is not None


def test_i11_exclusion_exacte_pas_sous_chaine():
    from self_improve.lexicon_gaps import _out_of_scope_target

    assert _out_of_scope_target("auth") is True
    assert _out_of_scope_target("author") is False
    assert _out_of_scope_target("trusted") is False
    assert _out_of_scope_target("self_improve/forbidden") is True


# ---------------------------------------------------------------------------
# I12
# ---------------------------------------------------------------------------

def test_i12_refus_irrealiste_ignore_vocab_courant():
    from core.lexicon_hitl import _extract_goal_candidates

    cands = _extract_goal_candidates("Planifie de trier et archiver Pluton demain")
    assert "trier" not in cands
    assert "archiver" not in cands
    assert any(c.startswith("pluton") for c in cands)


# ---------------------------------------------------------------------------
# I13
# ---------------------------------------------------------------------------

def test_i13_faisable_sans_refus_recent_ne_bloque_pas():
    import core.lexicon_hitl as hitl

    hitl.reset_hitl_state_for_tests()
    out = hitl.on_feasibility_contest("u-i13", "C'est faisable")
    assert out.get("error") == "pas_de_refus_recent" or out.get("skipped")


# ---------------------------------------------------------------------------
# I14
# ---------------------------------------------------------------------------

def test_i14_args_hash_hmac(monkeypatch):
    import hmac
    import hashlib
    import json as _json

    from ide import approvals

    monkeypatch.setenv("IDE_APPROVAL_HMAC_SECRET", "lot-d-test-secret")
    h1 = approvals.compute_args_hash("ide_fs_write", "s", {"path": "a"})
    payload = {
        "op": "ide_fs_write",
        "slug": "s",
        "args": approvals.canonical_args({"path": "a"}),
    }
    blob = _json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    expect = hmac.new(
        b"lot-d-test-secret", blob.encode(), hashlib.sha256
    ).hexdigest()
    assert h1 == expect
    # SHA256 brut ≠ HMAC
    assert h1 != hashlib.sha256(blob.encode()).hexdigest()


def test_i14_refuse_sans_secret(monkeypatch):
    """Sans IDE_APPROVAL_HMAC_SECRET ni AUTH_SECRET → refuse (fail-closed)."""
    from ide import approvals

    monkeypatch.delenv("IDE_APPROVAL_HMAC_SECRET", raising=False)
    monkeypatch.delenv("AUTH_SECRET", raising=False)
    with pytest.raises(approvals.ApprovalHmacConfigError):
        approvals.compute_args_hash("ide_fs_write", "s", {"path": "a"})


# ---------------------------------------------------------------------------
# I15
# ---------------------------------------------------------------------------

def test_i15_hash_inclut_titre_et_resume():
    from self_improve.proposals import content_hash_of

    base = {"proposal": {"diff": "x"}, "title": "A", "summary": "S1"}
    h1 = content_hash_of(base, summary="S1", title="A")
    h2 = content_hash_of(base, summary="S2", title="A")
    h3 = content_hash_of({**base, "title": "B"}, summary="S1", title="B")
    assert h1 != h2
    assert h1 != h3


# ---------------------------------------------------------------------------
# I16
# ---------------------------------------------------------------------------

def test_i16_validated_by_owner_only(monkeypatch):
    from self_improve import eval_candidates as ec

    monkeypatch.setattr(
        "self_improve.config.owner_user_id", lambda: "owner-moise"
    )
    monkeypatch.setattr(ec, "is_enabled", lambda: True)
    monkeypatch.setattr(
        "self_improve.config.require_user_id", lambda uid: uid
    )
    cid = "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee"
    with ec._LOCK:  # noqa: SLF001
        ec._memory[cid] = {  # noqa: SLF001
            "id": cid,
            "user_id": "attacker",
            "statut": "pending",
            "case": {"id": cid},
        }
    out = ec.validate_candidate("attacker", cid)
    assert out.get("ok") is False
    assert out.get("error") == "owner_only"


# ---------------------------------------------------------------------------
# I17
# ---------------------------------------------------------------------------

def test_i17_canal_obligatoire_et_inconnu():
    import pytest

    from memory.trust import resolve_fact_source

    with pytest.raises(ValueError, match="channel_required"):
        resolve_fact_source(channel="", claimed="x")
    with pytest.raises(ValueError, match="channel_unknown"):
        resolve_fact_source(channel="forged", claimed="user")


def test_i17_create_memory_sans_canal():
    from memory.create_memory import create_memory

    out = create_memory("fait test", [], "u", channel=None)
    assert out.get("ok") is False
    assert out.get("error") == "channel_required"


# ---------------------------------------------------------------------------
# I19
# ---------------------------------------------------------------------------

def test_i19_demi_vie_refus_last_decided_at():
    from world import action_stats as st

    st.set_stats_backend("memory")
    st.clear_memory()
    uid = "u-i19"
    action = "demo_action"
    t0 = 1_000_000.0
    st.record_decision(uid, action, accepted=False, now=t0)
    # Exécution bien plus tard : ne doit pas « rajeunir » les refus.
    st.record_outcome(
        uid,
        action,
        {
            "real": True,
            "comparison": {"class": "confirmed", "surprise_bits": 0.1},
            "checks": [],
        },
        now=t0 + 20 * 24 * 3600,
    )
    rows, _ = st._load(uid, action)  # noqa: SLF001
    raw = rows.get("") or {}
    assert float(raw.get("last_decided_at") or 0) == t0
    assert float(raw.get("last_at") or 0) > t0
    pri = st.planning_priority(uid, action, now=t0 + 20 * 24 * 3600)
    # Après ~20 j (demi-vie 14 j), les refus ont décru via last_decided_at.
    assert pri.get("n_decided", 1) < 1.0


# ---------------------------------------------------------------------------
# I20
# ---------------------------------------------------------------------------

def test_i20_resolve_system_user_id_ignore_bound(monkeypatch):
    from auth import bind_user

    token = bind_user.set_bound_user("http-user")
    try:
        assert bind_user.resolve_user_id("system-x") == "http-user"
        assert bind_user.resolve_system_user_id("system-x") == "system-x"
        assert bind_user.resolve_system_user_id(None) == (
            os.getenv("PERCEPTION_SYSTEM_USER_ID") or "sindia-system"
        )
    finally:
        bind_user.reset_bound_user(token)


# ---------------------------------------------------------------------------
# I21
# ---------------------------------------------------------------------------

def test_i21_claim_orphan_meshes(tmp_path, monkeypatch):
    from tools import cad_tools

    meshes = tmp_path / "meshes"
    meshes.mkdir()
    monkeypatch.setattr(cad_tools, "_meshes_dir", lambda: meshes)
    mid = "dddddddd-eeee-ffff-aaaa-bbbbbbbbbbbb"
    meta = {"id": mid, "name": "orphan.stl"}
    (meshes / f"{mid}.json").write_text(json.dumps(meta), encoding="utf-8")
    (meshes / f"{mid}.stl").write_bytes(b"solid\n")
    out = cad_tools.claim_orphan_meshes("moise")
    assert out["ok"] is True
    assert out["claimed"] >= 1
    claimed = json.loads((meshes / f"{mid}.json").read_text(encoding="utf-8"))
    assert claimed["user_id"] == "moise"
    assert cad_tools._owner_ok(claimed, "moise")


# ---------------------------------------------------------------------------
# I22
# ---------------------------------------------------------------------------

def test_i22_makefile_sindia_engine():
    root = Path(__file__).resolve().parents[2]
    text = (root / "Makefile").read_text(encoding="utf-8")
    assert "SINDIA_ENGINE" in text
    assert "attendu docker|podman" in text or "docker|podman" in text


# ---------------------------------------------------------------------------
# I23
# ---------------------------------------------------------------------------

def test_i23_testing_flags_pas_env(monkeypatch):
    from core import testing_flags
    from core.testing_flags import is_testing

    monkeypatch.setenv("PYTEST_CURRENT_TEST", "tests/fake.py::test_x")
    try:
        testing_flags.set_testing(False)
        assert is_testing() is False
        # Env seule ne suffit plus (I23).
        assert not (os.getenv("PYTEST_CURRENT_TEST") and is_testing())
        testing_flags.set_testing(True)
        assert is_testing() is True
    finally:
        testing_flags.set_testing(True)


# ---------------------------------------------------------------------------
# I24
# ---------------------------------------------------------------------------

def test_i24_ddl_logged(caplog):
    import logging

    from session import projects

    class Boom:
        def execute(self, *a, **k):
            raise RuntimeError("ddl boom")

        def rollback(self):
            pass

        def commit(self):
            pass

    projects._SCHEMA_READY = False  # noqa: SLF001
    with caplog.at_level(logging.ERROR, logger="sindia.session.projects"):
        projects._ensure(Boom())  # noqa: SLF001
    assert any("DDL" in r.message or "ddl" in r.message.lower() for r in caplog.records)
