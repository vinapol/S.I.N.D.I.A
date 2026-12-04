"""Symbolisation PhysState / téléphone → faits du **graphe physique** isolé.

Partition : ``{user_id}__phys`` (voir ``world.phys_graph``).
Ne pollue pas le graphe métier (intents, mail, factures…).
"""

from __future__ import annotations

from typing import Any

from core.relations_store import norm_symbol
from world.phys_graph import phys_graph_user_id


def _facts_from_state(state: dict[str, Any]) -> list[dict[str, Any]]:
    facts: list[dict[str, Any]] = []
    scene = norm_symbol(str(state.get("scene") or "phys"))
    facts.append({"kind": "instance", "el": scene, "set": "scene_phys"})
    for b in state.get("bodies") or []:
        bid = norm_symbol(str(b.get("id") or ""))
        if not bid:
            continue
        label = norm_symbol(str(b.get("label") or bid))
        facts.append({"kind": "instance", "el": bid, "set": "rigid_body"})
        if label and label != bid:
            facts.append({"kind": "instance", "el": bid, "set": label})
        if b.get("static"):
            facts.append({"kind": "instance", "el": bid, "set": "statique"})
        if b.get("on_ground") and not b.get("static"):
            facts.append({"kind": "pair", "rel": "sur", "a": bid, "b": "sol"})
            facts.append({"kind": "instance", "el": bid, "set": "pose"})
        if b.get("falling"):
            facts.append({"kind": "instance", "el": bid, "set": "en_chute"})
            facts.append({"kind": "pair", "rel": "en_chute", "a": bid, "b": scene})
        y = float(b.get("y") or 0.0)
        band = "haut" if y >= 3.0 else ("milieu" if y >= 1.2 else "bas")
        facts.append({"kind": "pair", "rel": "hauteur_bande", "a": bid, "b": band})
    return facts


def _write_facts(graph_uid: str, facts: list[dict[str, Any]]) -> tuple[int, list[str]]:
    written = 0
    errors: list[str] = []
    try:
        from tools.inference_tools import assert_instance, assert_pair, assert_subset

        assert_subset(graph_uid, "rigid_body", "entite_phys")
        assert_subset(graph_uid, "scene_phys", "entite_phys")
        assert_subset(graph_uid, "en_chute", "entite_phys")
        assert_subset(graph_uid, "capteur_phys", "entite_phys")
        assert_subset(graph_uid, "entite_phys", "entite")
        for f in facts:
            try:
                if f["kind"] == "instance":
                    r = assert_instance(graph_uid, f["el"], f["set"])
                else:
                    r = assert_pair(graph_uid, f["rel"], f["a"], f["b"])
                if r.get("ok"):
                    written += 1
                else:
                    errors.append(str(r.get("error") or r))
            except Exception as exc:
                errors.append(str(exc))
    except Exception as exc:
        errors.append(str(exc))
    return written, errors


def symbolize_phys_state(
    user_id: str,
    state: dict[str, Any],
    *,
    write: bool = False,
) -> dict[str, Any]:
    """Produit des faits ; si write=True → graphe ``{user}__phys`` uniquement."""
    facts = _facts_from_state(state)
    gid = phys_graph_user_id(user_id)
    written = 0
    errors: list[str] = []
    if write:
        written, errors = _write_facts(gid, facts)
    return {
        "ok": True,
        "facts": facts,
        "written": written if write else 0,
        "errors": errors[:12],
        "t": state.get("t"),
        "scene": state.get("scene"),
        "graph_user_id": gid,
        "partition": "phys",
    }


def symbolize_phone_attitude(
    user_id: str,
    sample: dict[str, Any],
    *,
    write: bool = False,
    obs_id: str | None = None,
) -> dict[str, Any]:
    """Faits d'attitude téléphone → graphe physique isolé."""
    facts: list[dict[str, Any]] = []
    pitch = sample.get("pitch")
    roll = sample.get("roll")
    tilt = sample.get("tilt")
    if tilt is None and pitch is not None:
        try:
            tilt = abs(float(pitch))
        except (TypeError, ValueError):
            tilt = None
    facts.append({"kind": "instance", "el": "telephone", "set": "capteur_phys"})
    if tilt is not None:
        try:
            t = float(tilt)
            band = "fort" if t > 0.7 else ("moyen" if t > 0.35 else "faible")
            facts.append(
                {"kind": "pair", "rel": "inclinaison", "a": "telephone", "b": band}
            )
            facts.append(
                {
                    "kind": "pair",
                    "rel": "pose_approx",
                    "a": "telephone",
                    "b": f"tilt_{band}",
                }
            )
        except (TypeError, ValueError):
            pass
    if roll is not None:
        try:
            r = abs(float(roll))
            side = "roule_fort" if r > 0.7 else "roule_ok"
            facts.append(
                {"kind": "pair", "rel": "pose_approx", "a": "telephone", "b": side}
            )
        except (TypeError, ValueError):
            pass
    if obs_id:
        oid = norm_symbol(obs_id)
        facts.append({"kind": "pair", "rel": "observe_avec", "a": oid, "b": "telephone"})

    gid = phys_graph_user_id(user_id)
    written = 0
    errors: list[str] = []
    if write:
        written, errors = _write_facts(gid, facts)
    return {
        "ok": True,
        "facts": facts,
        "written": written if write else 0,
        "errors": errors[:8],
        "obs_id": obs_id,
        "graph_user_id": gid,
        "partition": "phys",
    }
