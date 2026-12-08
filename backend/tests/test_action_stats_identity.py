"""P6b — uid vide refusé ; identité depuis le jeton (bind_user)."""

from __future__ import annotations

import pytest

import world.action_stats as st
from auth.bind_user import reset_bound_user, resolve_user_id, set_bound_user
from world.monde import Action, Atom, assemble
from world.monde_hitl import decide_proposal, list_proposals, set_queue_backend, submit_action


@pytest.fixture(autouse=True)
def _memory():
    st.set_stats_backend("memory")
    st.clear_memory()
    set_queue_backend("memory")
    yield
    st.clear_memory()


def test_empty_uid_refused_in_action_stats():
    with pytest.raises(ValueError, match="user_id requis"):
        st.action_stats("", "creer_note")
    with pytest.raises(ValueError, match="user_id requis"):
        st.action_stats(None, "creer_note")  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="user_id requis"):
        st.record_decision("  ", "creer_note", accepted=False)
    with pytest.raises(ValueError, match="user_id requis"):
        st.planning_priority("", "creer_note")


def test_empty_uid_refused_in_submit_and_decide():
    monde = assemble()
    action = Action("creer_note", add=(Atom("digital", "file", ("a.txt",), "x"),))
    out = submit_action("", action, monde)
    assert out["ok"] is False
    assert "user_id" in (out.get("error") or "")
    decided = decide_proposal("", "missing", accept=False)
    assert decided["ok"] is False
    listed = list_proposals("")
    assert listed["ok"] is False


def test_bound_token_overrides_body_uid(monkeypatch: pytest.MonkeyPatch):
    # Hors requête HTTP : auth off pour lire les stats par uid explicite.
    monkeypatch.setattr("auth.config.AUTH_ENABLED", False)
    token = set_bound_user("jeton-alice")
    try:
        assert resolve_user_id("corps-bob") == "jeton-alice"
        assert st._uid("corps-bob") == "jeton-alice"
        st.record_decision("corps-bob", "creer_note", accepted=False, now=1.0)
        # Stats sous l'identité jeton, pas sous le corps
        assert st.action_stats("jeton-alice", "creer_note", now=1.0)["has_data"] is True
        other = st.action_stats("corps-bob", "creer_note", now=1.0)
        # _uid écrase encore vers jeton-alice tant que bound
        assert other["has_data"] is True
        assert other["action_stats"]["k_rejected"] == pytest.approx(1.0)
    finally:
        reset_bound_user(token)

    # Hors jeton : corps-bob n'a rien (écritures étaient sous alice)
    assert st.action_stats("corps-bob", "creer_note", now=1.0)["has_data"] is False
    assert st.action_stats("jeton-alice", "creer_note", now=1.0)["has_data"] is True


def test_resolve_user_id_auth_on_refuses_unbound_claim(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setattr("auth.config.AUTH_ENABLED", True)
    with pytest.raises(ValueError, match="jeton"):
        resolve_user_id("corps-bob")


def test_submit_action_uses_bound_identity():
    monde = assemble()
    action = Action(
        "classer",
        add=(Atom("symbolic", "subset", ("humain", "mortel")),),
    )
    token = set_bound_user("uid-token")
    try:
        queued = submit_action("uid-spoofed", action, monde)
        assert queued["ok"] and queued["queued"]
        assert queued["proposal"]["user_id"] == "uid-token"
        listed = list_proposals("uid-spoofed")
        assert listed["ok"] and listed["count"] == 1
        assert listed["user_id"] == "uid-token"
    finally:
        reset_bound_user(token)
