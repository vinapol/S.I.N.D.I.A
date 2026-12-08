"""Cap 13 — le barème existe ; l'exécution réelle est marquée podman."""

from __future__ import annotations

import shutil

import pytest

from ide.batterie_cap13 import CASES, score_cap13


def test_rubric_is_five_items_ten_points():
    assert len(CASES) == 5
    out = score_cap13(results={cid: 2 for cid, _ in CASES})
    if shutil.which("podman"):
        assert out["score"] == 10
        assert out["max"] == 10
    else:
        # sans podman on ne crédite pas le fake
        assert out["score"] == 0
        assert out["max"] == 10
        assert all(r["score"] == 0 for r in out["results"])


@pytest.mark.podman
def test_cap13_live_portfolio_not_run_here():
    if shutil.which("podman") is None:
        pytest.skip("podman absent — cap 13 non exécutée")
    pytest.skip("image sindia-ide-base non construite dans cette session")
