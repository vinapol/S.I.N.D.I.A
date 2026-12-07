"""Phase 2 — chaînes plan_next (web→pages→mémoire, pdf→mémoire)."""

from __future__ import annotations

import core.dispatch as d
from core.plan_next import plan_next
from core.tool_triggers import AUTO_SAFE_TOOLS, auto_args_for
from input.parse_guard import fast_path


def test_web_search_plans_two_readable_pages(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_READ_PAGES", "2")
    out = plan_next(
        "web_search",
        {
            "ok": True,
            "data": [
                {"url": "https://example.com/a", "snippet": "a"},
                {"url": "https://example.com/b", "snippet": "b"},
                {"url": "https://youtube.com/watch?v=1", "snippet": "vid"},
                {"url": "https://example.com/c.pdf", "snippet": "pdf"},
            ],
        },
    )
    urls = [s["args"]["url"] for s in out]
    assert urls == ["https://example.com/a", "https://example.com/b"]
    assert all(s["args"].get("max_chars") == 4000 for s in out)


def test_web_search_read_pages_zero_by_default(monkeypatch):
    monkeypatch.delenv("WEB_SEARCH_READ_PAGES", raising=False)
    monkeypatch.setenv("WEB_SEARCH_READ_PAGES", "0")
    out = plan_next(
        "web_search",
        {"ok": True, "data": [{"url": "https://example.com/a"}]},
    )
    assert out == []


def test_read_page_plans_memory_when_enabled(monkeypatch):
    monkeypatch.setenv("PLAN_NEXT_AUTO_REMEMBER", "1")
    text = "x" * 120
    out = plan_next(
        "read_page",
        {
            "ok": True,
            "data": [
                {
                    "title": "Demo",
                    "url": "https://example.com",
                    "text": text,
                }
            ],
        },
    )
    assert len(out) == 1
    assert out[0]["task"] == "create_memory"
    assert "Demo" in out[0]["args"]["content"]
    assert "plan_next" in out[0]["args"]["tags"]


def test_read_page_no_memory_when_disabled(monkeypatch):
    monkeypatch.setenv("PLAN_NEXT_AUTO_REMEMBER", "0")
    out = plan_next(
        "read_page",
        {"ok": True, "data": [{"title": "t", "text": "y" * 120}]},
    )
    assert out == []


def test_pdf_invoice_plans_memory(monkeypatch):
    monkeypatch.setenv("PLAN_NEXT_AUTO_REMEMBER", "1")
    out = plan_next(
        "read_pdf_invoice",
        {
            "ok": True,
            "data": [
                {
                    "vendor": "ACME",
                    "amount": "120€",
                    "invoice_number": "F-42",
                    "date": "2026-01-01",
                    "title": "Facture",
                }
            ],
        },
    )
    assert out and out[0]["task"] == "create_memory"
    assert "ACME" in out[0]["args"]["content"]


def test_auto_safe_is_local_only():
    assert "recall_memory" in AUTO_SAFE_TOOLS
    assert "agenda_list" in AUTO_SAFE_TOOLS
    assert "system_stats" in AUTO_SAFE_TOOLS
    assert "read_page" not in AUTO_SAFE_TOOLS
    assert "ocr_pdf" not in AUTO_SAFE_TOOLS
    assert "web_search" not in AUTO_SAFE_TOOLS
    assert "create_memory" not in AUTO_SAFE_TOOLS


def test_auto_args_local_only():
    # Hors liste locale : plus d'auto-args (pas d'heuristique web/pdf).
    assert auto_args_for("read_page", "lis https://example.com/doc") is None
    assert auto_args_for("ocr_pdf", "ocr sur ~/scan/facture.pdf") is None
    assert auto_args_for("web_search", "oiseaux") is None
    a = auto_args_for("recall_memory", "les oiseaux")
    assert a == {"query": "les oiseaux"}


def test_fast_path_read_page_url():
    hit = fast_path("lis https://example.com/article")
    assert hit and hit[0] == "READ_PAGE"
    assert hit[1]["url"] == "https://example.com/article"


def test_fast_path_read_page_analyser_linkedin():
    msg = (
        "https://www.linkedin.com/in/moise-techer-36a168328\n"
        "Tu peux analyser mon profil linkedin?"
    )
    hit = fast_path(msg)
    assert hit and hit[0] == "READ_PAGE"
    assert "linkedin.com/in/" in hit[1]["url"]


def test_fast_path_read_page_analyser_www_without_scheme():
    hit = fast_path(
        "www.example.com/page\nanalyse cette page s'il te plaît"
    )
    assert hit and hit[0] == "READ_PAGE"
    assert hit[1]["url"].startswith("https://www.example.com/")


def test_dispatch_web_chain_reads_then_remembers(monkeypatch):
    monkeypatch.setenv("WEB_SEARCH_READ_PAGES", "2")
    monkeypatch.setenv("PLAN_NEXT_AUTO_REMEMBER", "1")
    monkeypatch.setattr(d, "_AUTO_INFER", True)
    monkeypatch.setattr(
        d, "narrate", lambda user_message, task=None, result=None: "ok"
    )
    monkeypatch.setattr(d, "derive_graph", lambda *a, **k: {"ok": False})

    calls: list[str] = []

    def fake_get_tool(name):
        def web_search(**kw):
            calls.append("web_search")
            return {
                "ok": True,
                "data": [
                    {"url": "https://example.com/1", "snippet": "un"},
                    {"url": "https://example.com/2", "snippet": "deux"},
                ],
            }

        def read_page(**kw):
            calls.append(f"read_page:{kw.get('url')}")
            return {
                "ok": True,
                "data": [
                    {
                        "title": "Page",
                        "url": kw.get("url"),
                        "text": ("contenu utile " * 20),
                    }
                ],
            }

        def create_memory(**kw):
            calls.append("create_memory")
            return {"ok": True, "id": "x", "content": kw.get("content")}

        return {
            "web_search": web_search,
            "read_page": read_page,
            "create_memory": create_memory,
        }[name]

    monkeypatch.setattr(d, "get_tool", fake_get_tool)
    monkeypatch.setattr(d, "is_enabled", lambda _n: True)
    monkeypatch.setattr(
        d, "_run_triggered_tools", lambda result, args, msg: result
    )

    out = d.dispatch(
        "SEARCH_WEB",
        {"query": "test", "user_id": "moise"},
        "cherche test",
    )
    assert calls[0] == "web_search"
    assert any(c.startswith("read_page:") for c in calls)
    assert "create_memory" in calls
    tools = [c.get("tool") for c in out.get("chain") or []]
    assert "read_page" in tools
    assert "create_memory" in tools


def test_invoice_generate_plans_finalize_then_send():
    steps = plan_next(
        "generate_invoice_pdf",
        {
            "ok": True,
            "draft": True,
            "invoice_number": "BR-202612-0001",
            "client": "ACME",
        },
        args={"auto_finalize": True, "auto_send_to": "boss@acme.test"},
    )
    assert len(steps) == 1
    assert steps[0]["task"] == "finalize_invoice_draft"
    assert steps[0]["args"]["invoice_number"] == "BR-202612-0001"
    assert steps[0]["args"]["auto_send_to"] == "boss@acme.test"

    steps2 = plan_next(
        "finalize_invoice_draft",
        {
            "ok": True,
            "invoice_number": "FAC-202612-0001",
            "finalized_from": "BR-202612-0001",
            "auto_send_to": "boss@acme.test",
        },
        args={},
    )
    assert len(steps2) == 1
    assert steps2[0]["task"] == "send_invoice"
    assert steps2[0]["args"]["invoice_number"] == "FAC-202612-0001"
    assert steps2[0]["args"]["to"] == "boss@acme.test"


def test_invoice_generate_without_flags_still_memory(monkeypatch):
    monkeypatch.setenv("PLAN_NEXT_AUTO_REMEMBER", "1")
    steps = plan_next(
        "generate_invoice_pdf",
        {
            "ok": True,
            "draft": True,
            "invoice_number": "BR-202612-0002",
            "client": "Zed",
            "total_ttc": 100,
        },
        args={},
    )
    assert steps and steps[0]["task"] == "create_memory"


def test_fast_path_invoice_composite_generate_finalize_send():
    hit = fast_path(
        "génère une facture pour ACME 2j prestation:dev_web "
        "finalise et envoie à boss@acme.test"
    )
    assert hit and hit[0] == "GENERATE_INVOICE_PDF"
    payload = hit[1]
    assert payload.get("auto_finalize") is True
    assert payload.get("auto_send_to") == "boss@acme.test"
    assert payload.get("draft") is True
    assert (payload.get("client_name") or "").startswith("ACME")


def test_fast_path_finalize_with_send():
    hit = fast_path(
        "finalise brouillon BR-202612-0003 et envoie à boss@acme.test"
    )
    assert hit and hit[0] == "FINALIZE_INVOICE_DRAFT"
    assert hit[1].get("invoice_number", "").upper().startswith("BR-")
    assert hit[1].get("auto_send_to") == "boss@acme.test"


def test_dispatch_invoice_multi_chain(monkeypatch):
    monkeypatch.setattr(d, "_AUTO_INFER", True)
    monkeypatch.setattr(
        d, "narrate", lambda user_message, task=None, result=None: "ok"
    )
    monkeypatch.setattr(d, "derive_graph", lambda *a, **k: {"ok": False})
    monkeypatch.setattr(d, "is_enabled", lambda _n: True)
    monkeypatch.setattr(
        d, "_run_triggered_tools", lambda result, args, msg: result
    )

    calls: list[str] = []

    def fake_get_tool(name):
        def generate_invoice_pdf(**kw):
            calls.append("generate_invoice_pdf")
            return {
                "ok": True,
                "draft": True,
                "invoice_number": "BR-202612-0099",
                "client": "ACME",
                "total_ttc": 500.0,
                "media_uri": "/media/invoices/x.pdf",
            }

        def finalize_invoice_draft(**kw):
            calls.append(f"finalize:{kw.get('invoice_number')}")
            assert kw.get("auto_send_to") == "boss@acme.test"
            return {
                "ok": True,
                "invoice_number": "FAC-202612-0099",
                "finalized_from": kw.get("invoice_number"),
                "media_uri": "/media/invoices/fac.pdf",
                "auto_send_to": kw.get("auto_send_to"),
            }

        def send_invoice(**kw):
            calls.append(f"send:{kw.get('invoice_number')}:{kw.get('to')}")
            return {
                "ok": True,
                "invoice_number": kw.get("invoice_number"),
                "to": kw.get("to"),
            }

        return {
            "generate_invoice_pdf": generate_invoice_pdf,
            "finalize_invoice_draft": finalize_invoice_draft,
            "send_invoice": send_invoice,
        }[name]

    monkeypatch.setattr(d, "get_tool", fake_get_tool)
    out = d.dispatch(
        "GENERATE_INVOICE_PDF",
        {
            "user_id": "moise",
            "client_name": "ACME",
            "days": 2,
            "draft": True,
            "auto_finalize": True,
            "auto_send_to": "boss@acme.test",
        },
        "génère facture ACME finalise envoie à boss@acme.test",
    )
    assert calls == [
        "generate_invoice_pdf",
        "finalize:BR-202612-0099",
        "send:FAC-202612-0099:boss@acme.test",
    ]
    tools = [c.get("tool") for c in out.get("chain") or []]
    assert tools == ["finalize_invoice_draft", "send_invoice"]


def test_dispatch_pdf_chains_memory(monkeypatch):
    monkeypatch.setenv("PLAN_NEXT_AUTO_REMEMBER", "1")
    monkeypatch.setattr(d, "_AUTO_INFER", True)
    monkeypatch.setattr(
        d, "narrate", lambda user_message, task=None, result=None: "ok"
    )
    monkeypatch.setattr(d, "derive_graph", lambda *a, **k: {"ok": False})
    monkeypatch.setattr(d, "is_enabled", lambda _n: True)
    monkeypatch.setattr(
        d, "_run_triggered_tools", lambda result, args, msg: result
    )

    calls: list[str] = []

    def fake_get_tool(name):
        def read_pdf_invoice(**kw):
            calls.append("read_pdf_invoice")
            return {
                "ok": True,
                "data": [
                    {
                        "vendor": "ACME",
                        "amount": "99€",
                        "invoice_number": "F1",
                        "date": "2026-02-01",
                        "title": "Facture ACME",
                    }
                ],
            }

        def create_memory(**kw):
            calls.append("create_memory")
            assert "ACME" in (kw.get("content") or "")
            return {"ok": True, "id": "y"}

        return {
            "read_pdf_invoice": read_pdf_invoice,
            "create_memory": create_memory,
        }[name]

    monkeypatch.setattr(d, "get_tool", fake_get_tool)
    out = d.dispatch(
        "READ_PDF_INVOICE",
        {"path": "/tmp/f.pdf", "user_id": "moise"},
        "lis la facture /tmp/f.pdf",
    )
    assert calls == ["read_pdf_invoice", "create_memory"]
    assert any(c.get("tool") == "create_memory" for c in out.get("chain") or [])
