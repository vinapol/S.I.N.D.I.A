"""Narration horodatée du recall (Phase 6) : plages temporelles + récence.

`_recall_reply` filtre les faits par la plage demandée (« ce matin », « hier »,
« depuis avant-hier »…), n'invente rien (template de secours) et horodate
chaque item. Plage vide → le dit. Quand il y a des faits, `narrate` passe
par le LLM puis le vérificateur de chiffres (repli template si invente).
"""

from __future__ import annotations

from datetime import datetime, timedelta

import pytest

import input.narrate as n


NOW = datetime(2026, 11, 23, 15, 0, 0)  # lundi 15h


def _fait(content: str, **kw) -> dict:
    dt = kw.pop("dt", NOW)
    return {
        "content": content,
        "updated_at": kw.pop("updated_at", dt.isoformat()),
        "created_at": kw.pop("created_at", dt.isoformat()),
    }


@pytest.fixture(autouse=True)
def _fix_now(monkeypatch):
    """Temps propre figé via SINDIA_NOW (Phase 8) : plus de monkeypatch datetime."""
    monkeypatch.setenv("SINDIA_NOW", NOW.isoformat())


# --- _plage -----------------------------------------------------------------


def test_plage_inexistante():
    assert n._plage("qu'as-tu observé récemment ?", NOW) is None
    assert n._plage("où j'habite ?", NOW) is None


def test_plage_hier():
    debut, fin, label = n._plage("qu'est-ce que j'ai noté hier ?", NOW)
    assert label == "hier"
    assert debut == datetime(2026, 11, 22, 0, 0, 0)
    assert fin == datetime(2026, 11, 23, 0, 0, 0)


def test_plage_avant_hier():
    debut, fin, label = n._plage("c'était quand avant-hier ?", NOW)
    assert label == "avant-hier"
    assert debut == datetime(2026, 11, 21, 0, 0, 0)
    assert fin == datetime(2026, 11, 22, 0, 0, 0)


def test_plage_ce_matin_avant_midi_ouverte():
    now = NOW.replace(hour=10)
    debut, fin, label = n._plage("qu'as-tu retenu ce matin ?", now)
    assert label == "ce matin"
    assert debut == datetime(2026, 11, 23, 0, 0, 0)
    assert fin is None  # encore le matin : la plage reste ouverte


def test_plage_ce_matin_apres_midi_bornee():
    debut, fin, label = n._plage("qu'as-tu retenu ce matin ?", NOW)
    assert label == "ce matin"
    assert debut == datetime(2026, 11, 23, 0, 0, 0)
    assert fin == datetime(2026, 11, 23, 12, 0, 0)  # 15h : seulement la matinée


def test_plage_depuis_hier_ouverte_a_droite():
    debut, fin, label = n._plage("qu'as-tu observé depuis hier ?", NOW)
    assert label == "depuis hier"
    assert debut == datetime(2026, 11, 22, 0, 0, 0)
    assert fin is None


def test_plage_depuis_avant_hier():
    debut, fin, label = n._plage("depuis avant-hier, quoi de neuf ?", NOW)
    assert label == "depuis avant-hier"
    assert debut == datetime(2026, 11, 21, 0, 0, 0)


def test_plage_aujourdhui():
    debut, fin, label = n._plage("qu'est-ce que j'ai dit aujourd'hui ?", NOW)
    assert label == "aujourd'hui"
    assert debut == datetime(2026, 11, 23, 0, 0, 0)
    assert fin is None


# --- _recall_reply -----------------------------------------------------------


def _res(*rows):
    return {"ok": True, "data": list(rows)}


def test_recall_vide_sans_plage(monkeypatch):
    monkeypatch.setattr(n, "client_for", lambda role: (None, "x"))
    out = n._recall_reply("où j'habite ?", _res())
    assert out == "Mémoire vide : rien d'enregistré."


def test_recall_plage_vide_repond_pas_hors_plage(monkeypatch):
    """Le bug historique : « ce matin » répondait une « échéance » d'hier."""
    fait_hier = _fait("échéance projet le 22/11", dt=NOW - timedelta(days=1))
    out = n._recall_reply("qu'as-tu retenu ce matin ?", _res(fait_hier))
    assert out == "Rien ce matin."
    assert "échéance" not in out


def test_recall_horodatage_minutes(monkeypatch):
    fait = _fait("j'ai déménagé à Toulouse", dt=NOW - timedelta(minutes=10))
    out = n._recall_reply("où j'habite ?", _res(fait))
    assert "Toulouse" in out
    # Template de secours : contenu utile, sans dump « Mémoire (N) »
    assert "Mémoire (" not in out


def test_recall_horodatage_hier_le_fait_est_filtre(monkeypatch):
    """Sans plage, les faits sont cités (récence si pas de score)."""
    recent = _fait("fait A", dt=NOW - timedelta(minutes=2))
    hier = _fait("fait B", dt=NOW.replace(day=22, hour=9, minute=12))
    out = n._recall_reply("qu'as-tu retenu de moi ?", _res(hier, recent))
    assert out.index("fait A") < out.index("fait B")
    assert "Mémoire (" not in out


def test_recall_filtre_la_plage_keeps_dans_plage(monkeypatch):
    matin = _fait("chargé la machine", dt=NOW.replace(hour=9))
    midi = _fait("pause déjeuner", dt=NOW.replace(hour=12, minute=30))
    out = n._recall_reply("qu'as-tu retenu ce matin ?", _res(matin, midi))
    assert "chargé la machine" in out
    assert "pause déjeuner" not in out  # borne 12h exclusive
    assert "Mémoire (" not in out


def test_recall_plus_de_cinq_resume(monkeypatch):
    rows = [
        _fait(f"fait {i}", dt=NOW - timedelta(minutes=i))
        for i in range(1, 8)
    ]
    out = n._recall_reply("qu'as-tu retenu de moi ?", _res(*rows))
    assert "Mémoire (" not in out
    assert "(+" in out and "autres" in out


def test_recall_vide_sans_llm(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("mémoire vide : pas de LLM")

    monkeypatch.setattr(n, "client_for", lambda role: (boom, "x"))
    out = n.narrate("où j'habite ?", task="recall_memory", result=_res())
    assert out == "Mémoire vide : rien d'enregistré."


def test_recall_avec_faits_passe_par_le_llm(monkeypatch):
    class _Msg:
        content = (
            "Tu proposes des sites WordPress entre 100 et 500 euros, "
            "et des sites personnalisés sur devis."
        )

    class _Choice:
        message = _Msg()

    class _Resp:
        choices = [_Choice()]

    class _Client:
        class chat:
            class completions:
                @staticmethod
                def create(**kwargs):
                    assert kwargs["temperature"] == 0.45
                    return _Resp()

    monkeypatch.setattr(n, "client_for", lambda role: (_Client(), "mock"))
    fait = _fait(
        "Sites WordPress entre 100 et 500 €, et sites personnalisés sur devis.",
        dt=NOW.replace(hour=11),
    )
    out = n.narrate(
        "quelles offres de sites je propose ?",
        task="recall_memory",
        result=_res(fait),
    )
    assert "WordPress" in out
    assert "100" in out and "500" in out
    assert "Mémoire (" not in out


def test_recall_llm_down_repli_template(monkeypatch):
    def boom(*a, **k):
        raise RuntimeError("ollama down")

    monkeypatch.setattr(n, "client_for", lambda role: (boom, "x"))
    fait = _fait("j'habite à Lyon", dt=NOW.replace(hour=11))
    out = n.narrate("où j'habite ?", task="recall_memory", result=_res(fait))
    assert "Lyon" in out
