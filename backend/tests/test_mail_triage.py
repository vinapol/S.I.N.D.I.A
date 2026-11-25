"""Triage mails pub / utiles — heuristiques + intent."""

from __future__ import annotations

from input.parse_guard import fast_path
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
