"""Statistiques par action : modèle, exécution, préférence ; oubli ; priorité."""

from __future__ import annotations

import pytest

import world.action_stats as st
from world.monde import Action, Atom, assemble
from world.prediction import EXECUTOR_PRIORS, predict

DAY = 24 * 3600.0
T0 = 1_800_000_000.0
UID = "test-stats-user"


@pytest.fixture(autouse=True)
def _memory():
    st.set_stats_backend("memory")
    st.clear_memory()
    yield
    st.clear_memory()


def _outcome(klass, *, real=True, checks=None, surprise=0.2):
    return {
        "real": real,
        "status": "success",
        "checks": checks or [],
        "comparison": {"class": klass, "surprise_bits": surprise},
    }


def _file_check(ok):
    return {
        "ok": ok,
        "effect": "add",
        "atom": {"domain": "digital", "pred": "file", "args": ["a.txt"], "value": "x"},
    }


def test_formulas():
    assert st.beta_mean(0, 0, 0.9) == pytest.approx(0.9)
    assert st.beta_mean(5, 5, 0.9) == pytest.approx((5 + 1.8) / 7)
    assert st.wilson_lower(8, 10) == pytest.approx(0.4902, abs=1e-3)
    assert st.wilson_lower(0, 0) == 0.0
    assert st.decay_factor(T0, T0 + 30 * DAY) == pytest.approx(0.5)
    assert st.decay_factor(0.0, T0) == 1.0


def test_confirmed_outcomes_update_action_and_effect():
    for i in range(5):
        st.record_outcome(UID, "creer_note", _outcome("confirmed", checks=[_file_check(True)]), now=T0 + i)
    out = st.action_stats(UID, "creer_note", now=T0 + 10)
    top = out["action_stats"]
    assert top["n_model"] == pytest.approx(5, abs=1e-3)
    assert top["k_confirmed"] == pytest.approx(5, abs=1e-3)
    assert top["model_mean"] == pytest.approx((5 + 2 * EXECUTOR_PRIORS["creer_note"]) / 7, abs=1e-3)
    eff = out["effects"]["add:digital:file"]
    assert eff["n_model"] == pytest.approx(5, abs=1e-3)
    assert top["n_exec"] == pytest.approx(5, abs=1e-3) and top["k_run_failed"] == 0


def test_partial_counts_half_and_contradicted_lowers():
    st.record_outcome(UID, "classer_mails", _outcome("partial"), now=T0)
    st.record_outcome(UID, "classer_mails", _outcome("contradicted"), now=T0)
    top = st.action_stats(UID, "classer_mails", now=T0)["action_stats"]
    assert top["n_model"] == 2
    assert top["model_mean"] == pytest.approx((0.5 + 2 * 0.6) / 4)


def test_unverifiable_and_model_only_do_not_touch_model():
    st.record_outcome(UID, "explorer_code", _outcome("unverifiable"), now=T0)
    res = st.record_outcome(UID, "reduire_cpu", _outcome("unverifiable", real=False), now=T0)
    assert res["recorded"] is False
    top = st.action_stats(UID, "explorer_code", now=T0)["action_stats"]
    assert top["n_model"] == 0 and top["n_exec"] == 1
    assert st.action_stats(UID, "reduire_cpu", now=T0)["has_data"] is False


def test_run_failed_lowers_exec_not_planning_score():
    """P6b : échecs d'exécution baissent le diagnostic, pas le score de planif."""
    for _ in range(3):
        st.record_outcome(UID, "lancer_tests", _outcome("confirmed"), now=T0)
    clean = st.planning_priority(UID, "lancer_tests", now=T0)
    before_model = st.action_stats(UID, "lancer_tests", now=T0)["action_stats"]["model_mean"]
    st.record_outcome(UID, "lancer_tests", _outcome("run_failed"), now=T0)
    st.record_outcome(UID, "lancer_tests", _outcome("run_failed"), now=T0)
    top = st.action_stats(UID, "lancer_tests", now=T0)["action_stats"]
    assert top["k_run_failed"] == 2 and top["n_model"] == 3
    assert top["model_mean"] == before_model
    failing = st.planning_priority(UID, "lancer_tests", now=T0)
    assert failing["execution"] < clean["execution"]
    # Score = préférence (refus) uniquement — inchangé sans décision humaine
    assert failing["score"] == pytest.approx(clean["score"])
    assert failing["model"] == clean["model"]


def test_rejection_is_preference_only():
    st.record_outcome(UID, "archiver_mails", _outcome("confirmed"), now=T0)
    base = st.planning_priority(UID, "archiver_mails", now=T0)
    model = st.action_stats(UID, "archiver_mails", now=T0)["action_stats"]["model_mean"]
    for _ in range(3):
        st.record_decision(UID, "archiver_mails", accepted=False, now=T0)
    top = st.action_stats(UID, "archiver_mails", now=T0)["action_stats"]
    assert top["k_rejected"] == 3 and top["n_decided"] == 3
    assert top["model_mean"] == model
    after = st.planning_priority(UID, "archiver_mails", now=T0)
    assert after["preference"] < base["preference"]
    assert after["score"] < base["score"]
    assert after["model"] == base["model"] and after["execution"] == base["execution"]
    assert any("refus" in r for r in after["reasons"])


def test_counts_decay_with_half_life():
    for _ in range(4):
        st.record_outcome(UID, "creer_note", _outcome("confirmed"), now=T0)
    later = st.action_stats(UID, "creer_note", now=T0 + 30 * DAY)["action_stats"]
    assert later["n_model"] == pytest.approx(2.0, abs=1e-3)
    st.record_outcome(UID, "creer_note", _outcome("contradicted"), now=T0 + 30 * DAY)
    top = st.action_stats(UID, "creer_note", now=T0 + 30 * DAY)["action_stats"]
    assert top["n_model"] == pytest.approx(3.0, abs=1e-3)
    assert top["k_contradicted"] == pytest.approx(1.0, abs=1e-3)


def test_clock_comes_from_sindia_now(monkeypatch):
    monkeypatch.setenv("SINDIA_NOW", "2027-01-01T00:00:00+00:00")
    st.record_outcome(UID, "creer_note", _outcome("confirmed"))
    monkeypatch.setenv("SINDIA_NOW", "2027-01-31T00:00:00+00:00")
    top = st.action_stats(UID, "creer_note")["action_stats"]
    assert top["n_model"] == pytest.approx(0.5, abs=1e-3)


def _note():
    return Action("creer_note", add=(Atom("digital", "file", ("a.txt",), "x"),))


def test_prediction_keeps_prior_below_five():
    for _ in range(4):
        st.record_outcome(UID, "creer_note", _outcome("contradicted", checks=[_file_check(False)]), now=T0)
    pred = predict(assemble(), _note(), stats=st.action_stats(UID, "creer_note", now=T0), now=T0)
    assert pred["basis"] == "prior"
    assert pred["expected_add"][0]["conf"] == EXECUTOR_PRIORS["creer_note"]
    assert pred["stats"]["k_contradicted"] == 4


def test_prediction_uses_stats_from_five():
    for _ in range(5):
        st.record_outcome(UID, "creer_note", _outcome("contradicted", checks=[_file_check(False)]), now=T0)
    stats = st.action_stats(UID, "creer_note", now=T0)
    pred = predict(assemble(), _note(), stats=stats, now=T0)
    assert pred["basis"] == "stats(n=5)"
    eff = stats["effects"]["add:digital:file"]["model_mean"]
    assert pred["expected_add"][0]["conf"] == pytest.approx(eff, abs=1e-3)
    assert pred["p_success"] < 0.5
    assert pred["prior"] == EXECUTOR_PRIORS["creer_note"]


def test_exec_failures_lower_p_success():
    for _ in range(5):
        st.record_outcome(UID, "creer_note", _outcome("run_failed"), now=T0)
    pred = predict(assemble(), _note(), stats=st.action_stats(UID, "creer_note", now=T0), now=T0)
    assert pred["basis"] == "prior"
    assert pred["p_success"] < EXECUTOR_PRIORS["creer_note"]


def test_memory_fallback_when_postgres_fails(monkeypatch):
    import world.monde_hitl as hitl

    st.set_stats_backend("auto")
    hitl.set_queue_backend("auto")

    def boom():
        raise RuntimeError("pas de Postgres")

    monkeypatch.setattr(st, "_pg_conn", boom)
    try:
        res = st.record_decision(UID, "creer_note", accepted=False, now=T0)
        assert res["store"] == "memory"
        out = st.action_stats(UID, "creer_note", now=T0)
        assert out["store"] == "memory" and out["action_stats"]["k_rejected"] == 1
    finally:
        hitl.set_queue_backend("memory")


def test_postgres_upsert_sql(monkeypatch):
    import world.monde_hitl as hitl

    calls = []

    class Conn:
        def execute(self, sql, params=None):
            calls.append((sql, params))
            return self

        def fetchall(self):
            return []

        def commit(self):
            pass

        def rollback(self):
            pass

        def close(self):
            pass

    st.set_stats_backend("auto")
    hitl.set_queue_backend("auto")
    monkeypatch.setattr(st, "_pg_conn", lambda: Conn())
    try:
        res = st.record_decision(UID, "creer_note", accepted=True, now=T0)
    finally:
        hitl.set_queue_backend("memory")
    assert res["store"] == "postgres"
    sql, params = calls[-1]
    assert "ON CONFLICT (user_id, action, effect_key)" in sql
    assert params[:3] == (UID, "creer_note", "")
    # user_id, action, effect_key + counters + last_at + last_decided_at (I19)
    assert len(params) == 3 + len(st.COUNTERS) + 2


def test_hitl_loop_feeds_stats_and_popup(monkeypatch):
    from world.monde_hitl import clear_proposals, decide_proposal, set_queue_backend, submit_action
    from world.plan_actions import action_for_goal

    set_queue_backend("memory")
    clear_proposals()
    stored = {}
    monkeypatch.setattr("world.executors._write_text", lambda p, c: stored.update({str(p): c}) or {"ok": True})
    monkeypatch.setattr("world.executors._read_text", lambda path: stored.get(str(path)))
    for i in range(5):
        action = action_for_goal(f"créer une note n{i} : texte", "organisation")
        queued = submit_action(UID, action, assemble())
        decided = decide_proposal(UID, queued["proposal"]["id"], accept=True, writers={})
        assert decided["outcome"]["comparison"]["class"] == "confirmed"
    rejected = submit_action(UID, action_for_goal("créer une note zz : non", "organisation"), assemble())
    decide_proposal(UID, rejected["proposal"]["id"], accept=False)
    nxt = submit_action(UID, action_for_goal("créer une note fin : oui", "organisation"), assemble())
    pred = nxt["proposal"]["prediction"]
    assert pred["basis"] == "stats(n=5)"
    assert pred["stats"]["k_confirmed"] == pytest.approx(5, abs=1e-2)
    assert pred["stats"]["k_rejected"] == 1
    assert "réussi 5/5 fois" in nxt["proposal"]["summary"]
