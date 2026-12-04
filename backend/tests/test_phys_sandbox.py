"""Sandbox mécanique déterministe + téléphone + calibration."""

from __future__ import annotations


def test_step_deterministic(tmp_path, monkeypatch):
    from world import phys_state as ps

    monkeypatch.setattr(ps, "STORE_DIR", tmp_path)
    a = ps.make_scene("chute")
    b = ps.make_scene("chute")
    for _ in range(30):
        a = ps.step(a, dt=1 / 60)
        b = ps.step(b, dt=1 / 60)
    bodies_a = {x["id"]: (x["x"], x["y"], x["vx"], x["vy"]) for x in a["bodies"]}
    bodies_b = {x["id"]: (x["x"], x["y"], x["vx"], x["vy"]) for x in b["bodies"]}
    assert bodies_a == bodies_b
    assert a["t"] == b["t"]


def test_chute_cube_hits_table_or_ground(tmp_path, monkeypatch):
    from world import phys_state as ps

    monkeypatch.setattr(ps, "STORE_DIR", tmp_path)
    st = ps.make_scene("chute")
    cube0 = next(b for b in st["bodies"] if b["id"] == "cube")
    y0 = cube0["y"]
    st = ps.step_n(st, n=180, dt=1 / 60)
    cube = next(b for b in st["bodies"] if b["id"] == "cube")
    assert cube["y"] < y0
    assert cube["on_ground"] or cube["y"] < 2.0
    ev_types = {e["type"] for e in (st.get("batch_events") or [])}
    assert "chute" in ev_types or "contact" in ev_types


def test_deux_boules_collision_event(tmp_path, monkeypatch):
    from world import phys_state as ps

    monkeypatch.setattr(ps, "STORE_DIR", tmp_path)
    st = ps.step_n(ps.make_scene("deux_boules"), n=120, dt=1 / 60)
    types = {e["type"] for e in (st.get("batch_events") or st.get("events") or [])}
    assert "collision" in types or "contact" in types


def test_reset_step_persist(tmp_path, monkeypatch):
    from world import phys_state as ps

    monkeypatch.setattr(ps, "STORE_DIR", tmp_path)
    st = ps.reset_state("moise", scene="chute")
    assert st["scene"] == "chute"
    out = ps.step_user("moise", n=5)
    assert out["ok"]
    assert out["state"]["t"] > 0
    loaded = ps.get_state("moise")
    assert abs(loaded["t"] - out["state"]["t"]) < 1e-9


def test_simulate_phys_zero_write_copy(tmp_path, monkeypatch):
    from world import phys_state as ps

    monkeypatch.setattr(ps, "STORE_DIR", tmp_path)
    ps.reset_state("moise", scene="chute")
    before = ps.get_state("moise")
    sim = ps.simulate_phys(before, n=40)
    assert sim["ok"]
    assert sim["t1"] > sim["t0"]
    after = ps.get_state("moise")
    assert after["t"] == before["t"]  # store inchangé


def test_symbolize_facts(tmp_path, monkeypatch):
    from world import phys_state as ps
    from world.phys_graph import phys_graph_user_id
    from world.phys_symbols import symbolize_phys_state

    monkeypatch.setattr(ps, "STORE_DIR", tmp_path)
    st = ps.step_n(ps.make_scene("chute"), n=90)
    out = symbolize_phys_state("moise", st, write=False)
    assert out["ok"]
    assert out["graph_user_id"] == phys_graph_user_id("moise")
    assert out["partition"] == "phys"
    kinds = {f["kind"] for f in out["facts"]}
    assert "instance" in kinds
    assert any(f.get("set") == "rigid_body" for f in out["facts"])


def test_symbolize_writes_phys_partition_not_main(monkeypatch):
    from world.phys_graph import phys_graph_user_id
    from world.phys_symbols import symbolize_phys_state

    calls: list[str] = []

    def fake_subset(uid, child, parent):
        calls.append(uid)
        return {"ok": True}

    def fake_inst(uid, el, set_name):
        calls.append(uid)
        return {"ok": True}

    def fake_pair(uid, rel, a, b):
        calls.append(uid)
        return {"ok": True}

    import tools.inference_tools as it

    monkeypatch.setattr(it, "assert_subset", fake_subset)
    monkeypatch.setattr(it, "assert_instance", fake_inst)
    monkeypatch.setattr(it, "assert_pair", fake_pair)

    st = {
        "scene": "chute",
        "t": 0.5,
        "bodies": [
            {
                "id": "cube",
                "label": "cube",
                "y": 1.0,
                "static": False,
                "on_ground": True,
                "falling": False,
            }
        ],
    }
    out = symbolize_phys_state("moise", st, write=True)
    assert out["ok"]
    assert out["written"] >= 1
    gid = phys_graph_user_id("moise")
    assert gid == "moise__phys"
    assert calls
    assert all(u == gid for u in calls)
    assert "moise" not in calls  # jamais le graphe métier


def test_phone_ingest_and_attitude(tmp_path, monkeypatch):
    from world import phys_phone as pp

    monkeypatch.setattr(pp, "STORE_DIR", tmp_path)
    out = pp.ingest_samples(
        "moise",
        [{"ax": 0.1, "ay": 0.2, "az": 9.5, "capteur": "phone_imu"}],
        symbolize=False,
    )
    assert out["ok"] and out["n_added"] == 1
    assert out["last"].get("pitch") is not None
    st = pp.get_phone_status("moise")
    assert st["n_samples"] >= 1


def test_phone_symbolize_with_obs(tmp_path, monkeypatch):
    from world import phys_phone as pp
    from world.phys_graph import phys_graph_user_id
    from world.phys_symbols import symbolize_phone_attitude

    monkeypatch.setattr(pp, "STORE_DIR", tmp_path)
    facts = symbolize_phone_attitude(
        "moise",
        {"pitch": 0.9, "roll": 0.1, "tilt": 0.9},
        write=False,
        obs_id="obs_abc",
    )
    assert facts["graph_user_id"] == phys_graph_user_id("moise")
    assert any(f.get("rel") == "inclinaison" for f in facts["facts"])
    assert any(f.get("rel") == "observe_avec" for f in facts["facts"])


def test_phone_ingest_symbolize_writes_phys_partition(tmp_path, monkeypatch):
    from world import phys_phone as pp
    from world.phys_graph import phys_graph_user_id

    monkeypatch.setattr(pp, "STORE_DIR", tmp_path)
    calls: list[str] = []

    def fake_subset(uid, child, parent):
        calls.append(uid)
        return {"ok": True}

    def fake_inst(uid, el, set_name):
        calls.append(uid)
        return {"ok": True}

    def fake_pair(uid, rel, a, b):
        calls.append(uid)
        return {"ok": True}

    import tools.inference_tools as it

    monkeypatch.setattr(it, "assert_subset", fake_subset)
    monkeypatch.setattr(it, "assert_instance", fake_inst)
    monkeypatch.setattr(it, "assert_pair", fake_pair)

    out = pp.ingest_samples(
        "moise",
        [{"ax": 0.0, "ay": 0.0, "az": 9.8}],
        symbolize=True,
        obs_id="obs_imu_1",
    )
    assert out["ok"]
    assert out.get("symbols", {}).get("ok")
    gid = phys_graph_user_id("moise")
    assert calls
    assert all(u == gid for u in calls)


def test_predict_then_calibrate(tmp_path, monkeypatch):
    from world import phys_state as ps
    from world import phys_predict as pred
    from world import phys_phone as pp

    monkeypatch.setattr(ps, "STORE_DIR", tmp_path)
    monkeypatch.setattr(pred, "STORE_DIR", tmp_path)
    monkeypatch.setattr(pp, "STORE_DIR", tmp_path)

    ps.reset_state("moise", scene="chute")
    # Avance un peu le monde réel
    ps.step_user("moise", n=10)
    p = pred.predict_phys("moise", n=30)
    assert p["ok"]
    assert p["prediction"]["confidence"] > 0
    # Avance encore = « observation »
    ps.step_user("moise", n=30)
    c = pred.calibrate_phys("moise")
    assert c["ok"]
    assert 0.05 <= c["confidence"] <= 0.95
    status = pred.phys_status("moise")
    assert status["calibration"]["n_calibrations"] >= 1
