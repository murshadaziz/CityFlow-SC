"""Tests for the Task 12 CLI demo comparing policy-driven and fixed-time runs."""

from dataclasses import FrozenInstanceError
import json
from pathlib import Path
import threading

import pytest

from cityflow_lite.dsl.builder import build_policy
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
