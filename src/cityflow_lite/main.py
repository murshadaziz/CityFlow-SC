"""CLI demo comparing DSL policy control against fixed-time traffic lights."""

from __future__ import annotations

import argparse
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
import json
import logging
from math import isfinite
from pathlib import Path
import sys
import threading

from cityflow_lite.agent import IntersectionAgentWorker
from cityflow_lite.dsl.ast_nodes import Rule
from cityflow_lite.dsl.builder import build_policy
from cityflow_lite.dsl.policy import validate_policy
from cityflow_lite.dto import Event, EventLog
from cityflow_lite.roadnet import RoadNet, load_roadnet
from cityflow_lite.simulator import Simulator
from cityflow_lite.state import SharedState


_LOGGER = logging.getLogger(__name__)
_VALID_MODES = frozenset({"fixed-time", "policy"})


def _is_nonnegative_int(value: object) -> bool:
    """Return whether value is a non-negative int and not a bool."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_nonnegative_number(value: object) -> bool:
    """Return whether value is a finite, non-negative number."""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return isfinite(value) and value >= 0


@dataclass(frozen=True, slots=True)
class RunResult:
    """Immutable summary metrics for one simulation run.

    AF: Represents the aggregate outcome and action event history of one
        fixed-time or policy-controlled simulation run.
    RI: mode is 'fixed-time' or 'policy'; counts, steps, and runtime_errors are
        non-negative integers; average_travel_time is finite and non-negative;
        event_log is a valid EventLog with len(events) == rules_fired and
        applied event count == actions_applied <= rules_fired.
    Args: mode, steps, average_travel_time, unfinished_vehicles, rules_fired,
        actions_applied, event_log, and optional runtime_errors (default 0).
    Returns: A frozen RunResult snapshot.
    Raises: ValueError if any metric or invariant constraint is violated.
    Requires (pre): All supplied fields have their declared types.
    Ensures (post): The result is immutable and satisfies self._check_rep().
    """

    mode: str
    steps: int
    average_travel_time: float
    unfinished_vehicles: int
    rules_fired: int
    actions_applied: int
    event_log: EventLog
    runtime_errors: int = 0

    def __post_init__(self) -> None:
        """Validate run metrics and check the representation invariant."""
        if not isinstance(self.mode, str) or self.mode not in _VALID_MODES:
            raise ValueError(f"mode must be one of {sorted(_VALID_MODES)}")
        if not _is_nonnegative_int(self.steps):
            raise ValueError("steps must be a non-negative integer")
        if not _is_nonnegative_number(self.average_travel_time):
            raise ValueError("average_travel_time must be finite and non-negative")
        if not _is_nonnegative_int(self.unfinished_vehicles):
            raise ValueError("unfinished_vehicles must be a non-negative integer")
        if not _is_nonnegative_int(self.rules_fired):
            raise ValueError("rules_fired must be a non-negative integer")
        if not _is_nonnegative_int(self.actions_applied):
            raise ValueError("actions_applied must be a non-negative integer")
        if not _is_nonnegative_int(self.runtime_errors):
            raise ValueError("runtime_errors must be a non-negative integer")
        if not isinstance(self.event_log, EventLog) or not self.event_log._check_rep():
            raise ValueError("event_log must be a valid EventLog")
        if self.actions_applied > self.rules_fired:
            raise ValueError("actions_applied cannot exceed rules_fired")
        if len(self.event_log.events) != self.rules_fired:
            raise ValueError("event_log length must equal rules_fired")
        applied_in_log = sum(1 for event in self.event_log.events if event.applied)
        if applied_in_log != self.actions_applied:
            raise ValueError("actions_applied must match applied events in event_log")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether all RunResult representation invariants hold."""
        return (
            isinstance(self.mode, str)
            and self.mode in _VALID_MODES
            and _is_nonnegative_int(self.steps)
            and _is_nonnegative_number(self.average_travel_time)
            and _is_nonnegative_int(self.unfinished_vehicles)
            and _is_nonnegative_int(self.rules_fired)
            and _is_nonnegative_int(self.actions_applied)
            and _is_nonnegative_int(self.runtime_errors)
            and isinstance(self.event_log, EventLog)
            and self.event_log._check_rep()
            and self.actions_applied <= self.rules_fired
            and len(self.event_log.events) == self.rules_fired
            and sum(1 for event in self.event_log.events if event.applied)
            == self.actions_applied
        )


def _resolve_companion_path(
    explicit: Path | None,
    config_data: Mapping[str, object],
    config_key: str,
    config_path: Path,
    default_filename: str,
) -> Path:
    """Resolve roadnet or flow path from CLI flag, config entry, or sibling default."""
    if explicit is not None:
        return explicit
    configured = config_data.get(config_key)
    if isinstance(configured, str) and configured:
        candidate = Path(configured)
        return candidate if candidate.is_absolute() else config_path.parent / candidate
    return config_path.parent / default_filename


def run_fixed_time(
    roadnet: RoadNet,
    flows: Sequence[Mapping[str, object]],
    config: Mapping[str, object],
    steps: int,
) -> RunResult:
    """Run the simulator with fixed-time traffic light cycles only.

    Args: roadnet: Valid immutable road network.
    flows: Sequence of CityFlow-style vehicle flow definitions.
    config: Simulation configuration mapping.
    steps: Non-negative number of simulation steps to execute.
    Returns: Immutable RunResult summarizing the fixed-time run.
    Raises: ValueError if steps is negative/invalid or simulator inputs are invalid;
        AssertionError if roadnet or result invariants fail.
    Requires (pre): roadnet satisfies its representation invariant and steps >= 0.
    Ensures (post): Returns a valid fixed-time RunResult with zero fired/applied rules.
    """
    assert isinstance(roadnet, RoadNet) and roadnet._check_rep()
    if not _is_nonnegative_int(steps):
        raise ValueError("steps must be a non-negative integer")

    sim = Simulator(roadnet, flows, config)
    for _ in range(steps):
        sim.next_step()

    result = RunResult(
        mode="fixed-time",
        steps=steps,
        average_travel_time=sim.get_average_travel_time(),
        unfinished_vehicles=sim.get_unfinished_vehicle_count(),
        rules_fired=0,
        actions_applied=0,
        event_log=EventLog(()),
    )
    assert result._check_rep()
    return result


def run_policy(
    roadnet: RoadNet,
    flows: Sequence[Mapping[str, object]],
    config: Mapping[str, object],
    rules: Sequence[Rule],
    steps: int,
    step_timeout: float = 10.0,
) -> RunResult:
    """Run the simulator under concurrent lockstep DSL policy workers.

    Args: roadnet: Valid immutable road network.
    flows: Sequence of CityFlow-style vehicle flow definitions.
    config: Simulation configuration mapping.
    rules: Sequence of validated parsed Rule AST nodes.
    steps: Non-negative number of simulation steps to execute.
    step_timeout: Maximum seconds to wait for workers on each lockstep barrier.
    Returns: Immutable RunResult with travel metrics, rule/action counts, and EventLog.
    Raises: ValueError if steps or step_timeout is invalid; RuntimeError if a
        lockstep barrier times out or any worker fails to shut down cleanly
        when no primary exception is active; AssertionError if invariants fail.
    Requires (pre): roadnet and all rules satisfy their representation invariants.
    Ensures (post): All started daemon worker threads are signaled to stop and
        joined up to the shutdown timeout; returned RunResult satisfies its RI.
    """
    assert isinstance(roadnet, RoadNet) and roadnet._check_rep()
    rule_tuple = tuple(rules)
    assert all(isinstance(rule, Rule) and rule._check_rep() for rule in rule_tuple)
    if not _is_nonnegative_int(steps):
        raise ValueError("steps must be a non-negative integer")
    if (
        isinstance(step_timeout, bool)
        or not isinstance(step_timeout, (int, float))
        or not isfinite(step_timeout)
        or step_timeout <= 0
    ):
        raise ValueError("step_timeout must be a positive finite number")

    sim = Simulator(roadnet, flows, config)
    intersection_ids = tuple(sorted(roadnet.get_intersections()))
    state = SharedState(intersection_ids)
    stop_event = threading.Event()
    workers = [
        IntersectionAgentWorker(
            intersection_id=iid,
            rules=rule_tuple,
            roadnet=roadnet,
            shared_state=state,
            stop_event=stop_event,
        )
        for iid in intersection_ids
    ]
    for worker in workers:
        worker.daemon = True

    all_events: list[Event] = []
    rules_fired = 0
    actions_applied = 0
    started_workers: list[IntersectionAgentWorker] = []
    primary_error: BaseException | None = None

    try:
        for worker in workers:
            worker.start()
            started_workers.append(worker)
        for step in range(steps):
            records = {iid: sim.telemetry(iid) for iid in intersection_ids}
            state.publish_telemetry(step, records)
            if not state.wait_for_step(step, timeout=step_timeout):
                raise RuntimeError(
                    f"lockstep barrier timed out waiting for workers at step {step}"
                )
            requests = state.take_requests(step)
            rules_fired += len(requests)
            events = sim.apply(list(requests))
            all_events.extend(events)
            actions_applied += sum(1 for event in events if event.applied)
            sim.next_step()
    except BaseException as error:
        primary_error = error
        raise
    finally:
        stop_event.set()
        state.close()
        stuck_workers: list[str] = []
        for worker in started_workers:
            worker.join(timeout=2.0)
            if worker.is_alive():
                stuck_workers.append(worker.name)
        if stuck_workers:
            message = f"workers failed to shut down cleanly: {', '.join(stuck_workers)}"
            _LOGGER.warning(message)
            if primary_error is None:
                raise RuntimeError(message)

    runtime_errors = sum(len(worker.get_errors()) for worker in started_workers)
    if runtime_errors > 0:
        _LOGGER.warning("Policy execution recorded %d worker rule error(s).", runtime_errors)

    result = RunResult(
        mode="policy",
        steps=steps,
        average_travel_time=sim.get_average_travel_time(),
        unfinished_vehicles=sim.get_unfinished_vehicle_count(),
        rules_fired=rules_fired,
        actions_applied=actions_applied,
        event_log=EventLog(all_events),
        runtime_errors=runtime_errors,
    )
    assert result._check_rep()
    return result


def run_demo(
    config_path: str | Path,
    policy_path: str | Path,
    steps: int,
    roadnet_path: str | Path | None = None,
    flow_path: str | Path | None = None,
) -> tuple[RunResult, RunResult]:
    """Load inputs and run both fixed-time and policy simulations with the same seed.

    Args: config_path: Path to simulation config JSON file.
    policy_path: Path to DSL policy file (.tl).
    steps: Non-negative number of steps to simulate in each run.
    roadnet_path: Optional path to roadnet JSON (defaults to sibling roadnet.json).
    flow_path: Optional path to flow JSON (defaults to sibling flow.json).
    Returns: Tuple (fixed_time_result, policy_result).
    Raises: ValueError for invalid steps, malformed JSON, unparseable policy,
        or policy validation failures; OSError if an input file cannot be read.
    Requires (pre): config_path and policy_path are string or Path objects.
    Ensures (post): Both runs execute with identical roadnet, flows, config, and seed.
    """
    assert isinstance(config_path, (str, Path))
    assert isinstance(policy_path, (str, Path))
    assert roadnet_path is None or isinstance(roadnet_path, (str, Path))
    assert flow_path is None or isinstance(flow_path, (str, Path))
    if not _is_nonnegative_int(steps):
        raise ValueError("steps must be a non-negative integer")

    cfg_path = Path(config_path)
    pol_path = Path(policy_path)
    try:
        config_data = json.loads(cfg_path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"config file contains malformed JSON: {cfg_path}") from error
    if not isinstance(config_data, Mapping):
        raise ValueError("config file must contain a JSON object")

    resolved_roadnet = _resolve_companion_path(
        Path(roadnet_path) if roadnet_path is not None else None,
        config_data,
        "roadnet",
        cfg_path,
        "roadnet.json",
    )
    resolved_flow = _resolve_companion_path(
        Path(flow_path) if flow_path is not None else None,
        config_data,
        "flow",
        cfg_path,
        "flow.json",
    )

    roadnet = load_roadnet(resolved_roadnet)
    try:
        flows = json.loads(resolved_flow.read_text(encoding="utf-8"))
    except json.JSONDecodeError as error:
        raise ValueError(f"flow file contains malformed JSON: {resolved_flow}") from error
    if not isinstance(flows, list):
        raise ValueError("flow file must contain a JSON array")

    policy_text = pol_path.read_text(encoding="utf-8")
    rules, issues = build_policy(policy_text)
    if issues:
        for issue in issues:
            _LOGGER.warning(
                "Policy syntax issue at %d:%d: %s",
                issue.line,
                issue.column,
                issue.message,
            )
        if not rules:
            summary = "; ".join(
                f"{issue.line}:{issue.column} {issue.message}" for issue in issues
            )
            raise ValueError(f"policy failed to parse: {summary}")

    problems = validate_policy(rules, roadnet)
    if problems:
        raise ValueError("invalid policy: " + "; ".join(problems))

    fixed_result = run_fixed_time(roadnet, flows, config_data, steps)
    policy_result = run_policy(roadnet, flows, config_data, rules, steps)
    assert fixed_result._check_rep() and policy_result._check_rep()
    return fixed_result, policy_result


def format_report(fixed: RunResult, policy: RunResult) -> str:
    """Format a side-by-side text report comparing fixed-time and policy runs.

    Args: fixed: RunResult from the fixed-time baseline simulation.
    policy: RunResult from the DSL policy simulation.
    Returns: Multi-line human-readable comparison table.
    Raises: AssertionError if either RunResult violates its invariant.
    Requires (pre): Both fixed and policy are valid RunResult instances.
    Ensures (post): Returned string includes all required demo metrics for both runs.
    """
    assert isinstance(fixed, RunResult) and fixed._check_rep()
    assert isinstance(policy, RunResult) and policy._check_rep()

    travel_delta = policy.average_travel_time - fixed.average_travel_time
    unfinished_delta = policy.unfinished_vehicles - fixed.unfinished_vehicles

    lines = [
        f"CityFlow-Lite Demo Comparison ({policy.steps} steps)",
        "-" * 64,
        f"{'Metric':<28} {'Fixed-time':>14} {'Policy':>14}",
        "-" * 64,
        (
            f"{'Average travel time (s)':<28} "
            f"{fixed.average_travel_time:>14.2f} "
            f"{policy.average_travel_time:>14.2f}"
        ),
        (
            f"{'Unfinished vehicles':<28} "
            f"{fixed.unfinished_vehicles:>14d} "
            f"{policy.unfinished_vehicles:>14d}"
        ),
        (
            f"{'Rules fired (cond true)':<28} "
            f"{fixed.rules_fired:>14d} "
            f"{policy.rules_fired:>14d}"
        ),
        (
            f"{'Actions applied':<28} "
            f"{fixed.actions_applied:>14d} "
            f"{policy.actions_applied:>14d}"
        ),
        "-" * 64,
        (
            f"Delta (Policy - Fixed-time): "
            f"travel time {travel_delta:+.2f} s, "
            f"unfinished {unfinished_delta:+d}"
        ),
    ]
    if policy.runtime_errors > 0:
        lines.append(
            f"Warning: {policy.runtime_errors} worker rule evaluation error(s) were logged and skipped."
        )
    report = "\n".join(lines)
    assert isinstance(report, str) and bool(report)
    return report


def parse_args(argv: Sequence[str] | None = None) -> argparse.Namespace:
    """Parse CLI arguments for the CityFlow-Lite demo runner.

    Args: argv: Optional argument vector (defaults to sys.argv[1:] when None).
    Returns: Populated argparse.Namespace with config, policy, steps, roadnet, flow.
    Raises: SystemExit if CLI arguments are invalid or --help is requested.
    Requires (pre): argv is None or a sequence of strings.
    Ensures (post): Returned namespace contains Path objects for config and policy.
    """
    assert argv is None or all(isinstance(item, str) for item in argv)
    parser = argparse.ArgumentParser(
        prog="python -m cityflow_lite.main",
        description="Compare DSL policy control against fixed-time traffic lights.",
    )
    parser.add_argument(
        "--config",
        type=Path,
        required=True,
        help="Path to simulation config JSON file.",
    )
    parser.add_argument(
        "--policy",
        type=Path,
        required=True,
        help="Path to DSL rules policy file (.tl).",
    )
    parser.add_argument(
        "--steps",
        type=int,
        default=3600,
        help="Number of simulation steps to run (default: 3600).",
    )
    parser.add_argument(
        "--roadnet",
        type=Path,
        default=None,
        help="Optional path to roadnet JSON (defaults to config directory/roadnet.json).",
    )
    parser.add_argument(
        "--flow",
        type=Path,
        default=None,
        help="Optional path to flow JSON (defaults to config directory/flow.json).",
    )
    parsed = parser.parse_args(list(argv) if argv is not None else None)
    assert isinstance(parsed.config, Path) and isinstance(parsed.policy, Path)
    return parsed


def main(argv: Sequence[str] | None = None) -> int:
    """Run the CityFlow-Lite comparison CLI and print results to stdout.

    Args: argv: Optional CLI argument list.
    Returns: Process exit code (0 on success, 1 on configuration/input/runtime error).
    Raises: SystemExit on invalid CLI flags or --help.
    Requires (pre): argv is None or a sequence of CLI argument strings.
    Ensures (post): Prints the formatted fixed-time vs policy report on success,
        or a concise error message to stderr with exit code 1 on failure.
    """
    assert argv is None or all(isinstance(item, str) for item in argv)
    args = parse_args(argv)
    try:
        fixed, policy = run_demo(
            config_path=args.config,
            policy_path=args.policy,
            steps=args.steps,
            roadnet_path=args.roadnet,
            flow_path=args.flow,
        )
    except (OSError, ValueError, RuntimeError) as error:
        print(f"Error: {error}", file=sys.stderr)
        return 1
    print(format_report(fixed, policy))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
