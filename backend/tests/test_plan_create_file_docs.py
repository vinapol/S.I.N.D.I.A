"""create_file plan : synthèse depuis pages ; Docs/RAG seulement si trusted."""

from __future__ import annotations

from world.plan import (
    _is_placeholder_memory,
    _promote_workspace_file_to_docs,
    _synthesis_markdown_from_chain,
)
from world.plan_generate import _notes_path


def test_placeholder_detects_synthese_todo():
    assert _is_placeholder_memory("synthèse à compléter depuis la recherche")
    assert _is_placeholder_memory("notes de recherche web")


def test_synthesis_from_pages():
    md = _synthesis_markdown_from_chain(
        {
            "query": "gemini carbon",
            "pages_meta": [
                {"title": "Gemini", "url": "https://example.com/g", "text": "A" * 80},
            ],
            "page_texts": ["Gemini Carbon est un matériau… " + ("x" * 100)],
        },
        goal="cherche gemini carbon",
    )
    assert md.startswith("# gemini carbon")
    assert "Sources" in md
    assert "Gemini Carbon" in md or "matériau" in md


def test_notes_path_not_derived_from_message():
    path = _notes_path("../../../etc/passwd; DROP TABLE notes --")
    assert path.startswith("notes/synthese_")
    assert path.endswith(".md")
    assert "passwd" not in path
    assert ".." not in path
    assert "DROP" not in path


def test_promote_untrusted_web_skipped():
    out = _promote_workspace_file_to_docs(
        "moise-test",
        path="notes/gemini.md",
        content="# Gemini\n\nContenu web piégé.\n",
        title="gemini carbon",
        trusted=False,
    )
    assert not out.get("ok")
    assert out.get("skipped") is True


def test_promote_trusted_to_docs(tmp_path, monkeypatch):
    import memory.documents as docs

    media = tmp_path / "media"
    doc_root = media / "documents"
    doc_root.mkdir(parents=True)
    monkeypatch.setattr(docs, "MEDIA_ROOT", media)
    monkeypatch.setattr(docs, "DOCS_ROOT", doc_root)

    class _FakeConn:
        def execute(self, *_a, **_k):
            class _R:
                def fetchone(self_inner):
                    return {
                        "id": "aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee",
                        "user_id": "moise-test",
                        "title": "gemini carbon",
                        "filename": "gemini.md",
                        "mime_type": "text/markdown",
                        "byte_size": 20,
                        "created_at": "t",
                    }

            return _R()

        def commit(self):
            return None

        def rollback(self):
            return None

        def close(self):
            return None

    monkeypatch.setattr(docs, "get_connection", lambda: _FakeConn())
    monkeypatch.setattr(
        docs,
        "upsert_fact",
        lambda **_k: None,
    )
    out = _promote_workspace_file_to_docs(
        "moise-test",
        path="notes/gemini.md",
        content="# Gemini\n\nContenu réel de test.\n",
        title="gemini carbon",
        trusted=True,
    )
    assert out.get("ok"), out
    files = list(doc_root.rglob("*.md"))
    assert files
    assert "Contenu réel" in files[0].read_text(encoding="utf-8")
