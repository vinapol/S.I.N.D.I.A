"""Sandbox mécanique / cinématique 2D déterministe (PhysState).

Indépendant du DigitalState. Corps rigides simples + gravité + sol/murs.
Aucun bruit, aucun RNG : même état + même dt ⇒ même résultat.
"""

from __future__ import annotations

import json
import math
import os
from copy import deepcopy
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal

from core.identity import DEFAULT_USER_ID

G = float(os.getenv("PHYS_GRAVITY", "9.81"))
try:
    DEFAULT_DT = float(os.getenv("PHYS_DEFAULT_DT", str(1.0 / 60.0)))
except ValueError:
    DEFAULT_DT = 1.0 / 60.0

STORE_DIR = Path(
    os.getenv("PHYS_STORE_DIR")
    or (Path(__file__).resolve().parent.parent / "data" / "phys")
)

ShapeKind = Literal["circle", "aabb"]

SCENES = ("chute", "plan_incline", "deux_boules")


def _uid(user_id: str | None) -> str:
    return (user_id or os.getenv("DEFAULT_USER_ID") or DEFAULT_USER_ID).strip() or DEFAULT_USER_ID


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _body(
    bid: str,
    *,
    x: float,
    y: float,
    vx: float = 0.0,
    vy: float = 0.0,
    theta: float = 0.0,
    omega: float = 0.0,
    mass: float = 1.0,
    shape: ShapeKind = "circle",
    radius: float = 0.25,
    w: float = 0.5,
    h: float = 0.5,
    static: bool = False,
    label: str = "",
) -> dict[str, Any]:
    return {
        "id": bid,
        "x": float(x),
        "y": float(y),
        "vx": float(vx),
        "vy": float(vy),
        "theta": float(theta),
        "omega": float(omega),
        "mass": float(mass) if not static else 0.0,
        "shape": shape,
        "radius": float(radius),
        "w": float(w),
        "h": float(h),
        "static": bool(static),
        "label": label or bid,
        "on_ground": False,
        "falling": False,
    }


def scene_chute() -> dict[str, Any]:
    """Table (sol) + objet qui tombe."""
    return {
        "scene": "chute",
        "t": 0.0,
        "dt": DEFAULT_DT,
        "g": G,
        "bounds": {"xmin": 0.0, "xmax": 8.0, "ymin": 0.0, "ymax": 6.0},
        "bodies": [
            _body(
                "sol",
                x=4.0,
                y=0.15,
                shape="aabb",
                w=8.0,
                h=0.3,
                static=True,
                label="sol",
            ),
            _body(
                "table",
                x=3.0,
                y=1.2,
                shape="aabb",
                w=2.4,
                h=0.2,
                static=True,
                label="table",
            ),
            _body(
                "cube",
                x=3.0,
                y=3.5,
                shape="aabb",
                w=0.4,
                h=0.4,
                mass=1.0,
                label="cube",
            ),
        ],
        "events": [],
        "meta": {"description": "Cube au-dessus d'une table — chute + contact"},
    }


def scene_plan_incline() -> dict[str, Any]:
    """Plan incliné approximé par une série de plateformes + bille."""
    return {
        "scene": "plan_incline",
        "t": 0.0,
        "dt": DEFAULT_DT,
        "g": G,
        "bounds": {"xmin": 0.0, "xmax": 10.0, "ymin": 0.0, "ymax": 6.0},
        "bodies": [
            _body(
                "sol",
                x=5.0,
                y=0.15,
                shape="aabb",
                w=10.0,
                h=0.3,
                static=True,
                label="sol",
            ),
            _body(
                "rampe_haut",
                x=2.0,
                y=3.5,
                shape="aabb",
                w=2.0,
                h=0.15,
                static=True,
                label="rampe",
            ),
            _body(
                "rampe_mid",
                x=4.5,
                y=2.2,
                shape="aabb",
                w=2.0,
                h=0.15,
                static=True,
                label="rampe",
            ),
            _body(
                "bille",
                x=1.5,
                y=4.2,
                shape="circle",
                radius=0.2,
                mass=0.8,
                vx=0.8,
                label="bille",
            ),
        ],
        "events": [],
        "meta": {"description": "Bille sur plan / plateformes échelonnées"},
    }


def scene_deux_boules() -> dict[str, Any]:
    """Deux boules qui se rencontrent + sol."""
    return {
        "scene": "deux_boules",
        "t": 0.0,
        "dt": DEFAULT_DT,
        "g": G,
        "bounds": {"xmin": 0.0, "xmax": 8.0, "ymin": 0.0, "ymax": 5.0},
        "bodies": [
            _body(
                "sol",
                x=4.0,
                y=0.15,
                shape="aabb",
                w=8.0,
                h=0.3,
                static=True,
                label="sol",
            ),
            _body(
                "b1",
                x=1.5,
                y=1.0,
                shape="circle",
                radius=0.3,
                mass=1.0,
                vx=2.5,
                label="boule_gauche",
            ),
            _body(
                "b2",
                x=5.5,
                y=1.0,
                shape="circle",
                radius=0.3,
                mass=1.0,
                vx=-1.0,
                label="boule_droite",
            ),
        ],
        "events": [],
        "meta": {"description": "Collision élastique approximative entre 2 boules"},
    }


def make_scene(name: str = "chute") -> dict[str, Any]:
    name = (name or "chute").strip().lower()
    if name == "plan_incline":
        return scene_plan_incline()
    if name in {"deux_boules", "deux_balles"}:
        return scene_deux_boules()
    return scene_chute()


def _extents(b: dict[str, Any]) -> tuple[float, float, float, float]:
    """xmin, xmax, ymin, ymax."""
    if b["shape"] == "circle":
        r = float(b["radius"])
        return b["x"] - r, b["x"] + r, b["y"] - r, b["y"] + r
    hw, hh = float(b["w"]) / 2.0, float(b["h"]) / 2.0
    return b["x"] - hw, b["x"] + hw, b["y"] - hh, b["y"] + hh


def _overlap_aabb(
    a: dict[str, Any], b: dict[str, Any]
) -> tuple[float, float] | None:
    """Pénétration (px, py) si overlap, sinon None. px/py > 0 = profondeur."""
    ax0, ax1, ay0, ay1 = _extents(a)
    bx0, bx1, by0, by1 = _extents(b)
    ox = min(ax1, bx1) - max(ax0, bx0)
    oy = min(ay1, by1) - max(ay0, by0)
    if ox <= 0 or oy <= 0:
        return None
    return ox, oy


def _resolve_static(dyn: dict[str, Any], st: dict[str, Any], events: list) -> None:
    hit = _overlap_aabb(dyn, st)
    if not hit:
        return
    ox, oy = hit
    # Résoudre sur l'axe de moindre pénétration
    if oy <= ox:
        # vertical — pousser vers le haut si centre dyn au-dessus
        if dyn["y"] >= st["y"]:
            dyn["y"] += oy
            if dyn["vy"] < 0:
                dyn["vy"] = 0.0
            dyn["on_ground"] = True
            dyn["falling"] = False
            events.append(
                {
                    "type": "contact",
                    "a": dyn["id"],
                    "b": st["id"],
                    "axis": "y",
                }
            )
        else:
            dyn["y"] -= oy
            if dyn["vy"] > 0:
                dyn["vy"] = 0.0
            events.append(
                {
                    "type": "contact",
                    "a": dyn["id"],
                    "b": st["id"],
                    "axis": "y",
                }
            )
    else:
        if dyn["x"] >= st["x"]:
            dyn["x"] += ox
        else:
            dyn["x"] -= ox
        dyn["vx"] = 0.0
        events.append(
            {
                "type": "contact",
                "a": dyn["id"],
                "b": st["id"],
                "axis": "x",
            }
        )


def _resolve_circles(a: dict[str, Any], b: dict[str, Any], events: list) -> None:
    if a.get("static") or b.get("static"):
        return
    if a["shape"] != "circle" or b["shape"] != "circle":
        return
    dx = b["x"] - a["x"]
    dy = b["y"] - a["y"]
    dist = math.hypot(dx, dy)
    min_d = float(a["radius"]) + float(b["radius"])
    if dist <= 1e-9 or dist >= min_d:
        return
    nx, ny = dx / dist, dy / dist
    overlap = min_d - dist
    # Séparation égale
    a["x"] -= nx * overlap * 0.5
    a["y"] -= ny * overlap * 0.5
    b["x"] += nx * overlap * 0.5
    b["y"] += ny * overlap * 0.5
    # Échange composante normale (masse égale simplifiée + masses)
    ma, mb = max(a["mass"], 1e-6), max(b["mass"], 1e-6)
    va_n = a["vx"] * nx + a["vy"] * ny
    vb_n = b["vx"] * nx + b["vy"] * ny
    # 1D elastic
    va_n2 = (va_n * (ma - mb) + 2 * mb * vb_n) / (ma + mb)
    vb_n2 = (vb_n * (mb - ma) + 2 * ma * va_n) / (ma + mb)
    a["vx"] += (va_n2 - va_n) * nx
    a["vy"] += (va_n2 - va_n) * ny
    b["vx"] += (vb_n2 - vb_n) * nx
    b["vy"] += (vb_n2 - vb_n) * ny
    events.append({"type": "collision", "a": a["id"], "b": b["id"]})


def step(state: dict[str, Any], dt: float | None = None) -> dict[str, Any]:
    """Un pas déterministe. Retourne un nouvel état (copie)."""
    st = deepcopy(state)
    h = float(dt if dt is not None else st.get("dt") or DEFAULT_DT)
    if h <= 0:
        h = DEFAULT_DT
    g = float(st.get("g") or G)
    bounds = st.get("bounds") or {"xmin": 0.0, "xmax": 8.0, "ymin": 0.0, "ymax": 6.0}
    events: list[dict[str, Any]] = []
    bodies = list(st.get("bodies") or [])

    for b in bodies:
        if b.get("static"):
            b["on_ground"] = True
            b["falling"] = False
            continue
        b["on_ground"] = False
        # Intégration Euler explicite
        b["vy"] -= g * h
        b["x"] += b["vx"] * h
        b["y"] += b["vy"] * h
        b["theta"] += b["omega"] * h
        was_falling = bool(b.get("falling"))
        b["falling"] = b["vy"] < -0.05
        if b["falling"] and not was_falling:
            events.append({"type": "chute", "a": b["id"]})

        # Murs / plafond / sol monde
        x0, x1, y0, y1 = _extents(b)
        if x0 < bounds["xmin"]:
            b["x"] += bounds["xmin"] - x0
            b["vx"] = abs(b["vx"]) * 0.4
        if x1 > bounds["xmax"]:
            b["x"] -= x1 - bounds["xmax"]
            b["vx"] = -abs(b["vx"]) * 0.4
        if y0 < bounds["ymin"]:
            b["y"] += bounds["ymin"] - y0
            if b["vy"] < 0:
                b["vy"] = 0.0
            b["on_ground"] = True
            b["falling"] = False
            events.append({"type": "contact", "a": b["id"], "b": "world_floor", "axis": "y"})
        if y1 > bounds["ymax"]:
            b["y"] -= y1 - bounds["ymax"]
            if b["vy"] > 0:
                b["vy"] = 0.0

    # Collisions static ↔ dynamic puis dynamic ↔ dynamic
    statics = [b for b in bodies if b.get("static")]
    dyns = [b for b in bodies if not b.get("static")]
    for d in dyns:
        for s in statics:
            _resolve_static(d, s, events)
    for i, a in enumerate(dyns):
        for b in dyns[i + 1 :]:
            _resolve_circles(a, b, events)
            # AABB dyn-dyn (séparation simple)
            if a["shape"] == "aabb" or b["shape"] == "aabb":
                hit = _overlap_aabb(a, b)
                if hit:
                    ox, oy = hit
                    if oy <= ox:
                        push = oy * 0.5
                        if a["y"] >= b["y"]:
                            a["y"] += push
                            b["y"] -= push
                        else:
                            a["y"] -= push
                            b["y"] += push
                        a["vy"] = b["vy"] = 0.0
                    else:
                        push = ox * 0.5
                        if a["x"] >= b["x"]:
                            a["x"] += push
                            b["x"] -= push
                        else:
                            a["x"] -= push
                            b["x"] += push
                        a["vx"] *= -0.5
                        b["vx"] *= -0.5
                    events.append({"type": "collision", "a": a["id"], "b": b["id"]})

    st["bodies"] = bodies
    st["t"] = float(st.get("t") or 0.0) + h
    st["dt"] = h
    st["events"] = (st.get("events") or [])[-40:] + events
    st["last_step_events"] = events
    st["updated_at"] = _now()
    return st


def step_n(
    state: dict[str, Any],
    n: int = 1,
    dt: float | None = None,
) -> dict[str, Any]:
    n = max(1, min(int(n), 600))
    st = state
    all_ev: list[dict[str, Any]] = []
    for _ in range(n):
        st = step(st, dt=dt)
        all_ev.extend(st.get("last_step_events") or [])
    st["batch_events"] = all_ev[-80:]
    return st


def simulate_phys(
    state: dict[str, Any] | None = None,
    *,
    scene: str | None = None,
    n: int = 60,
    dt: float | None = None,
) -> dict[str, Any]:
    """Contrefactuel : copie d'état, n steps, zéro WRITE graphe/store."""
    base = deepcopy(state) if state else make_scene(scene or "chute")
    final = step_n(base, n=n, dt=dt)
    return {
        "ok": True,
        "mode": "simulate_phys",
        "scene": final.get("scene"),
        "n": n,
        "dt": dt if dt is not None else final.get("dt"),
        "t0": float(base.get("t") or 0.0),
        "t1": float(final.get("t") or 0.0),
        "state": final,
        "events": final.get("batch_events") or [],
        "summary": _summarize(final),
    }


def _summarize(state: dict[str, Any]) -> dict[str, Any]:
    falling = [b["id"] for b in (state.get("bodies") or []) if b.get("falling")]
    grounded = [
        b["id"]
        for b in (state.get("bodies") or [])
        if b.get("on_ground") and not b.get("static")
    ]
    return {
        "t": state.get("t"),
        "falling": falling,
        "grounded": grounded,
        "n_bodies": len(state.get("bodies") or []),
        "n_events": len(state.get("batch_events") or state.get("last_step_events") or []),
    }


# ── Store par user ──────────────────────────────────────────────────────────


def _path(user_id: str) -> Path:
    STORE_DIR.mkdir(parents=True, exist_ok=True)
    return STORE_DIR / f"{_uid(user_id)}.json"


def load_state(user_id: str | None = None) -> dict[str, Any]:
    uid = _uid(user_id)
    p = _path(uid)
    if p.is_file():
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and raw.get("bodies"):
                raw["user_id"] = uid
                return raw
        except Exception:
            pass
    st = make_scene("chute")
    st["user_id"] = uid
    return st


def save_state(user_id: str | None, state: dict[str, Any]) -> dict[str, Any]:
    uid = _uid(user_id)
    st = deepcopy(state)
    st["user_id"] = uid
    st["saved_at"] = _now()
    p = _path(uid)
    p.write_text(json.dumps(st, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return st


def reset_state(user_id: str | None = None, scene: str = "chute") -> dict[str, Any]:
    st = make_scene(scene)
    return save_state(user_id, st)


def get_state(user_id: str | None = None) -> dict[str, Any]:
    return load_state(user_id)


def step_user(
    user_id: str | None = None,
    *,
    n: int = 1,
    dt: float | None = None,
    symbolize: bool = False,
) -> dict[str, Any]:
    uid = _uid(user_id)
    st = load_state(uid)
    st = step_n(st, n=n, dt=dt)
    save_state(uid, st)
    out: dict[str, Any] = {
        "ok": True,
        "user_id": uid,
        "state": st,
        "summary": _summarize(st),
        "events": st.get("batch_events") or st.get("last_step_events") or [],
    }
    if symbolize:
        from world.phys_symbols import symbolize_phys_state

        out["symbols"] = symbolize_phys_state(uid, st, write=True)
    return out


def list_scenes() -> list[dict[str, str]]:
    return [
        {"id": "chute", "label": "Cube chute / table"},
        {"id": "plan_incline", "label": "Plan incliné (plateformes)"},
        {"id": "deux_boules", "label": "Deux boules"},
    ]
