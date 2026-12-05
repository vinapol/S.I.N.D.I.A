"""Comparaison prédit / observé : classes, effets de bord, surprise."""

from __future__ import annotations

from world.compare_outcome import classify, compare, side_effects, surprise_bits
from world.executors import _judge
from world.monde import Action, Atom, assemble
from world.prediction import predict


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
    failed = compare(pred, checks, run={"ok": False})
    assert failed["class"] == "run_failed"
