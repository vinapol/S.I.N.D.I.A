"""Phase 14 — état unifié + provenances."""

from __future__ import annotations

from world import state as ws


def test_provenance_of():
    assert ws.provenance_of("code:backend/x.py") == "code"
    assert ws.provenance_of("capteur:machine") == "machine"
    assert ws.provenance_of("web:https://x") == "web"
    assert ws.provenance_of("user") == "user"
    assert ws.provenance_of("mail:triage") == "mail"
    assert ws.provenance_of("mail:sent") == "mail"
    assert ws.provenance_of("loop:mail") == "mail"
    assert ws.provenance_of("exploration:level2") == "code"
    assert (
        ws.provenance_of("web:https://vinapol.github.io/site-offre/")
        == "moise.pro"
    )
    assert ws.provenance_of("web:https://x", tags=["moise.pro"]) == "moise.pro"


def test_group_by_provenance():
    rows = [
        {"content": "a", "source": "code:f.py"},
        {"content": "b", "source": "capteur:cpu"},
        {"content": "c", "source": "user"},
    ]
    g = ws.group_by_provenance(rows)
    assert len(g["code"]) == 1
    assert len(g["machine"]) == 1
    assert len(g["user"]) == 1
    assert rows[0]["provenance"] == "code"


def test_eligible_context_for_machine_query(monkeypatch):
    monkeypatch.setattr(
        ws,
        "get_world_state",
        lambda _uid=None: {
            "machine": {
                "mesures": [
                    {
                        "metrique": "cpu_pct",
                        "valeur": 42,
                        "unite": "%",
                        "anomalie": False,
                    }
                ],
                "causal": {"sample": []},
            },
            "code": {"snippets_passed": [], "exploration": {}},
        },
    )
    lines = ws.context_lines_for_recall("moise", "comment va le cpu ?")
    assert any(l.get("provenance") == "machine" for l in lines)


def test_eligible_context_for_code_query(monkeypatch):
    monkeypatch.setattr(
        ws,
        "get_world_state",
        lambda _uid=None: {
            "machine": {"mesures": [], "causal": {"sample": []}},
            "code": {
                "snippets_passed": [
                    {"sujet": "texte", "source": "exploration:level2"}
                ],
                "exploration": {"sujets": ["texte"], "files_remaining": 2},
            },
        },
    )
    lines = ws.context_lines_for_recall("moise", "montre un snippet python")
    assert any(l.get("provenance") == "code" for l in lines)


def test_get_world_state_shape():
    st = ws.get_world_state("moise")
    assert st["ok"] is True
    assert "machine" in st and "memoire" in st and "code" in st and "graphe" in st
