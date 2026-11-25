"""Boucle multi-domaines : exécuté → résultat → synthèse → prior → nouvelle tâche."""

from __future__ import annotations

from uuid import uuid4

from db import get_connection
from world import loop_learn as ll
from world import plan as wp


def _cleanup(uid: str) -> None:
    conn = get_connection()
    try:
        conn.execute("DELETE FROM facts WHERE user_id = %s", (uid,))
        conn.execute("DELETE FROM world_plans WHERE user_id = %s", (uid,))
        conn.commit()
    finally:
        conn.close()


def test_synthesize_no_raw_payload():
    mail = ll.synthesize(
        "mail",
        {"ok": True, "kind": "sent", "theme": "relance", "to_domain": "acme.fr"},
    )
    assert "relance" in mail.casefold()
    assert "acme.fr" in mail
    assert "```" not in mail

    code = ll.synthesize(
        "code",
        {
            "ok": True,
            "action": "création",
            "path": "/tmp/proj/hello.py",
            "tests_ok": True,
        },
    )
    assert "hello.py" in code
    assert "/tmp/proj" not in code or "hello.py" in code
    assert "tests OK" in code


def test_record_and_load_prior_mail_and_code():
    uid = f"loop-{uuid4().hex[:8]}"
    _cleanup(uid)
    try:
        r1 = ll.record_outcome(
            uid,
            "mail",
            {"ok": True, "kind": "triage", "archived": 2, "labeled_utile": 1},
            source="mail:triage",
            extra_tags=["triage"],
        )
        assert r1.get("ok")
        assert "pub" in (r1.get("summary") or "").casefold() or "triage" in (
            r1.get("summary") or ""
        ).casefold()

        r2 = ll.record_outcome(
            uid,
            "code",
            {"ok": True, "action": "création", "path": "src/app.py"},
            project_id="p1",
        )
        assert r2.get("ok")

        prior_mail = ll.load_prior(uid, "mail")
        assert prior_mail["count"] >= 1
        assert any("mail" in f.casefold() or "triage" in f.casefold()
                   for f in prior_mail["facts"])

        prior_code = ll.load_prior(uid, "code")
        assert prior_code["count"] >= 1
        hint = ll.prior_hint(prior_code)
        assert "app.py" in hint or "code" in hint.casefold()
        assert "```" not in hint
    finally:
        _cleanup(uid)


def test_plan_decide_records_and_propose_uses_prior():
    uid = f"loop-plan-{uuid4().hex[:8]}"
    _cleanup(uid)
    try:
        ll.record_outcome(
            uid,
            "code",
            {"ok": True, "action": "patch appliqué", "path": "utils.py"},
        )
        prop = wp.propose_plan(uid, "explorer le code python")
        assert prop.get("ok"), prop
        data = prop["data"]
        assert data.get("scenario") == "code"
        # prior injecté si leçons présentes
        assert data.get("prior_hint") or (
            data.get("steps") and data["steps"][0].get("prior_hint")
        )

        dec = wp.decide_plan(uid, data["id"], accept=True)
        assert dec.get("ok")

        prior = ll.load_prior(uid, "code")
        assert prior["count"] >= 2  # record initial + decide_plan
    finally:
        _cleanup(uid)


def test_prior_hint_empty_safe():
    assert ll.prior_hint(None) == ""
    assert ll.prior_hint({"domain": "mail", "facts": []}) == ""
