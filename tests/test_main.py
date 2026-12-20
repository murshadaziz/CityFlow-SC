"""Tests for the Task 12 CLI demo comparing policy-driven and fixed-time runs."""

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import threading

import pytest

import cityflow_lite.main as main_module
from cityflow_lite.dsl.builder import build_policy
from cityflow_lite.dsl.policy import validate_policy
from cityflow_lite.dto import Event, EventLog
from cityflow_lite.main import (
    RunResult,
    format_report,
    main,
    parse_args,
    run_demo,
    run_fixed_time,
    run_policy,
)
from cityflow_lite.roadnet import load_roadnet


_ROOT = Path(__file__).resolve().parents[1]
_CONFIG_PATH = _ROOT / "examples" / "config.json"
_ROADNET_PATH = _ROOT / "examples" / "roadnet.json"
_FLOW_PATH = _ROOT / "examples" / "flow.json"
_POLICY_PATH = _ROOT / "policies" / "rules.tl"


def _sample_inputs():
    """Load the repository's sample roadnet, flows, config, and policy rules."""
    roadnet = load_roadnet(_ROADNET_PATH)
    flows = json.loads(_FLOW_PATH.read_text(encoding="utf-8"))
    config = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    rules, issues = build_policy(_POLICY_PATH.read_text(encoding="utf-8"))
    assert issues == ()
    return roadnet, flows, config, rules


def test_run_result_immutability_and_invariants() -> None:
    """Verify RunResult is frozen and enforces its representation invariant.

    Args: None.
    Returns: None.
    Raises: AssertionError if immutability or invariant validation fails.
    Requires (pre): EventLog is a valid immutable event sequence.
    Ensures (post): Valid RunResult cannot be mutated; invalid fields raise ValueError.
    """
    event = Event(0, "int_1", "r10", "set_cycle", ("int_1", 90), True)
    result = RunResult(
        mode="policy",
        steps=10,
        average_travel_time=42.5,
        unfinished_vehicles=3,
        rules_fired=1,
        actions_applied=1,
        event_log=EventLog((event,)),
    )
    assert result._check_rep()

    with pytest.raises(FrozenInstanceError):
        result.steps = 99  # type: ignore[misc]

    with pytest.raises(ValueError):
        RunResult("invalid", 10, 0.0, 0, 0, 0, EventLog(()))
    with pytest.raises(ValueError):
        RunResult("fixed-time", -1, 0.0, 0, 0, 0, EventLog(()))
    with pytest.raises(ValueError):
        RunResult("policy", 10, -0.5, 0, 0, 0, EventLog(()))
    with pytest.raises(ValueError):
        RunResult("policy", 10, 0.0, -1, 0, 0, EventLog(()))
    with pytest.raises(ValueError):
        RunResult("policy", 10, 0.0, 0, 0, 1, EventLog(()))
    with pytest.raises(ValueError):
        RunResult("policy", 10, 0.0, 0, 1, 0, EventLog(()))


def test_parse_args_defaults_and_overrides() -> None:
    """Parse required and optional CLI flags cleanly.

    Args: None.
    Returns: None.
    Raises: AssertionError if parsed CLI values do not match expectations.
    Requires (pre): None.
    Ensures (post): Standard demo flags and optional roadnet/flow overrides parse.
    """
    args = parse_args(
        [
            "--config",
            "examples/config.json",
            "--policy",
            "policies/rules.tl",
            "--steps",
            "3600",
        ]
    )
    assert args.config == Path("examples/config.json")
    assert args.policy == Path("policies/rules.tl")
    assert args.steps == 3600
    assert args.roadnet is None
    assert args.flow is None

    custom = parse_args(
        [
            "--config",
            "c.json",
            "--policy",
            "p.tl",
            "--steps",
            "50",
            "--roadnet",
            "r.json",
            "--flow",
            "f.json",
        ]
    )
    assert custom.roadnet == Path("r.json")
    assert custom.flow == Path("f.json")


def test_zero_steps_boundary_runs_cleanly() -> None:
    """Handle zero simulation steps cleanly for both modes.

    Args: None.
    Returns: None.
    Raises: AssertionError if zero-step metrics or invariants fail.
    Requires (pre): Sample inputs are valid.
    Ensures (post): Both runs return zero fired/applied actions and valid invariants.
    """
    roadnet, flows, config, rules = _sample_inputs()
    fixed = run_fixed_time(roadnet, flows, config, steps=0)
    policy = run_policy(roadnet, flows, config, rules, steps=0)

    assert fixed.steps == 0
    assert fixed.rules_fired == 0
    assert fixed.actions_applied == 0
    assert policy.steps == 0
    assert policy.rules_fired == 0
    assert policy.actions_applied == 0
    assert fixed.unfinished_vehicles == policy.unfinished_vehicles


def test_policy_and_fixed_time_are_deterministic_and_clean_up_threads() -> None:
    """Confirm identical results for repeated same-seed runs and clean thread exit.

    Args: None.
    Returns: None.
    Raises: AssertionError if runs diverge, counts mismatch, or threads linger.
    Requires (pre): Sample config has deterministic seed=0.
    Ensures (post): Repeated runs match exactly and no worker thread remains alive.
    """
    roadnet, flows, config, rules = _sample_inputs()
    before_threads = {t.name for t in threading.enumerate()}

    fixed_1 = run_fixed_time(roadnet, flows, config, steps=80)
    fixed_2 = run_fixed_time(roadnet, flows, config, steps=80)
    assert fixed_1 == fixed_2
    assert fixed_1.rules_fired == 0
    assert fixed_1.actions_applied == 0

    policy_1 = run_policy(roadnet, flows, config, rules, steps=80)
    policy_2 = run_policy(roadnet, flows, config, rules, steps=80)
    assert policy_1 == policy_2
    assert policy_1.rules_fired > 0
    assert 0 <= policy_1.actions_applied <= policy_1.rules_fired
    assert len(policy_1.event_log.events) == policy_1.rules_fired
    assert (
        sum(1 for event in policy_1.event_log.events if event.applied)
        == policy_1.actions_applied
    )

    after_threads = {t.name for t in threading.enumerate()}
    leaked = [name for name in after_threads - before_threads if name.startswith("agent-")]
    assert leaked == []


def test_run_demo_and_cli_stdout_report(capsys: pytest.CaptureFixture[str]) -> None:
    """Run CLI end-to-end and verify stdout reports both runs honestly.

    Args: capsys: Pytest stdout/stderr capture fixture.
    Returns: None.
    Raises: AssertionError if CLI exit status or report output is incomplete.
    Requires (pre): Repository example files and policy file exist.
    Ensures (post): CLI returns 0 and prints fixed-time vs policy comparison metrics.
    """
    fixed, policy = run_demo(_CONFIG_PATH, _POLICY_PATH, steps=60)
    assert fixed.mode == "fixed-time"
    assert policy.mode == "policy"
    assert fixed.steps == 60
    assert policy.steps == 60

    report = format_report(fixed, policy)
    assert "Fixed-time" in report
    assert "Policy" in report
    assert "Average travel time" in report
    assert "Unfinished vehicles" in report
    assert "Rules fired" in report
    assert "Actions applied" in report

    exit_code = main(
        [
            "--config",
            str(_CONFIG_PATH),
            "--policy",
            str(_POLICY_PATH),
            "--steps",
            "60",
        ]
    )
    assert exit_code == 0
    captured = capsys.readouterr()
    assert "Fixed-time" in captured.out
    assert "Policy" in captured.out
    assert "Rules fired" in captured.out
    assert "Actions applied" in captured.out


def test_invalid_inputs_raise_clear_errors(tmp_path: Path) -> None:
    """Reject negative steps, invalid policy targets, and unparseable policies.

    Args: tmp_path: Temporary directory fixture.
    Returns: None.
    Raises: AssertionError if invalid inputs are silently accepted.
    Requires (pre): Sample network files exist.
    Ensures (post): Invalid steps or policies raise ValueError; missing files raise OSError.
    """
    roadnet, flows, config, rules = _sample_inputs()

    with pytest.raises(ValueError):
        run_fixed_time(roadnet, flows, config, steps=-1)
    with pytest.raises(ValueError):
        run_policy(roadnet, flows, config, rules, steps=-1)
    with pytest.raises(ValueError):
        run_demo(_CONFIG_PATH, _POLICY_PATH, steps=-5)

    unknown_target_policy = tmp_path / "bad_target.tl"
    unknown_target_policy.write_text(
        "RULE bad: IF waiting(lane_missing) > 1 THEN next_phase(int_1)\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError):
        run_demo(_CONFIG_PATH, unknown_target_policy, steps=10)

    garbage_policy = tmp_path / "garbage.tl"
    garbage_policy.write_text("NOT A VALID RULE AT ALL\n", encoding="utf-8")
    with pytest.raises(ValueError):
        run_demo(_CONFIG_PATH, garbage_policy, steps=10)

    with pytest.raises(OSError):
        run_demo(tmp_path / "missing_config.json", _POLICY_PATH, steps=10)


def test_empty_policy_matches_fixed_time_and_report_numbers() -> None:
    """Confirm empty policy matches fixed-time with identical seed and report numbers.

    Args: None.
    Returns: None.
    Raises: AssertionError if empty-policy metrics diverge or report omits values.
    Requires (pre): Sample inputs are valid and deterministic for seed=0.
    Ensures (post): Travel time and unfinished count match fixed-time exactly.
    """
    roadnet, flows, config, _ = _sample_inputs()
    fixed = run_fixed_time(roadnet, flows, config, steps=80)
    empty_policy = run_policy(roadnet, flows, config, rules=(), steps=80)

    assert empty_policy.average_travel_time == fixed.average_travel_time
    assert empty_policy.unfinished_vehicles == fixed.unfinished_vehicles
    assert empty_policy.rules_fired == 0
    assert empty_policy.actions_applied == 0
    assert empty_policy.runtime_errors == 0

    report = format_report(fixed, empty_policy)
    assert f"{fixed.average_travel_time:.2f}" in report
    assert str(fixed.unfinished_vehicles) in report


def test_companion_path_overrides_malformed_json_and_cli_error_exit(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Verify explicit --roadnet/--flow overrides, malformed JSON, and CLI exit code 1.

    Args: tmp_path: Temporary directory fixture.
    capsys: Pytest stdout/stderr capture fixture.
    Returns: None.
    Raises: AssertionError if path resolution or CLI error handling fails.
    Requires (pre): Sample roadnet, flow, and policy files exist.
    Ensures (post): Explicit overrides work; bad inputs print to stderr and return 1.
    """
    custom_cfg = tmp_path / "custom_config.json"
    custom_cfg.write_text(_CONFIG_PATH.read_text(encoding="utf-8"), encoding="utf-8")

    fixed, policy = run_demo(
        custom_cfg,
        _POLICY_PATH,
        steps=10,
        roadnet_path=_ROADNET_PATH,
        flow_path=_FLOW_PATH,
    )
    assert fixed.steps == 10 and policy.steps == 10

    malformed_cfg = tmp_path / "broken_config.json"
    malformed_cfg.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="malformed JSON"):
        run_demo(malformed_cfg, _POLICY_PATH, steps=10)

    malformed_flow = tmp_path / "broken_flow.json"
    malformed_flow.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(ValueError, match="malformed JSON"):
        run_demo(
            custom_cfg,
            _POLICY_PATH,
            steps=10,
            roadnet_path=_ROADNET_PATH,
            flow_path=malformed_flow,
        )

    exit_code = main(
        [
            "--config",
            str(tmp_path / "does_not_exist.json"),
            "--policy",
            str(_POLICY_PATH),
            "--steps",
            "10",
        ]
    )
    assert exit_code == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Error:" in captured.err


def test_barrier_timeout_is_not_masked_and_joins_other_workers(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Ensure barrier timeout raises RuntimeError without masking and joins peers.

    Args: monkeypatch: Pytest monkeypatch fixture.
    Returns: None.
    Raises: AssertionError if RuntimeError is masked, daemon flag is unset, or
        non-stuck peer workers remain alive after cleanup.
    Requires (pre): One slow worker blocks longer than step_timeout and join timeout.
    Ensures (post): Original RuntimeError propagates, workers are daemon threads,
        peer workers are joined, and the stuck worker exits once unblocked.
    """
    roadnet, flows, config, rules = _sample_inputs()
    release_slow = threading.Event()
    original_worker_cls = main_module.IntersectionAgentWorker
    created_workers: list[main_module.IntersectionAgentWorker] = []

    class _SlowWorker(original_worker_cls):
        def __init__(self, *args, **kwargs):
            if kwargs.get("intersection_id") == "int_1":
                def slow_eval(rule, telemetry):
                    release_slow.wait(timeout=3.0)
                    return None
                kwargs["evaluator"] = slow_eval
            super().__init__(*args, **kwargs)
            created_workers.append(self)

        def join(self, timeout: float | None = None) -> None:
            # Keep the stuck-worker test fast while still exercising the stuck path.
            super().join(timeout=0.05 if self.intersection_id == "int_1" else timeout)

    monkeypatch.setattr(main_module, "IntersectionAgentWorker", _SlowWorker)
    try:
        with pytest.raises(RuntimeError, match="timed out"):
            run_policy(roadnet, flows, config, rules, steps=5, step_timeout=0.05)

        assert len(created_workers) == len(roadnet.get_intersections())
        assert all(worker.daemon for worker in created_workers)
        peers = [w for w in created_workers if w.intersection_id != "int_1"]
        assert all(not peer.is_alive() for peer in peers)
        stuck = next(w for w in created_workers if w.intersection_id == "int_1")
        assert stuck.is_alive()
    finally:
        release_slow.set()
        for worker in created_workers:
            original_worker_cls.join(worker, timeout=1.0)
            assert not worker.is_alive()


def test_worker_runtime_errors_are_counted_and_reported() -> None:
    """Count worker DSLRuntimeErrors in RunResult and surface a report warning.

    Args: None.
    Returns: None.
    Raises: AssertionError if runtime errors are omitted from RunResult or report.
    Requires (pre): A rule references an unknown lane id so evaluation fails at runtime.
    Ensures (post): RunResult.runtime_errors records all errors and format_report warns.
    """
    roadnet, flows, config, _ = _sample_inputs()
    bad_rules, issues = build_policy(
        "RULE bad: IF waiting(lane_missing) > 0 THEN next_phase(int_1)\n"
    )
    assert issues == ()

    fixed = run_fixed_time(roadnet, flows, config, steps=5)
    policy = run_policy(roadnet, flows, config, bad_rules, steps=5)
    assert policy.runtime_errors == 5
    assert policy.rules_fired == 0

    report = format_report(fixed, policy)
    assert "Warning: 5 worker rule evaluation error(s)" in report


def test_rush_scenario_exercises_all_intersections_routing_and_emergency_r6() -> None:
    """Verify extended rush scenario runs the full loop, routing, and real r6 preemption.

    Args: None.
    Returns: None.
    Raises: AssertionError if emergency r6, rush cycle r10, or runtime stability fail.
    Requires (pre): examples/rush_config.json and examples/rush_flow.json exist.
    Ensures (post): r6 and r10 fire and apply with zero worker runtime errors.
    """
    fixed, policy = run_demo(
        _ROOT / "examples" / "rush_config.json",
        _POLICY_PATH,
        steps=120,
        roadnet_path=_ROADNET_PATH,
        flow_path=_ROOT / "examples" / "rush_flow.json",
    )
    assert fixed.steps == 120 and policy.steps == 120
    assert policy.runtime_errors == 0
    fired_rules = {event.rule_id for event in policy.event_log.events}
    applied_rules = {
        event.rule_id for event in policy.event_log.events if event.applied
    }
    assert "r10" in applied_rules
    assert "r6" in fired_rules
    assert "r6" in applied_rules
    assert any(
        event.rule_id == "r6"
        and event.intersection_id == "int_1"
        and event.args == ("int_1", "EMERGENCY_GREEN")
        and event.applied
        for event in policy.event_log.events
    )


def test_arterial_scenario_beats_fixed_time_and_fires_many_distinct_rules() -> None:
    """Verify twin 4-way arterial loads cleanly, beats fixed-time, and triggers >=8 rules.

    Args: None.
    Returns: None.
    Raises: AssertionError if validation fails, too few rules fire, or policy regresses.
    Requires (pre): examples/arterial_*.json and policies/arterial_rules.tl exist.
    Ensures (post): Policy improves both avg travel time and unfinished count with 0 errors.
    """
    roadnet = load_roadnet(_ROOT / "examples" / "arterial_roadnet.json")
    rules, issues = build_policy(
        (_ROOT / "policies" / "arterial_rules.tl").read_text(encoding="utf-8")
    )
    assert issues == ()
    assert validate_policy(rules, roadnet) == []

    fixed, policy = run_demo(
        _ROOT / "examples" / "arterial_config.json",
        _ROOT / "policies" / "arterial_rules.tl",
        steps=200,
    )
    assert fixed.steps == 200 and policy.steps == 200
    assert policy.runtime_errors == 0
    applied_rules = {
        event.rule_id for event in policy.event_log.events if event.applied
    }
    assert len(applied_rules) >= 8
    assert {"r1", "r2", "r3", "r4", "r5", "r6"}.issubset(applied_rules)
    assert policy.average_travel_time < fixed.average_travel_time
    assert policy.unfinished_vehicles < fixed.unfinished_vehicles
