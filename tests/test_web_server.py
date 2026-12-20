"""Tests for the live CityFlow-Lite web simulation session and HTTP API."""

from __future__ import annotations

import json
from pathlib import Path
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from cityflow_lite.web_server import (
    SimulationSession,
    create_http_server,
)


def _post_json(url: str, payload: dict[str, object]) -> tuple[int, dict[str, object]]:
    """Send a JSON POST request and return (status_code, parsed_body)."""
    data = json.dumps(payload).encode("utf-8")
    req = Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urlopen(req, timeout=10.0) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))
    except HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def _get_text(url: str) -> tuple[int, str, str]:
    """Send a GET request and return (status_code, content_type, text_body)."""
    with urlopen(url, timeout=10.0) as resp:
        return (
            resp.status,
            resp.headers.get("Content-Type", ""),
            resp.read().decode("utf-8"),
        )


def test_session_initial_snapshot_and_invariants() -> None:
    """Verify initial snapshot structure, rule ownership, and _check_rep()."""
    session = SimulationSession(preset="baseline")
    try:
        assert session._check_rep()
        snap = session.snapshot()

        assert snap["step"] == 0
        assert snap["preset"] == "baseline"
        assert len(snap["network"]["roads"]) == 4
        assert len(snap["network"]["intersections"]) == 4
        assert {i["id"] for i in snap["network"]["intersections"]} == {
            "int_1",
            "int_2",
            "int_3",
            "int_4",
        }
        assert {r["id"] for r in snap["network"]["roads"]} == {
            "road_A",
            "road_B",
            "road_C",
            "road_D",
        }
        assert len(snap["rules"]) == 10
        assert {rule["id"] for rule in snap["rules"]} == {
            f"r{i}" for i in range(1, 11)
        }
        assert "policy" in snap["metrics"]
        assert "fixed" in snap["metrics"]
        assert isinstance(snap["vehicles"], list)
        assert isinstance(snap["recent_events"], list)
    finally:
        session.close()


def test_session_step_advances_lockstep_policy_and_fixed_deterministically() -> None:
    """Confirm lockstep policy and fixed-time runs advance identically per seed."""
    s1 = SimulationSession(preset="rush")
    s2 = SimulationSession(preset="rush")
    try:
        snap1 = s1.step(8)
        snap2 = s2.step(8)

        assert snap1["step"] == 8
        assert snap2["step"] == 8
        assert snap1["metrics"]["policy"] == snap2["metrics"]["policy"]
        assert snap1["metrics"]["fixed"] == snap2["metrics"]["fixed"]
        assert snap1["vehicles"] == snap2["vehicles"]
        assert len(snap1["vehicles"]) > 0
        assert snap1["metrics"]["policy"]["rules_fired"] > 0
        assert len(snap1["metrics"]["history"]) == 9
    finally:
        s1.close()
        s2.close()


def test_rush_and_emergency_presets_use_valid_connected_routes() -> None:
    """Ensure rush and emergency presets initialize cleanly and trigger rules."""
    rush = SimulationSession(preset="rush")
    try:
        snap_rush = rush.step(6)
        assert snap_rush["preset"] == "rush"
        r10 = next(rule for rule in snap_rush["rules"] if rule["id"] == "r10")
        assert r10["fire_count"] > 0
        assert r10["target_ids"]
    finally:
        rush.close()

    emg = SimulationSession(preset="emergency")
    try:
        snap_emg = emg.snapshot()
        assert snap_emg["preset"] == "emergency"
        assert len(snap_emg["rules"]) == 10
        assert {rule["id"] for rule in snap_emg["rules"]} == {f"r{i}" for i in range(1, 11)}
        emg_after = emg.step(28)
        assert emg_after["step"] == 28
        assert emg_after["metrics"]["policy"]["rules_fired"] > 0
        # Emergency flow runs road_B -> road_A and triggers native RULE r6 at int_1.
        r6 = next(rule for rule in emg_after["rules"] if rule["id"] == "r6")
        assert r6["fire_count"] >= 1
        assert r6["apply_count"] >= 1
        assert r6["effective_count"] >= 1
    finally:
        emg.close()


def test_effective_vs_noop_detection_for_repeated_set_cycle() -> None:
    """Only state-changing set_cycle(int_1, 90) applications count as effective."""
    session = SimulationSession(
        preset="rush",
        policy_text="RULE r10: IF time_of_day IN_RANGE(7, 9) THEN set_cycle(int_1, 90)\n",
    )
    try:
        snap = session.step(4)
        r10 = next(rule for rule in snap["rules"] if rule["id"] == "r10")
        assert r10["fire_count"] == 4
        assert r10["apply_count"] == 4
        assert r10["effective_count"] == 1
        assert snap["metrics"]["policy"]["actions_effective"] == 1
        assert snap["metrics"]["policy"]["actions_applied"] == 4
        r10_events = [ev for ev in snap["recent_events"] if ev["rule_id"] == "r10"]
        assert len(r10_events) == 4
        assert r10_events[0]["effective"] is False
        assert r10_events[-1]["effective"] is True
    finally:
        session.close()


def test_validate_dsl_and_invalid_reset_do_not_corrupt_running_session() -> None:
    """Reject syntax or semantic DSL errors cleanly without altering active state."""
    session = SimulationSession(preset="baseline")
    try:
        session.step(3)

        bad_syntax = session.validate_dsl("RULE broken IF waiting(lane_N1) > 5")
        assert bad_syntax["valid"] is False
        assert len(bad_syntax["syntax_issues"]) >= 1

        bad_semantic = session.validate_dsl(
            "RULE ghost: IF waiting(lane_DOES_NOT_EXIST) > 5 THEN next_phase(int_1)"
        )
        assert bad_semantic["valid"] is False
        assert len(bad_semantic["validation_problems"]) >= 1

        good = session.validate_dsl(
            "RULE ok: IF waiting(lane_N1) > 5 THEN set_phase(int_1, NS_GREEN)"
        )
        assert good["valid"] is True
        assert good["syntax_issues"] == []
        assert good["validation_problems"] == []

        with pytest.raises(ValueError):
            session.reset(policy_text="RULE bad: IF waiting(no_lane) > 1 THEN next_phase(int_1)")

        # Active session remains intact at step 3.
        still_alive = session.snapshot()
        assert still_alive["step"] == 3
        assert len(still_alive["rules"]) == 10
    finally:
        session.close()


def test_http_endpoints_and_clean_shutdown_leave_no_leaked_threads() -> None:
    """Exercise GET /, GET /api/state, POST /api/step, /api/validate, /api/reset."""
    before_threads = {t.name for t in threading.enumerate() if t.name.startswith("agent-")}
    frontend_dir = Path(__file__).resolve().parents[1] / "frontend"
    session = SimulationSession(preset="baseline")
    server = create_http_server(session, host="127.0.0.1", port=0, frontend_dir=frontend_dir)
    port = server.server_address[1]
    base_url = f"http://127.0.0.1:{port}"
    server_thread = threading.Thread(target=server.serve_forever, daemon=True)
    server_thread.start()

    try:
        status_state, _, body_state = _get_text(f"{base_url}/api/state")
        assert status_state == 200
        assert json.loads(body_state)["step"] == 0

        status_step, step_body = _post_json(f"{base_url}/api/step", {"count": 4})
        assert status_step == 200
        assert step_body["step"] == 4

        status_bad_step, bad_step_body = _post_json(f"{base_url}/api/step", {"count": -2})
        assert status_bad_step == 400
        assert "error" in bad_step_body

        status_val, val_body = _post_json(
            f"{base_url}/api/validate",
            {"policy_text": "RULE bad: IF waiting(unknown_lane) > 0 THEN next_phase(int_1)"},
        )
        assert status_val == 200
        assert val_body["valid"] is False

        status_reset, reset_body = _post_json(
            f"{base_url}/api/reset",
            {"preset": "rush"},
        )
        assert status_reset == 200
        assert reset_body["step"] == 0
        assert reset_body["preset"] == "rush"

        status_bad_reset, _ = _post_json(
            f"{base_url}/api/reset",
            {"preset": "unknown_preset"},
        )
        assert status_bad_reset == 400

        status_emg, emg_body = _post_json(f"{base_url}/api/spawn_emergency", {})
        assert status_emg == 200
        assert emg_body["emergency_spawned"]["spawned"] is True
        assert emg_body["emergency_spawned"]["road_id"] == "road_B"
        emg_id = emg_body["emergency_spawned"]["vehicle_id"]
        assert any(v["id"] == emg_id and v["emergency"] for v in emg_body["vehicles"])

        status_after_emg, after_emg = _post_json(f"{base_url}/api/step", {"count": 1})
        assert status_after_emg == 200
        r6 = next(rule for rule in after_emg["rules"] if rule["id"] == "r6")
        assert r6["fire_count"] >= 1
        assert r6["effective_count"] >= 1
    finally:
        server.shutdown()
        server.server_close()
        server_thread.join(timeout=2.0)
        session.close()

    after_threads = {t.name for t in threading.enumerate() if t.name.startswith("agent-")}
    assert after_threads - before_threads == set()


def test_arterial_preset_layout_fixed_view_and_emg_trigger() -> None:
    """Verify arterial preset exposes 14 rules, geometry, fixed_view, and spawns on road_w_in."""
    session = SimulationSession(preset="arterial")
    try:
        snap = session.snapshot()
        assert snap["preset"] == "arterial"
        assert len(snap["rules"]) == 14
        assert len(snap["network"]["roads"]) == 14
        assert len(snap["network"]["intersections"]) == 8
        assert sum(1 for i in snap["network"]["intersections"] if not i["virtual"]) == 2
        assert sum(1 for i in snap["network"]["intersections"] if i["virtual"]) == 6
        assert all("x" in i and "y" in i for i in snap["network"]["intersections"])
        assert "fixed_view" in snap
        assert len(snap["fixed_view"]["intersections"]) == 8
        # Only signalized intersections get active worker threads.
        assert len(session._workers) == 2

        spawned = session.spawn_emergency()
        assert spawned["emergency_spawned"]["spawned"] is True
        assert spawned["emergency_spawned"]["road_id"] == "road_w_in"
        after = session.step(1)
        r1 = next(rule for rule in after["rules"] if rule["id"] == "r1")
        assert r1["fire_count"] >= 1
        assert r1["effective_count"] >= 1
    finally:
        session.close()
