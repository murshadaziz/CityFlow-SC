"""Local HTTP server and lockstep simulation session for the CityFlow-Lite UI."""

from __future__ import annotations

import argparse
from collections import deque
from collections.abc import Mapping, Sequence
from http import HTTPStatus
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import threading
from urllib.parse import urlparse

from cityflow_lite.agent import IntersectionAgentWorker
from cityflow_lite.dsl.ast_nodes import (
    Action,
    And,
    Call,
    Compare,
    Cond,
    Expr,
    InRange,
    Name,
    Not,
    Number,
    Or,
    Rule,
)
from cityflow_lite.dsl.builder import build_policy
from cityflow_lite.dsl.policy import rule_owner, validate_policy
from cityflow_lite.dto import Event
from cityflow_lite.roadnet import RoadNet, load_roadnet
from cityflow_lite.simulator import Simulator, _VehicleState
from cityflow_lite.state import SharedState
from cityflow_lite.vehicle import Vehicle


_REPO_ROOT = Path(__file__).resolve().parents[2]
_EXAMPLES_DIR = _REPO_ROOT / "examples"
_DEFAULT_FRONTEND_DIR = _REPO_ROOT / "frontend"
_DEFAULT_CONFIG_PATH = _EXAMPLES_DIR / "config.json"
_DEFAULT_ROADNET_PATH = _EXAMPLES_DIR / "roadnet.json"
_DEFAULT_FLOW_PATH = _EXAMPLES_DIR / "flow.json"
_RUSH_CONFIG_PATH = _EXAMPLES_DIR / "rush_config.json"
_RUSH_FLOW_PATH = _EXAMPLES_DIR / "rush_flow.json"
_ARTERIAL_ROADNET_PATH = _EXAMPLES_DIR / "arterial_roadnet.json"
_ARTERIAL_CONFIG_PATH = _EXAMPLES_DIR / "arterial_config.json"
_ARTERIAL_FLOW_PATH = _EXAMPLES_DIR / "arterial_flow.json"
_ARTERIAL_POLICY_PATH = _REPO_ROOT / "policies" / "arterial_rules.tl"
_DEFAULT_POLICY_PATH = _REPO_ROOT / "policies" / "rules.tl"
_VALID_PRESETS = frozenset({"arterial", "baseline", "rush", "emergency"})
_FALLBACK_2X2_COORDS: dict[str, tuple[float, float]] = {
    "int_1": (0.0, 0.0),
    "int_2": (300.0, 0.0),
    "int_3": (0.0, 300.0),
    "int_4": (300.0, 300.0),
}
_HISTORY_LIMIT = 60
_RECENT_EVENTS_LIMIT = 14
_MAX_STEP_BATCH = 200
_MAX_REQUEST_BYTES = 1_048_576

_STD_VEHICLE_TEMPLATE: dict[str, float] = {
    "length": 4.0,
    "maxSpeed": 13.9,
    "minGap": 2.5,
    "headway": 1.0,
    "maxPosAcc": 2.0,
    "maxNegAcc": 4.0,
}


def _format_expr(expr: Expr) -> str:
    """Format a DSL expression AST node into compact signature text.

    Args: expr: Expression AST node.
    Returns: Compact human-readable expression string.
    Raises: None.
    Requires (pre): expr is a Call, Number, or Name AST node.
    Ensures (post): Returned string is non-empty and deterministic.
    """
    if isinstance(expr, Number):
        return str(expr.value)
    if isinstance(expr, Name):
        return expr.value
    if isinstance(expr, Call):
        args_text = ", ".join(_format_expr(arg) for arg in expr.args)
        return f"{expr.name}({args_text})"
    return str(expr)


def _format_cond(cond: Cond) -> str:
    """Format a DSL condition AST node into compact signature text.

    Args: cond: Condition AST node.
    Returns: Compact human-readable condition string.
    Raises: None.
    Requires (pre): cond is a valid condition AST node.
    Ensures (post): Returned string preserves logical grouping concisely.
    """
    if isinstance(cond, Not):
        return f"NOT {_format_cond(cond.operand)}"
    if isinstance(cond, And):
        return f"{_format_cond(cond.left)} AND {_format_cond(cond.right)}"
    if isinstance(cond, Or):
        return f"{_format_cond(cond.left)} OR {_format_cond(cond.right)}"
    if isinstance(cond, Compare):
        return f"{_format_expr(cond.left)} {cond.op} {_format_expr(cond.right)}"
    if isinstance(cond, InRange):
        return f"{_format_expr(cond.expr)} IN_RANGE({cond.low}, {cond.high})"
    if isinstance(cond, Call):
        args_text = ", ".join(_format_expr(arg) for arg in cond.args)
        return f"{cond.name}({args_text})"
    return str(cond)


def _format_action(action: Action) -> str:
    """Format a DSL Action AST node into compact signature text.

    Args: action: Action AST node.
    Returns: Compact human-readable action string.
    Raises: None.
    Requires (pre): action is a valid Action AST node.
    Ensures (post): Returned string includes action name and positional args.
    """
    args_text = ", ".join(_format_expr(arg) for arg in action.args)
    return f"{action.name}({args_text})"


def _collect_target_ids(rule: Rule, known_ids: set[str]) -> list[str]:
    """Collect ordered unique road, lane, and intersection ids referenced by a rule.

    Args: rule: Valid parsed Rule AST node.
    known_ids: Set of valid lane, road, and intersection identifiers in RoadNet.
    Returns: Ordered list of referenced network identifiers (empty if time-only).
    Raises: None.
    Requires (pre): rule satisfies its representation invariant.
    Ensures (post): Every returned id exists in known_ids with no duplicates.
    """
    found: list[str] = []

    def visit_expr(expr: Expr) -> None:
        if isinstance(expr, Name):
            if expr.value in known_ids and expr.value not in found:
                found.append(expr.value)
        elif isinstance(expr, Call):
            for arg in expr.args:
                visit_expr(arg)

    def visit_cond(cond: Cond) -> None:
        if isinstance(cond, Not):
            visit_cond(cond.operand)
        elif isinstance(cond, (And, Or)):
            visit_cond(cond.left)
            visit_cond(cond.right)
        elif isinstance(cond, Compare):
            visit_expr(cond.left)
            visit_expr(cond.right)
        elif isinstance(cond, InRange):
            visit_expr(cond.expr)
        elif isinstance(cond, Call):
            for arg in cond.args:
                visit_expr(arg)

    visit_cond(rule.condition)
    for arg in rule.action.args:
        visit_expr(arg)
    return found


def _load_intersection_layout(roadnet_path: Path) -> dict[str, dict[str, object]]:
    """Load optional canvas coordinates and virtual flags from a roadnet JSON file.

    Args: roadnet_path: Path to the roadnet JSON file.
    Returns: Mapping from intersection id to dict {'x': float, 'y': float, 'virtual': bool}.
    Raises: OSError if unreadable; ValueError if JSON is malformed.
    Requires (pre): roadnet_path exists and matches a valid RoadNet JSON schema.
    Ensures (post): Every intersection id in the file has finite x, y coordinates and a bool virtual flag.
    """
    raw = json.loads(roadnet_path.read_text(encoding="utf-8"))
    layout: dict[str, dict[str, object]] = {}
    for idx, item in enumerate(raw.get("intersections", [])):
        iid = str(item["id"])
        pt = item.get("point")
        if isinstance(pt, dict) and "x" in pt and "y" in pt:
            x, y = float(pt["x"]), float(pt["y"])
        elif iid in _FALLBACK_2X2_COORDS:
            x, y = _FALLBACK_2X2_COORDS[iid]
        else:
            x, y = float((idx % 2) * 300), float((idx // 2) * 300)
        layout[iid] = {
            "x": x,
            "y": y,
            "virtual": bool(item.get("virtual", False)),
        }
    return layout


def _preset_roadnet_path(preset: str, default_roadnet_path: Path = _DEFAULT_ROADNET_PATH) -> Path:
    """Return the roadnet JSON path associated with a named preset."""
    return _ARTERIAL_ROADNET_PATH if preset == "arterial" else default_roadnet_path


def _load_preset_inputs(
    preset: str,
    roadnet_path: Path = _DEFAULT_ROADNET_PATH,
    config_path: Path = _DEFAULT_CONFIG_PATH,
    flow_path: Path = _DEFAULT_FLOW_PATH,
    policy_path: Path = _DEFAULT_POLICY_PATH,
    rush_config_path: Path = _RUSH_CONFIG_PATH,
    rush_flow_path: Path = _RUSH_FLOW_PATH,
    arterial_roadnet_path: Path = _ARTERIAL_ROADNET_PATH,
    arterial_config_path: Path = _ARTERIAL_CONFIG_PATH,
    arterial_flow_path: Path = _ARTERIAL_FLOW_PATH,
    arterial_policy_path: Path = _ARTERIAL_POLICY_PATH,
) -> tuple[RoadNet, list[dict[str, object]], dict[str, object], str]:
    """Load roadnet, flows, config, and policy text for a named demo preset.

    Args: preset: One of 'arterial', 'baseline', 'rush', or 'emergency'.
    roadnet_path: Path to sample 2x2 roadnet JSON.
    config_path: Path to base simulation config JSON.
    flow_path: Path to base flow JSON.
    policy_path: Path to base DSL policy file.
    rush_config_path: Path to extended rush simulation config JSON.
    rush_flow_path: Path to extended rush flow JSON.
    arterial_roadnet_path: Path to twin 4-way arterial roadnet JSON.
    arterial_config_path: Path to arterial config JSON.
    arterial_flow_path: Path to arterial flow JSON.
    arterial_policy_path: Path to arterial DSL policy file.
    Returns: Tuple (roadnet, flows, config, policy_text).
    Raises: ValueError if preset is unknown; OSError if example files are unreadable.
    Requires (pre): preset is a string and example files exist on disk.
    Ensures (post): All preset routes follow valid connected RoadLinks without
        modifying any file on disk.
    """
    assert isinstance(preset, str)
    if preset not in _VALID_PRESETS:
        raise ValueError(f"unknown preset: {preset!r} (expected one of {sorted(_VALID_PRESETS)})")

    if preset == "arterial":
        art_net = load_roadnet(arterial_roadnet_path)
        art_cfg = json.loads(arterial_config_path.read_text(encoding="utf-8"))
        art_flows = json.loads(arterial_flow_path.read_text(encoding="utf-8"))
        art_policy = arterial_policy_path.read_text(encoding="utf-8")
        return art_net, art_flows, art_cfg, art_policy

    roadnet = load_roadnet(roadnet_path)
    base_config = json.loads(config_path.read_text(encoding="utf-8"))
    base_flows = json.loads(flow_path.read_text(encoding="utf-8"))
    base_policy = policy_path.read_text(encoding="utf-8")

    if preset == "baseline":
        return roadnet, base_flows, base_config, base_policy

    rush_config = json.loads(rush_config_path.read_text(encoding="utf-8"))
    rush_flows = json.loads(rush_flow_path.read_text(encoding="utf-8"))
    if preset == "rush":
        return roadnet, rush_flows, rush_config, base_policy

    # Emergency preset uses native policies/rules.tl (10 rules, real RULE r6 on road_B -> int_1).
    emg_flows = [flow for flow in rush_flows if not flow.get("emergency", False)] + [
        {
            "vehicle": dict(_STD_VEHICLE_TEMPLATE),
            "route": ["road_B", "road_A"],
            "interval": 18.0,
            "startTime": 1.0,
            "endTime": -1,
            "emergency": True,
        }
    ]
    return roadnet, emg_flows, rush_config, base_policy


class SimulationSession:
    """Thread-safe stateful wrapper stepping policy and fixed-time simulators in lockstep.

    AF: Represents one live interactive experiment comparing a DSL-controlled
        lockstep multi-threaded Simulation against a same-seed fixed-time baseline.
    RI: _preset is in _VALID_PRESETS; _step >= 0; _rules contains valid Rule AST
        nodes passing validate_policy against _roadnet; _policy_sim and _fixed_sim
        share identical seed and _step; _history is non-empty and ends at _step;
        _shared_state and _workers stay synchronized until close().
    """

    def __init__(self, preset: str = "baseline", policy_text: str | None = None) -> None:
        """Create and start a live lockstep simulation session.

        Args: preset: Initial preset ('baseline', 'rush', or 'emergency').
        policy_text: Optional custom DSL policy text overriding the preset's rules.
        Returns: None.
        Raises: ValueError for unknown preset or invalid DSL policy; AssertionError on RI failure.
        Requires (pre): Sample network files exist in examples/.
        Ensures (post): Workers are running and self._check_rep() holds.
        """
        assert isinstance(preset, str)
        self._lock = threading.Lock()
        self._closed = False
        self._preset = "baseline"
        self._policy_text = ""
        self._roadnet: RoadNet | None = None
        self._known_ids: set[str] = set()
        self._intersection_ids: tuple[str, ...] = ()
        self._all_intersection_ids: tuple[str, ...] = ()
        self._layout: dict[str, dict[str, object]] = {}
        self._rules: tuple[Rule, ...] = ()
        self._rule_meta: list[dict[str, object]] = []
        self._rule_index_by_id: dict[str, int] = {}
        self._rule_fire_counts: dict[str, int] = {}
        self._rule_apply_counts: dict[str, int] = {}
        self._rule_effective_counts: dict[str, int] = {}
        self._last_fired_ids: set[str] = set()
        self._last_applied_ids: set[str] = set()
        self._last_effective_ids: set[str] = set()
        self._total_fired = 0
        self._total_applied = 0
        self._total_effective = 0
        self._manual_emg_seq = 0
        self._policy_sim: Simulator | None = None
        self._fixed_sim: Simulator | None = None
        self._shared_state: SharedState | None = None
        self._stop_event: threading.Event | None = None
        self._workers: list[IntersectionAgentWorker] = []
        self._history: deque[dict[str, float | int]] = deque(maxlen=_HISTORY_LIMIT)
        self._recent_events: deque[dict[str, object]] = deque(maxlen=_RECENT_EVENTS_LIMIT)
        self._step = 0

        with self._lock:
            self._initialize_locked(preset=preset, policy_text=policy_text)
            assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether the session representation invariant holds (caller holds _lock)."""
        return (
            isinstance(self._preset, str)
            and self._preset in _VALID_PRESETS
            and isinstance(self._step, int)
            and not isinstance(self._step, bool)
            and self._step >= 0
            and isinstance(self._roadnet, RoadNet)
            and self._roadnet._check_rep()
            and isinstance(self._policy_sim, Simulator)
            and isinstance(self._fixed_sim, Simulator)
            and isinstance(self._rules, tuple)
            and all(isinstance(rule, Rule) and rule._check_rep() for rule in self._rules)
            and 0 <= self._total_effective <= self._total_applied <= self._total_fired
            and len(self._history) >= 1
            and int(self._history[-1]["step"]) == self._step
        )

    def _shutdown_workers_locked(self) -> None:
        """Stop and join any currently active worker threads."""
        stop_event = self._stop_event
        shared_state = self._shared_state
        workers = self._workers
        self._workers = []
        self._shared_state = None
        self._stop_event = None
        if stop_event is not None:
            stop_event.set()
        if shared_state is not None:
            shared_state.close()
        for worker in workers:
            worker.join(timeout=2.0)

    def _compile_policy(
        self, text: str, roadnet: RoadNet
    ) -> tuple[tuple[Rule, ...], list[dict[str, object]], list[str]]:
        """Parse and validate DSL policy text without altering session state."""
        rules, syntax_issues = build_policy(text)
        issue_dicts = [
            {"line": issue.line, "column": issue.column, "message": issue.message}
            for issue in syntax_issues
        ]
        problems = validate_policy(rules, roadnet) if rules else []
        if not rules and not issue_dicts:
            problems.append("policy must contain at least one valid rule")
        return rules, issue_dicts, problems

    def _initialize_locked(self, preset: str, policy_text: str | None) -> None:
        """Load inputs, validate policy strictly, and swap active simulators/workers."""
        roadnet, flows, config, preset_policy = _load_preset_inputs(preset)
        effective_policy = preset_policy if policy_text is None else policy_text
        if not isinstance(effective_policy, str):
            raise ValueError("policy_text must be a string")

        rules, issue_dicts, problems = self._compile_policy(effective_policy, roadnet)
        if issue_dicts or problems:
            parts = [
                f"line {i['line']}:{i['column']} {i['message']}" for i in issue_dicts
            ] + problems
            raise ValueError("invalid policy: " + "; ".join(parts))

        # Build new simulators and workers before tearing down existing session state.
        policy_sim = Simulator(roadnet, flows, config)
        fixed_sim = Simulator(roadnet, flows, config)
        layout = _load_intersection_layout(_preset_roadnet_path(preset))
        all_intersection_ids = tuple(sorted(roadnet.get_intersections()))
        rule_owners = {rule_owner(rule, roadnet) for rule in rules}
        intersection_ids = tuple(
            iid
            for iid in all_intersection_ids
            if not layout.get(iid, {}).get("virtual", False) or iid in rule_owners
        )
        shared_state = SharedState(intersection_ids)
        stop_event = threading.Event()
        workers = [
            IntersectionAgentWorker(
                intersection_id=iid,
                rules=rules,
                roadnet=roadnet,
                shared_state=shared_state,
                stop_event=stop_event,
            )
            for iid in intersection_ids
        ]
        for worker in workers:
            worker.daemon = True

        known_ids = set(roadnet.get_intersections()) | set(roadnet.get_roads())
        for road in roadnet.get_roads().values():
            for lane in road.get_lanes():
                known_ids.add(lane.get_lane_id())

        rule_meta = [
            {
                "id": rule.id,
                "index": rule.index,
                "owner": rule_owner(rule, roadnet),
                "condition_text": _format_cond(rule.condition),
                "action_text": _format_action(rule.action),
                "target_ids": _collect_target_ids(rule, known_ids),
            }
            for rule in rules
        ]

        self._shutdown_workers_locked()
        for worker in workers:
            worker.start()

        self._closed = False
        self._preset = preset
        self._policy_text = effective_policy
        self._roadnet = roadnet
        self._known_ids = known_ids
        self._intersection_ids = intersection_ids
        self._all_intersection_ids = all_intersection_ids
        self._layout = layout
        self._rules = rules
        self._rule_meta = rule_meta
        self._rule_index_by_id = {rule.id: idx for idx, rule in enumerate(rules)}
        self._rule_fire_counts = {rule.id: 0 for rule in rules}
        self._rule_apply_counts = {rule.id: 0 for rule in rules}
        self._rule_effective_counts = {rule.id: 0 for rule in rules}
        self._last_fired_ids = set()
        self._last_applied_ids = set()
        self._last_effective_ids = set()
        self._total_fired = 0
        self._total_applied = 0
        self._total_effective = 0
        self._manual_emg_seq = 0
        self._policy_sim = policy_sim
        self._fixed_sim = fixed_sim
        self._shared_state = shared_state
        self._stop_event = stop_event
        self._workers = workers
        self._step = 0
        self._recent_events.clear()
        self._history.clear()
        self._history.append(
            {
                "step": 0,
                "policy_att": round(policy_sim.get_average_travel_time(), 2),
                "fixed_att": round(fixed_sim.get_average_travel_time(), 2),
            }
        )

    def _serialize_sim_dynamic(self, sim: Simulator) -> dict[str, object]:
        """Serialize live intersection states and vehicle positions for a simulator."""
        assert self._roadnet is not None
        intersections_map = self._roadnet.get_intersections()
        intersections_payload: list[dict[str, object]] = []
        for iid in self._all_intersection_ids:
            intersection = intersections_map[iid]
            meta = self._layout.get(iid, {"x": 0.0, "y": 0.0, "virtual": False})
            is_virtual = bool(meta.get("virtual", False))
            tel = sim.telemetry(iid)
            signal = sim._signals[iid]
            road_links = intersection.get_road_links()
            phases = intersection.get_traffic_light().get_lightphases()
            if signal.emergency_active:
                open_indices = set(signal.emergency_link_indices)
                phase_duration = 0.0
            elif phases:
                open_indices = set(phases[signal.phase_index]["availableRoadLinks"])
                phase_duration = float(signal.phase_durations[signal.phase_index])
            else:
                open_indices = set()
                phase_duration = 0.0
            open_links = [
                {
                    "start_road": road_links[idx].start_road,
                    "end_road": road_links[idx].end_road,
                    "direction": road_links[idx].direction,
                }
                for idx in sorted(open_indices)
                if 0 <= idx < len(road_links)
            ]
            intersections_payload.append(
                {
                    "id": iid,
                    "x": float(meta.get("x", 0.0)),
                    "y": float(meta.get("y", 0.0)),
                    "virtual": is_virtual,
                    "phase_id": tel.phase_id,
                    "phase_name": tel.phase_name,
                    "phase_time": round(tel.phase_time, 2),
                    "phase_duration": round(phase_duration, 2),
                    "emergency_active": signal.emergency_active,
                    "emergency_near": tel.emergency_near,
                    "open_links": open_links,
                }
            )

        vehicles_payload: list[dict[str, object]] = []
        for state in sorted(sim._active_vehicles.values(), key=lambda s: s.vehicle.id):
            lane = sim._lane_definitions[state.lane_key]
            veh = state.vehicle
            vehicles_payload.append(
                {
                    "id": veh.id,
                    "road_id": state.lane_key[0],
                    "lane_id": lane.get_lane_id(),
                    "lane_index": state.lane_key[1],
                    "position": round(veh.position, 2),
                    "lane_length": lane.get_length(),
                    "speed": round(veh.speed, 2),
                    "max_speed": veh.max_speed,
                    "length": veh.length,
                    "emergency": veh.emergency,
                    "waiting": veh.speed < 0.1,
                }
            )

        return {
            "intersections": intersections_payload,
            "vehicles": vehicles_payload,
        }

    def _snapshot_locked(self) -> dict[str, object]:
        """Build a JSON-serializable state snapshot (caller holds _lock)."""
        assert self._roadnet is not None
        assert self._policy_sim is not None
        assert self._fixed_sim is not None
        sim = self._policy_sim
        fixed_sim = self._fixed_sim
        roads_map = self._roadnet.get_roads()
        lane_counts = sim.get_lane_vehicle_count()
        lane_waiting = sim.get_lane_waiting_vehicle_count()

        roads_payload: list[dict[str, object]] = []
        for road_id in sorted(roads_map):
            road = roads_map[road_id]
            lanes_payload = [
                {
                    "id": lane.get_lane_id(),
                    "index": lane_index,
                    "length": lane.get_length(),
                    "capacity": lane.get_capacity(),
                    "vehicle_count": lane_counts.get(lane.get_lane_id(), 0),
                    "waiting_count": lane_waiting.get(lane.get_lane_id(), 0),
                }
                for lane_index, lane in enumerate(road.get_lanes())
            ]
            road_length = max((lane.get_length() for lane in road.get_lanes()), default=0.0)
            roads_payload.append(
                {
                    "id": road_id,
                    "start_intersection": road.start_intersection,
                    "end_intersection": road.end_intersection,
                    "length": road_length,
                    "lanes": lanes_payload,
                }
            )

        policy_view = self._serialize_sim_dynamic(sim)
        fixed_view = self._serialize_sim_dynamic(fixed_sim)
        intersections_payload = policy_view["intersections"]
        vehicles_payload = policy_view["vehicles"]

        rules_payload = [
            {
                **meta,
                "fired_now": str(meta["id"]) in self._last_fired_ids,
                "applied_now": str(meta["id"]) in self._last_applied_ids,
                "effective_now": str(meta["id"]) in self._last_effective_ids,
                "fire_count": self._rule_fire_counts.get(str(meta["id"]), 0),
                "apply_count": self._rule_apply_counts.get(str(meta["id"]), 0),
                "effective_count": self._rule_effective_counts.get(str(meta["id"]), 0),
            }
            for meta in self._rule_meta
        ]

        policy_att = sim.get_average_travel_time()
        fixed_att = fixed_sim.get_average_travel_time()
        runtime_errors = sum(len(worker.get_errors()) for worker in self._workers)
        time_of_day = (sim._start_hour + sim._time / 3600.0) % 24.0

        return {
            "step": self._step,
            "time": round(sim.get_current_time(), 2),
            "time_of_day": time_of_day,
            "preset": self._preset,
            "policy_text": self._policy_text,
            "network": {
                "roads": roads_payload,
                "intersections": intersections_payload,
            },
            "vehicles": vehicles_payload,
            "fixed_view": fixed_view,
            "rules": rules_payload,
            "metrics": {
                "policy": {
                    "avg_travel_time": round(policy_att, 2),
                    "unfinished": sim.get_unfinished_vehicle_count(),
                    "completed": len(sim._finish_steps),
                    "rules_fired": self._total_fired,
                    "actions_applied": self._total_applied,
                    "actions_effective": self._total_effective,
                    "runtime_errors": runtime_errors,
                },
                "fixed": {
                    "avg_travel_time": round(fixed_att, 2),
                    "unfinished": fixed_sim.get_unfinished_vehicle_count(),
                    "completed": len(fixed_sim._finish_steps),
                },
                "delta_travel_time": round(policy_att - fixed_att, 2),
                "history": list(self._history),
            },
            "recent_events": list(self._recent_events),
        }

    def snapshot(self) -> dict[str, object]:
        """Return a JSON-serializable snapshot of the current simulation state.

        Args: None.
        Returns: Dictionary describing network, signals, vehicles, rules, metrics, and events.
        Raises: AssertionError if session invariants fail.
        Requires (pre): Session has not been closed.
        Ensures (post): Simulation state is unchanged.
        """
        with self._lock:
            assert self._check_rep()
            data = self._snapshot_locked()
            assert self._check_rep()
            return data

    def step(self, count: int = 1, step_timeout: float = 5.0) -> dict[str, object]:
        """Advance both lockstep policy and fixed-time simulations by count steps.

        Args: count: Positive integer number of steps (1..200).
        step_timeout: Maximum seconds to wait per lockstep barrier.
        Returns: Updated JSON-serializable snapshot after advancing count steps.
        Raises: ValueError for invalid count or closed session; RuntimeError on barrier timeout.
        Requires (pre): Session is active and count is in [1, 200].
        Ensures (post): Policy and fixed-time simulators advance identically by count steps.
        """
        if isinstance(count, bool) or not isinstance(count, int) or count < 1 or count > _MAX_STEP_BATCH:
            raise ValueError(f"count must be an integer between 1 and {_MAX_STEP_BATCH}")
        if isinstance(step_timeout, bool) or not isinstance(step_timeout, (int, float)) or step_timeout <= 0:
            raise ValueError("step_timeout must be a positive number")

        with self._lock:
            if self._closed:
                raise ValueError("simulation session is closed")
            assert self._check_rep()
            assert self._policy_sim is not None
            assert self._fixed_sim is not None
            assert self._shared_state is not None

            for _ in range(count):
                k = self._step
                records = {
                    iid: self._policy_sim.telemetry(iid)
                    for iid in self._intersection_ids
                }
                self._shared_state.publish_telemetry(k, records)
                if not self._shared_state.wait_for_step(k, timeout=step_timeout):
                    raise RuntimeError(f"lockstep barrier timed out at step {k}")
                requests = self._shared_state.take_requests(k)
                before_signals = {
                    iid: (
                        sig.phase_index,
                        sig.phase_durations,
                        sig.emergency_active,
                        sig.emergency_link_indices,
                    )
                    for iid, sig in self._policy_sim._signals.items()
                }
                before_routes = tuple(flow.route for flow in self._policy_sim._flows)

                events: list[Event] = self._policy_sim.apply(list(requests))

                after_signals = {
                    iid: (
                        sig.phase_index,
                        sig.phase_durations,
                        sig.emergency_active,
                        sig.emergency_link_indices,
                    )
                    for iid, sig in self._policy_sim._signals.items()
                }
                after_routes = tuple(flow.route for flow in self._policy_sim._flows)
                routes_changed = before_routes != after_routes

                self._last_fired_ids = set()
                self._last_applied_ids = set()
                self._last_effective_ids = set()
                self._total_fired += len(events)
                for event in events:
                    self._last_fired_ids.add(event.rule_id)
                    if event.rule_id in self._rule_fire_counts:
                        self._rule_fire_counts[event.rule_id] += 1
                    effective = False
                    if event.applied:
                        self._total_applied += 1
                        self._last_applied_ids.add(event.rule_id)
                        if event.rule_id in self._rule_apply_counts:
                            self._rule_apply_counts[event.rule_id] += 1
                        b_phase, b_durs, b_emg, b_links = before_signals[event.intersection_id]
                        a_phase, a_durs, a_emg, a_links = after_signals[event.intersection_id]
                        if event.action_name in {"set_phase", "next_phase", "skip_phase"}:
                            effective = (b_phase, b_emg, b_links) != (a_phase, a_emg, a_links)
                        elif event.action_name in {"extend_green", "set_cycle"}:
                            effective = len(b_durs) != len(a_durs) or any(
                                abs(bd - ad) > 1e-6 for bd, ad in zip(b_durs, a_durs)
                            )
                        elif event.action_name == "reroute":
                            effective = routes_changed
                        if effective:
                            self._total_effective += 1
                            self._last_effective_ids.add(event.rule_id)
                            if event.rule_id in self._rule_effective_counts:
                                self._rule_effective_counts[event.rule_id] += 1
                    self._recent_events.appendleft(
                        {
                            "step": event.step,
                            "intersection_id": event.intersection_id,
                            "rule_id": event.rule_id,
                            "action_name": event.action_name,
                            "args": list(event.args),
                            "applied": event.applied,
                            "effective": effective,
                        }
                    )

                self._policy_sim.next_step()
                self._fixed_sim.next_step()
                self._step += 1
                self._history.append(
                    {
                        "step": self._step,
                        "policy_att": round(self._policy_sim.get_average_travel_time(), 2),
                        "fixed_att": round(self._fixed_sim.get_average_travel_time(), 2),
                    }
                )

            data = self._snapshot_locked()
            assert self._check_rep()
            return data

    def validate_dsl(self, policy_text: str) -> dict[str, object]:
        """Parse and semantically validate candidate DSL policy text without mutating state.

        Args: policy_text: Raw DSL source text.
        Returns: Dictionary with keys valid, syntax_issues, validation_problems, rule_count.
        Raises: ValueError if policy_text is not a string.
        Requires (pre): Session roadnet is initialized.
        Ensures (post): Active simulation state and rules remain completely unchanged.
        """
        if not isinstance(policy_text, str):
            raise ValueError("policy_text must be a string")
        with self._lock:
            assert self._check_rep()
            assert self._roadnet is not None
            rules, syntax_issues, problems = self._compile_policy(policy_text, self._roadnet)
            result = {
                "valid": not syntax_issues and not problems,
                "syntax_issues": syntax_issues,
                "validation_problems": problems,
                "rule_count": len(rules),
            }
            assert self._check_rep()
            return result

    def _find_emergency_spawn_position(self, sim: Simulator, lane_key: tuple[str, int], vehicle: Vehicle) -> float | None:
        """Find a collision-free position on lane_key near the stop line for an emergency spawn."""
        lane = sim._lane_definitions[lane_key]
        if len(sim._lane_vehicles[lane_key]) >= lane.capacity:
            return None
        preferred_start = max(vehicle.length, lane.length - 20.0)
        stride = vehicle.length + vehicle.min_gap + 1.0
        candidate = preferred_start
        while candidate >= vehicle.length:
            if sim._can_insert(lane_key, vehicle, candidate):
                return candidate
            candidate -= stride
        if sim._can_insert(lane_key, vehicle, vehicle.length):
            return vehicle.length
        return None

    def spawn_emergency(self) -> dict[str, object]:
        """Inject an emergency vehicle approaching int_1 in both simulators.

        Uses ('road_w_in', 'road_mid_e', 'road_e_out') on the twin 4-way arterial
        network and ('road_B', 'road_A') on the 2x2 clockwise loop network.

        Args: None.
        Returns: Snapshot dictionary augmented with 'emergency_spawned' status payload.
        Raises: ValueError if the session is closed or entry road lacks space.
        Requires (pre): Session is active with a supported emergency corridor.
        Ensures (post): If space exists, an emergency vehicle spawns at identical id in
            both simulators while preserving self._check_rep().
        """
        with self._lock:
            if self._closed:
                raise ValueError("simulation session is closed")
            assert self._check_rep()
            assert self._policy_sim is not None
            assert self._fixed_sim is not None
            if self._policy_sim._route_is_valid(("road_w_in", "road_mid_e", "road_e_out")):
                route: tuple[str, ...] = ("road_w_in", "road_mid_e", "road_e_out")
            elif self._policy_sim._route_is_valid(("road_B", "road_A")):
                route = ("road_B", "road_A")
            else:
                raise ValueError("no supported emergency route exists on active roadnet")

            entry_road = route[0]
            lane_key = self._policy_sim._lane_keys_by_road[entry_road][0]
            vehicle_id = f"emg_manual_{self._manual_emg_seq}"
            template = Vehicle(
                id=vehicle_id,
                position=_STD_VEHICLE_TEMPLATE["length"],
                speed=0.0,
                max_speed=_STD_VEHICLE_TEMPLATE["maxSpeed"],
                length=_STD_VEHICLE_TEMPLATE["length"],
                min_gap=_STD_VEHICLE_TEMPLATE["minGap"],
                headway=_STD_VEHICLE_TEMPLATE["headway"],
                max_pos_acc=_STD_VEHICLE_TEMPLATE["maxPosAcc"],
                max_neg_acc=_STD_VEHICLE_TEMPLATE["maxNegAcc"],
                emergency=True,
                spawn_time=self._policy_sim._time,
            )
            pol_pos = self._find_emergency_spawn_position(self._policy_sim, lane_key, template)
            fix_pos = self._find_emergency_spawn_position(self._fixed_sim, lane_key, template)
            if pol_pos is None or fix_pos is None:
                raise ValueError(f"no free space on {entry_road} to inject emergency vehicle")

            for sim, pos in ((self._policy_sim, pol_pos), (self._fixed_sim, fix_pos)):
                veh = Vehicle(
                    id=vehicle_id,
                    position=pos,
                    speed=0.0,
                    max_speed=template.max_speed,
                    length=template.length,
                    min_gap=template.min_gap,
                    headway=template.headway,
                    max_pos_acc=template.max_pos_acc,
                    max_neg_acc=template.max_neg_acc,
                    emergency=True,
                    spawn_time=sim._time,
                )
                vstate = _VehicleState(veh, route, 0, lane_key)
                sim._lane_vehicles[lane_key].append(vstate)
                sim._active_vehicles[vehicle_id] = vstate
                sim._spawn_steps[vehicle_id] = sim._step

            self._manual_emg_seq += 1
            data = self._snapshot_locked()
            data["emergency_spawned"] = {
                "spawned": True,
                "vehicle_id": vehicle_id,
                "road_id": entry_road,
                "position": round(pol_pos, 2),
            }
            assert self._check_rep()
            return data

    def reset(
        self, preset: str | None = None, policy_text: str | None = None
    ) -> dict[str, object]:
        """Reset both simulators cleanly with an optional preset or custom policy text.

        Args: preset: Optional preset name (defaults to current preset).
        policy_text: Optional custom DSL text (defaults to preset's policy text).
        Returns: Fresh snapshot at step 0.
        Raises: ValueError if preset is invalid or policy fails parsing/validation;
            on failure, existing session state stays intact.
        Requires (pre): Preset name is None or a string.
        Ensures (post): Active session restarts cleanly at step 0 with self._check_rep().
        """
        with self._lock:
            assert self._check_rep()
            target_preset = self._preset if preset is None else preset
            self._initialize_locked(preset=target_preset, policy_text=policy_text)
            data = self._snapshot_locked()
            assert self._check_rep()
            return data

    def close(self) -> None:
        """Stop and join all worker threads cleanly.

        Args: None.
        Returns: None.
        Raises: None.
        Requires (pre): None.
        Ensures (post): All started worker threads are signaled to exit and joined.
        """
        with self._lock:
            self._closed = True
            self._shutdown_workers_locked()


def _make_handler(
    session: SimulationSession, frontend_dir: Path
) -> type[SimpleHTTPRequestHandler]:
    """Create an HTTP handler class serving static frontend assets and JSON API routes."""

    class _CityFlowHandler(SimpleHTTPRequestHandler):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, directory=str(frontend_dir), **kwargs)

        def log_message(self, format: str, *args) -> None:  # noqa: A002
            return

        def _send_json(self, status: int, payload: Mapping[str, object]) -> None:
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(raw)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(raw)

        def _read_json_body(self) -> dict[str, object]:
            length_raw = self.headers.get("Content-Length", "0")
            try:
                length = int(length_raw)
            except ValueError as error:
                raise ValueError("invalid Content-Length header") from error
            if length < 0 or length > _MAX_REQUEST_BYTES:
                raise ValueError("request body size out of bounds")
            if length == 0:
                return {}
            body = self.rfile.read(length)
            try:
                parsed = json.loads(body.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise ValueError("request body must be valid JSON") from error
            if not isinstance(parsed, dict):
                raise ValueError("JSON request body must be an object")
            return parsed

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            if parsed.path == "/api/state":
                try:
                    self._send_json(HTTPStatus.OK, session.snapshot())
                except (ValueError, RuntimeError) as error:
                    self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(error)})
                return
            if parsed.path == "/":
                self.path = "/index.html"
            super().do_GET()

        def do_POST(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            try:
                payload = self._read_json_body()
                if parsed.path == "/api/step":
                    count = payload.get("count", 1)
                    self._send_json(HTTPStatus.OK, session.step(count=count))
                    return
                if parsed.path == "/api/validate":
                    text = payload.get("policy_text", "")
                    self._send_json(HTTPStatus.OK, session.validate_dsl(text))
                    return
                if parsed.path == "/api/reset":
                    preset = payload.get("preset")
                    policy_text = payload.get("policy_text")
                    self._send_json(
                        HTTPStatus.OK,
                        session.reset(preset=preset, policy_text=policy_text),
                    )
                    return
                if parsed.path == "/api/spawn_emergency":
                    self._send_json(HTTPStatus.OK, session.spawn_emergency())
                    return
            except ValueError as error:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": str(error)})
                return
            except RuntimeError as error:
                self._send_json(HTTPStatus.INTERNAL_SERVER_ERROR, {"error": str(error)})
                return
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "unknown API endpoint"})

    return _CityFlowHandler


def create_http_server(
    session: SimulationSession,
    host: str = "127.0.0.1",
    port: int = 8765,
    frontend_dir: str | Path = _DEFAULT_FRONTEND_DIR,
) -> ThreadingHTTPServer:
    """Create a ThreadingHTTPServer bound to session and static frontend files.

    Args: session: Active SimulationSession shared across API requests.
    host: Bind host address (default 127.0.0.1).
    port: Bind port (0 selects an ephemeral free port).
    frontend_dir: Directory containing index.html, styles.css, and app.js.
    Returns: Configured ThreadingHTTPServer ready for serve_forever().
    Raises: AssertionError on invalid arguments; OSError if port cannot be bound.
    Requires (pre): session is a SimulationSession and port is in [0, 65535].
    Ensures (post): Server serves static frontend assets and /api/* JSON endpoints.
    """
    assert isinstance(session, SimulationSession)
    assert isinstance(host, str) and bool(host)
    assert isinstance(port, int) and not isinstance(port, bool) and 0 <= port <= 65535
    resolved_dir = Path(frontend_dir)
    handler = _make_handler(session, resolved_dir)
    return ThreadingHTTPServer((host, port), handler)


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the CityFlow-Lite web server.

    Args: argv: Optional argument list.
    Returns: Parsed argparse.Namespace with host, port, and preset.
    Raises: SystemExit on invalid CLI flags.
    Requires (pre): argv is None or a sequence of strings.
    Ensures (post): Returned preset is a valid preset name.
    """
    assert argv is None or all(isinstance(item, str) for item in argv)
    parser = argparse.ArgumentParser(
        prog="python -m cityflow_lite.web_server",
        description="Run the interactive CityFlow-Lite web simulation instrument.",
    )
    parser.add_argument("--host", default="127.0.0.1", help="Bind host (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=8765, help="Bind port (default: 8765).")
    parser.add_argument(
        "--preset",
        choices=sorted(_VALID_PRESETS),
        default="arterial",
        help="Initial demo preset (default: arterial).",
    )
    return parser.parse_args(list(argv) if argv is not None else None)


def main(argv: Sequence[str] | None = None) -> int:
    """Start the interactive CityFlow-Lite web server until interrupted.

    Args: argv: Optional CLI argument list.
    Returns: Process exit code (0 on clean shutdown).
    Raises: SystemExit on invalid CLI flags; OSError if port cannot be bound.
    Requires (pre): argv is None or a sequence of strings.
    Ensures (post): Worker threads and HTTP server sockets close cleanly on exit.
    """
    assert argv is None or all(isinstance(item, str) for item in argv)
    args = parse_args(argv)
    session = SimulationSession(preset=args.preset)
    server = create_http_server(session, host=args.host, port=args.port)
    print(f"CityFlow-Lite UI running at http://{args.host}:{args.port} (preset={args.preset})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.shutdown()
        server.server_close()
        session.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
