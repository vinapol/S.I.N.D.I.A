"""Qualité souvenirs plan : pas de placeholders / labels bruités."""

from world.plan import (
    _is_placeholder_memory,
    _product_symbol_from_title,
    _structured_product_memory,
)


def test_placeholder_memory_detection():
    assert _is_placeholder_memory("Résumé des produits des startups")
    assert _is_placeholder_memory("Résumé du produit de [nom_startup] : [résumé]")
    assert _is_placeholder_memory("x")
    assert not _is_placeholder_memory(
        "Produits des startups (sites lus) :\nDydu : Callbots français"
    )


def test_noise_product_labels_rejected():
    assert _product_symbol_from_title("produit") == ""
    assert _product_symbol_from_title("Série A 10 M€") == ""
    assert _product_symbol_from_title("Réduisons ensemble l'impact") == ""
    good = _product_symbol_from_title("Agents IA pour laboratoires")
    assert good
    assert "agent" in good


def test_structured_product_memory_from_pages():
    text = _structured_product_memory(
        [
            {
                "title": "Agents IA pour laboratoires",
                "url": "https://www.biolevate.com/",
                "excerpt": "Agents IA pour laboratoires (RAG)",
            },
            {
                "title": "Série A 10 M€",
                "url": "https://delos.so/fr",
                "excerpt": "Funding only",
            },
        ],
        {
            "https://www.biolevate.com/": "biolevate",
            "https://delos.so/fr": "delos",
        },
    )
    assert "biolevate" in text.casefold()
    assert "agents ia" in text.casefold()
    # funding-only page skipped
    assert "delos" not in text.casefold() or "série a" not in text.casefold()
