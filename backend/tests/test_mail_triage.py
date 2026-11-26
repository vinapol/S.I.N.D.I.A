"""Triage mails pub / utiles — heuristiques + intent + boucle light."""

from __future__ import annotations

import json
from uuid import uuid4

from db import get_connection
from input.parse_guard import fast_path
from session import mail_triage as mt
from session.mail_triage import classify_row


def test_classify_promo_category():
    out = classify_row(
        {
            "from": "news@shop.example",
            "title": "Soldes -50 %",
            "snippet": "Unsubscribe here",
            "label_ids": ["INBOX", "CATEGORY_PROMOTIONS"],
            "list_unsubscribe": "<mailto:unsub@x>",
        }
    )
    assert out["guess"] == "promo"
    assert out["score"] < 0


def test_classify_utile_invoice():
    out = classify_row(
        {
            "from": "facturation@client.fr",
            "title": "Facture mars 2026",
            "snippet": "Votre paiement a été reçu",
            "label_ids": ["INBOX", "IMPORTANT"],
        }
    )
    assert out["guess"] == "utile"
    assert out["score"] > 0


def test_classify_not_utile_confirm_email():
    out = classify_row(
        {
            "from": "ComeUp <support@comeup.com>",
            "title": "Confirmez votre adresse e-mail sur ComeUp",
            "snippet": "Merci de vérifier votre email pour activer le compte",
            "label_ids": ["INBOX"],
        }
    )
    assert out["guess"] != "utile"
    assert any("confirm" in r.casefold() or "bruit" in r.casefold() for r in out["reasons"])


def test_classify_not_utile_subscription_renewal():
    out = classify_row(
        {
            "from": "Crunchyroll <hello@mail.crunchyroll.com>",
            "title": "Nous n'avons pas pu traiter le renouvellement de votre abonnement",
            "snippet": "Mettez à jour votre moyen de paiement d'abonnement",
            "label_ids": ["INBOX"],
        }
    )
    # « moyen de paiement d'abonnement » = bruit abo, pas facture/banque nette
    assert out["guess"] != "utile"


def test_classify_utile_bank_still_passes():
    out = classify_row(
        {
            "from": '"Crédit Agricole" <contact@ca-cotesdarmor.fr>',
            "title": "Vous avez reçu un message personnel du Crédit Agricole",
            "snippet": "Consultez votre espace banque",
            "label_ids": ["INBOX", "IMPORTANT"],
        }
    )
    assert out["guess"] == "utile"


def test_classify_utile_bank_noreply_still_passes():
    out = classify_row(
        {
            "from": "BNP Paribas <noreply@bnpparibas.net>",
            "title": "Virement reçu",
            "snippet": "Un virement de 1200 EUR a été crédité sur votre compte bancaire",
            "label_ids": ["INBOX"],
        }
    )
    assert out["guess"] == "utile"


def test_classify_utile_payment_beats_account_noise():
    out = classify_row(
        {
            "from": "billing@acme.io",
            "title": "Facture et confirmation de paiement",
            "snippet": "Votre paiement de 120€ a été reçu — facture en pièce jointe",
            "label_ids": ["INBOX"],
        }
    )
    assert out["guess"] == "utile"


def test_classify_incertain():
    out = classify_row(
        {
            "from": "alice@example.com",
            "title": "Salut",
            "snippet": "On se parle demain ?",
            "label_ids": ["INBOX"],
        }
    )
    assert out["guess"] == "incertain"


def test_mail_triage_intent():
    i, _ = fast_path("trie mes mails")
    assert i == "MAIL_TRIAGE"
    i2, _ = fast_path("sépare les pubs de ma boîte mail")
    assert i2 == "MAIL_TRIAGE"


def _seed_pending_batch(uid: str) -> tuple[str, str, str]:
    """Insert plan + 2 items pending (promo, utile). Returns plan_id, gmail_promo, gmail_utile."""
    batch = uuid4().hex[:12]
    g_promo = f"gm-promo-{uuid4().hex[:8]}"
    g_utile = f"gm-utile-{uuid4().hex[:8]}"
    conn = get_connection()
    try:
        mt.ensure_schema(conn)
        plan = conn.execute(
            """
            INSERT INTO world_plans (user_id, goal, scenario, source, steps, statut)
            VALUES (%s, %s, 'mail', 'mail_triage', %s::jsonb, 'pending')
            RETURNING id::text AS id
            """,
            (
                uid,
                "Triage test",
                json.dumps(
                    [
                        {
                            "kind": "mail_triage_apply",
                            "type": "mail_triage_apply",
                            "promo_ids": [g_promo],
                            "utile_ids": [g_utile],
                        }
                    ]
                ),
            ),
        ).fetchone()
        pid = plan["id"]
        for gid, guess, subj in (
            (g_promo, "promo", "Soldes"),
            (g_utile, "utile", "Facture"),
        ):
            conn.execute(
                """
                INSERT INTO mail_triage (
                    user_id, gmail_id, from_addr, subject, snippet,
                    guess, score, reasons, batch_id, plan_id, statut
                ) VALUES (
                    %s, %s, %s, %s, %s, %s, %s, '[]'::jsonb, %s, %s, 'pending'
                )
                """,
                (
                    uid,
                    gid,
                    "x@y.z",
                    subj,
                    "snip",
                    guess,
                    -1.0 if guess == "promo" else 1.0,
                    batch,
                    pid,
                ),
            )
        conn.commit()
        return pid, g_promo, g_utile
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def _cleanup(uid: str) -> None:
    conn = get_connection()
    try:
        conn.execute("DELETE FROM mail_triage WHERE user_id = %s", (uid,))
        conn.execute("DELETE FROM world_plans WHERE user_id = %s", (uid,))
        conn.execute(
            "DELETE FROM facts WHERE user_id = %s AND source = 'mail:triage'",
            (uid,),
        )
        conn.commit()
    finally:
        conn.close()


def test_apply_pending_closes_loop_memory_and_brief(monkeypatch):
    uid = f"triage-loop-{uuid4().hex[:8]}"
    _cleanup(uid)
    pid, g_promo, g_utile = _seed_pending_batch(uid)

    calls = {"archive": [], "utile": []}

    def fake_archive(mid, add_label_name=None):
        calls["archive"].append(mid)
        return {"ok": True}

    def fake_utile(mid, label_name=None):
        calls["utile"].append(mid)
        return {"ok": True}

    monkeypatch.setattr("tools.google_api.mail_archive", fake_archive)
    monkeypatch.setattr("tools.google_api.mail_mark_utile", fake_utile)

    out = mt.apply_pending(uid)
    assert out.get("ok"), out
    assert out.get("archived") == 1
    assert out.get("labeled_utile") == 1
    assert g_promo in calls["archive"] and g_utile in calls["utile"]

    # items applied, plan executed
    conn = get_connection()
    try:
        rows = conn.execute(
            "SELECT gmail_id, statut FROM mail_triage WHERE user_id = %s",
            (uid,),
        ).fetchall()
        by = {r["gmail_id"]: r["statut"] for r in rows}
        assert by[g_promo] == "applied"
        assert by[g_utile] == "applied"
        plan = conn.execute(
            "SELECT statut FROM world_plans WHERE id::text = %s",
            (pid,),
        ).fetchone()
        assert plan["statut"] == "executed"
        facts = conn.execute(
            """
            SELECT content FROM facts
            WHERE user_id = %s AND source = 'mail:triage'
            ORDER BY created_at DESC LIMIT 3
            """,
            (uid,),
        ).fetchall()
        assert facts
        content = facts[0]["content"]
        assert "pub" in content.casefold() or "archiv" in content.casefold()
        # descriptif : pas de corps / snippet collé
        assert "snip" not in content.casefold()
        assert "\n" not in content.strip() or content.count("\n") < 3
    finally:
        conn.close()

    br = mt.brief(uid)
    assert br.get("pending") == 0
    lr = br.get("last_result") or {}
    assert lr.get("archived") == 1
    assert lr.get("labeled_utile") == 1
    assert lr.get("summary")

    _cleanup(uid)


def test_describe_triage_memory_no_raw_body():
    text = mt.describe_triage_memory(
        "u",
        archived=1,
        labeled_utile=0,
        promo_ids=[],
        utile_ids=[],
        at="2026-01-01 12:00:00",
    )
    assert "Triage inbox" in text
    assert "pub" in text.casefold()


def test_classify_uses_memory_prior_for_known_promo_domain():
    base = {
        "from": "hello@acmeshop.example",
        "title": "Nouveautés de la semaine",
        "snippet": "Découvrez",
        "label_ids": ["INBOX"],
    }
    # _short_from → "acmeshop"
    cold = mt.classify_row(base)
    prior = {
        "promo_domains": {"acmeshop"},
        "utile_domains": set(),
        "promo_themes": {"newsletter / promo"},
        "utile_themes": set(),
        "fact_blobs": [
            "triage inbox : 1 pub(s) archivée(s) : newsletter / promo (acmeshop)."
        ],
    }
    warm = mt.classify_row(base, prior=prior)
    assert warm["score"] < cold["score"]
    assert warm["guess"] == "promo"
    assert any("mémoire" in r.casefold() for r in warm["reasons"])


def test_applied_not_rescanned_even_with_force(monkeypatch):
    uid = f"triage-idemp-{uuid4().hex[:8]}"
    _cleanup(uid)
    _, g_promo, g_utile = _seed_pending_batch(uid)

    monkeypatch.setattr(
        "tools.google_api.mail_archive",
        lambda *a, **k: {"ok": True},
    )
    monkeypatch.setattr(
        "tools.google_api.mail_mark_utile",
        lambda *a, **k: {"ok": True},
    )
    assert mt.apply_pending(uid).get("ok")

    # Force rescan with same gmail ids still in inbox → must not reopen applied
    monkeypatch.setattr(
        "tools.google_api.mail_list",
        lambda *a, **k: {
            "ok": True,
            "data": [
                {
                    "id": g_promo,
                    "from": "news@x",
                    "title": "Soldes",
                    "snippet": "unsub",
                    "label_ids": ["CATEGORY_PROMOTIONS"],
                },
                {
                    "id": g_utile,
                    "from": "a@b.fr",
                    "title": "Facture",
                    "snippet": "paiement",
                    "label_ids": ["IMPORTANT"],
                },
            ],
        },
    )
    out = mt.run_triage(uid, force=True)
    assert out.get("ok")
    assert out.get("classified") == 0
    pending = mt.list_pending(uid)
    assert pending.get("count") == 0 or len(pending.get("data") or []) == 0

    _cleanup(uid)
