"""Les conversations sans message ne doivent pas polluer la liste."""

from __future__ import annotations

from uuid import uuid4

from session import store


def test_list_excludes_empty_conversations():
    uid = f"test-empty-{uuid4().hex[:8]}"
    empty = store.create(user_id=uid, title="vide")
    filled_id = str(uuid4())
    store.ensure(filled_id, user_id=uid, title="Nouvelle conversation")
    store.save(
        filled_id,
        [{"role": "user", "content": "bonjour"}],
        user_id=uid,
        title="bonjour",
    )

    listed = store.list_for_user(uid)
    ids = {c["id"] for c in listed}
    assert empty["id"] not in ids
    assert filled_id in ids

    # cleanup
    store.delete(empty["id"])
    store.delete(filled_id)
