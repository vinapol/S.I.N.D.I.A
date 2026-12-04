"""Anti-spam présence — miroir logique de presenceFacts.ts (pas de DOM)."""

from __future__ import annotations


def presence_would_emit(
    last_kind: str | None,
    last_element: str | None,
    last_at: float,
    kind: str,
    element: str,
    now: float,
    min_interval_ms: float = 60_000,
) -> bool:
    if last_kind != kind or last_element != element:
        return True
    return (now - last_at) >= min_interval_ms


def test_presence_emits_on_state_change():
    assert presence_would_emit(None, None, 0, "present", "moise", 1000)
    assert presence_would_emit("present", "moise", 1000, "absent", "moise", 1100)


def test_presence_antispam_same_state():
    assert not presence_would_emit("present", "moise", 1000, "present", "moise", 30_000)
    assert presence_would_emit("present", "moise", 1000, "present", "moise", 61_000)


def test_presence_different_person_emits():
    assert presence_would_emit("present", "alice", 1000, "present", "bob", 1100)
