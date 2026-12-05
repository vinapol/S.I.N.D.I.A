"""Comparaison prédit / observé : classes, effets de bord, surprise."""

from __future__ import annotations

from world.compare_outcome import classify, compare, side_effects, surprise_bits
from world.executors import _judge
from world.monde import Action, Atom, assemble
from world.prediction import predict
import world.action_stats as astats


def _pred(action, monde=None):
    return predict(monde or assemble(), action, now=0.0)


def test_threshold_effect_uses_cmp():
    atom = {"domain": "digital", "pred": "slot", "args": ["mail.utile_pending"], "value": "3", "cmp": "le"}
    ok = _judge([atom], {"mail.utile_pending": "2"})
    ko = _judge([atom], {"mail.utile_pending": "7"})
    assert ok[0]["ok"] is True and ok[0]["verdict"] == "confirmed"
    assert ko[0]["ok"] is False and ko[0]["verdict"] == "contradicted"


def test_range_effect_uses_high():
    atom = {"domain": "digital", "pred": "slot", "args": ["s"], "value": "1", "cmp": "range", "high": "5"}
    assert _judge([atom], {"s": "4"})[0]["ok"] is True
    assert _judge([atom], {"s": "9"})[0]["ok"] is False


def test_delete_atom_checked_against_world_after():
    after = assemble(graph={"instances": set()})
    atom = {"domain": "symbolic", "pred": "in", "args": ["platon", "humain"]}
    checks = _judge([], {}, delete=[atom], after=after)
    assert checks[0]["effect"] == "delete" and checks[0]["ok"] is True
    still = assemble(graph={"instances": {("platon", "humain")}})
    assert _judge([], {}, delete=[atom], after=still)[0]["ok"] is False


def test_physical_atom_checked_when_world_is_observed():
    atom = {"domain": "physical", "pred": "etat", "args": ["iphone", "orientation"], "value": "a_plat"}
    after = assemble(physical=[{"pred": "etat", "args": ["iphone", "orientation"], "value": "portrait"}])
    check = _judge([atom], {}, after=after)[0]
    assert check["ok"] is False and check["verdict"] == "contradicted"
    blind = _judge([atom], {})[0]
    assert blind["ok"] is None and blind["verdict"] == "unverifiable"


def test_symbolic_provenance_value_is_not_a_state():
    atom = {"domain": "symbolic", "pred": "link", "args": ["aime", "a", "b"], "value": "hitl:owner"}
    after = assemble(graph={"pairs": {("aime", "a", "b")}})
    assert _judge([atom], {}, after=after)[0]["ok"] is True


def test_classes():
    ok = {"ok": True}
    ko = {"ok": False}
    na = {"ok": None}
    assert classify([ok, ok]) == "confirmed"
    assert classify([ok, ko]) == "partial"
    assert classify([ko, na]) == "contradicted"
    assert classify([na]) == "unverifiable"
    assert classify([]) == "unverifiable"
    assert classify([ok], run_failed=True) == "run_failed"
    assert classify([ok], model_only=True) == "unverifiable"


def test_side_effects_exclude_expected_derived_and_streams():
    action = Action("ajouter_fait", add=(Atom("symbolic", "in", ("platon", "humain")),))
    before = assemble(
        graph={"subsets": {("humain", "mortel")}},
        digital={"slots": {"machine.cpu_pct": {"value": 10, "confidence": 1}}},
        physical=[{"pred": "etat", "args": ["iphone", "mouvement"], "value": "immobile"}],
    )
    pred = _pred(action, before)
    after = assemble(
        graph={"subsets": {("humain", "mortel")}, "instances": {("platon", "humain"), ("socrate", "grec")}},
        digital={"slots": {"machine.cpu_pct": {"value": 90, "confidence": 1}}},
        physical=[{"pred": "etat", "args": ["iphone", "mouvement"], "value": "en_marche"}],
    )
    side = side_effects(before, after, pred)
    assert [tuple(r["args"]) for r in side] == [("socrate", "grec")]
    assert side_effects(None, after, pred) is None


def test_surprise_is_higher_when_confident_and_wrong():
    pred = {"prior": 0.9, "p_success": 0.9}
    right = surprise_bits([{"ok": True, "conf": 0.9}], pred)
    wrong = surprise_bits([{"ok": False, "conf": 0.9}], pred)
    assert wrong > right > 0
    assert surprise_bits([{"ok": True, "conf": 0.9}], pred, n_side=10) == round(right + 3.0, 3)
    assert surprise_bits([], pred, run_failed=True) > 3.0


def test_compare_report_shape():
    action = Action("ajouter_fait", add=(Atom("symbolic", "in", ("platon", "humain")),))
    pred = _pred(action)
    checks = _judge(pred["expected_add"], {"in:platon:humain": "hitl:owner"}, prediction=pred)
    out = compare(pred, checks, run={"ok": True})
    assert out["class"] == "confirmed"
    assert out["label"] == "Conforme à la prédiction"
    assert out["predicted"] is True and out["basis"] == "prior"
    assert out["side_effects_checked"] is False
    assert out["n_passive"] == 0 and out["n_drift_explained"] == 0
    failed = compare(pred, checks, run={"ok": False})
    assert failed["class"] == "run_failed"


def test_passive_mail_change_not_imputed_to_action():
    before = assemble(digital={"slots": {"mail.pending_total": {"value": 10, "confidence": 1}}})
    after = assemble(digital={"slots": {"mail.pending_total": {"value": 15, "confidence": 1}}})
    action = Action("creer_note", add=(Atom("digital", "file", ("n.txt",), "x"),))
    pred = predict(before, action, now=0.0)

    def explains(b, a, dt):
        if b and b.get("args") == ["mail.pending_total"]:
            return {"kind": "drift", "p": 0.8, "detail": "mail"}
        return None

    out = compare(pred, [], before=before, after=after, run={"ok": True}, passive=explains, dt_s=300)
    assert out["side_effects"] is False
    assert out["n_passive"] == 1
    assert out["passive_changes"][0]["kind"] == "drift"
    assert out["passive_changes"][0]["before"] in (10, "10", 10.0)
    # Un vrai effet de bord inexpliqué reste causé
    after2 = assemble(
        digital={"slots": {"mail.pending_total": {"value": 15, "confidence": 1}}},
        graph={"instances": {("intrus", "humain")}},
    )
    mixed = compare(pred, [], before=before, after=after2, run={"ok": True}, passive=explains, dt_s=300)
    assert mixed["side_effects"] is True
    assert mixed["n_passive"] == 1
    assert mixed["side_effect_atoms"][0]["args"] == ["intrus", "humain"]


def test_unexplained_side_effect_remains_caused():
    before = assemble()
    after = assemble(graph={"instances": {("intrus", "humain")}})
    action = Action("creer_note", add=(Atom("digital", "file", ("a.txt",), "x"),))
    pred = predict(before, action, now=0.0)
    out = compare(pred, [], before=before, after=after, run={"ok": True}, passive=lambda *a: None, dt_s=1)
    assert out["side_effects"] is True and out["n_passive"] == 0


def test_drift_explained_ignored_by_class_and_surprise():
    atom = {"domain": "digital", "pred": "slot", "args": ["mail.pending_total"], "value": "10", "cmp": "eq"}
    pred = {"prior": 0.9, "p_success": 0.9, "expected_add": [{**atom, "conf": 0.9}]}
    checks = [
        {
            "ok": False,
            "verdict": "contradicted",
            "conf": 0.9,
            "expected": "10",
            "observed": "12",
            "atom": atom,
            "effect": "add",
        }
    ]

    def explains(b, a, dt):
        return {"kind": "drift", "p": 0.7}

    before = assemble(digital={"slots": {"mail.pending_total": {"value": 10, "confidence": 1}}})
    after = assemble(digital={"slots": {"mail.pending_total": {"value": 12, "confidence": 1}}})
    surprise_before = surprise_bits(list(checks), pred)
    out = compare(pred, checks, before=before, after=after, run={"ok": True}, passive=explains, dt_s=60)
    assert checks[0]["verdict"] == "drift_explained"
    assert checks[0]["ok"] is None
    assert out["class"] == "unverifiable"
    assert out["n_drift_explained"] == 1
    assert out["surprise_bits"] == 0.0
    assert surprise_before > 0


def test_all_drift_explained_is_unverifiable_and_skips_stats():
    atom = {"domain": "digital", "pred": "slot", "args": ["mail.utile_pending"], "value": "3"}
    pred = {"prior": 0.8, "p_success": 0.8, "expected_add": [{**atom, "conf": 0.8}]}
    checks = [
        {
            "ok": False,
            "verdict": "contradicted",
            "conf": 0.8,
            "expected": "3",
            "observed": "5",
            "atom": atom,
            "effect": "add",
        }
    ]
    out = compare(
        pred,
        checks,
        run={"ok": True},
        passive=lambda *a: {"kind": "drift", "p": 0.9},
        dt_s=120,
    )
    assert out["class"] == "unverifiable"
    uid = "test-drift-stats"
    astats.clear_stats(uid)
    res = astats.record_outcome(
        uid,
        "classer_mails",
        {"real": True, "status": "failed", "checks": checks, "comparison": out},
        now=1_800_000_000.0,
    )
    assert res["recorded"] is True
    top = astats.action_stats(uid, "classer_mails", now=1_800_000_000.0)["action_stats"]
    assert top["n_model"] == 0
    assert top["n_exec"] == 1


def test_without_passive_behaviour_unchanged():
    action = Action("ajouter_fait", add=(Atom("symbolic", "in", ("platon", "humain")),))
    before = assemble()
    after = assemble(graph={"instances": {("platon", "humain"), ("extra", "humain")}})
    pred = _pred(action, before)
    checks = _judge(pred["expected_add"], {}, after=after, prediction=pred)
    plain = compare(pred, checks, before=before, after=after, run={"ok": True})
    same = compare(pred, checks, before=before, after=after, run={"ok": True}, passive=None, dt_s=1)
    assert plain["class"] == same["class"]
    assert plain["side_effects"] == same["side_effects"]
    assert same["n_passive"] == 0
