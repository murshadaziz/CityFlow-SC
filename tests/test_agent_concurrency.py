"""Concurrency, lockstep, ownership, fault-tolerance, and determinism tests."""

import json
from pathlib import Path
import threading

import pytest

from cityflow_lite.agent import IntersectionAgentWorker
from cityflow_lite.dsl.ast_nodes import Action, Rule
from cityflow_lite.dsl.builder import build_policy
from cityflow_lite.dsl.interpreter import evaluate
from cityflow_lite.dto import ActionRequest, Event, TelemetryRecord
from cityflow_lite.roadnet import RoadNet, load_roadnet
from cityflow_lite.simulator import Simulator
from cityflow_lite.state import SharedState


_ROOT = Path(__file__).resolve().parents[1]
_ROADNET_PATH = _ROOT / "examples" / "roadnet.json"
_FLOW_PATH = _ROOT / "examples" / "flow.json"
_CONFIG_PATH = _ROOT / "examples" / "config.json"
_POLICY_PATH = _ROOT / "policies" / "rules.tl"


def _load_roadnet() -> RoadNet:
    """Load the 2x2 sample road network fixture."""
    return load_roadnet(_ROADNET_PATH)


def _load_policy() -> tuple[Rule, ...]:
    """Parse policies/rules.tl and assert zero syntax issues."""
    rules, issues = build_policy(_POLICY_PATH.read_text(encoding="utf-8"))
    assert issues == ()
    return rules


def _make_telemetry(
    step: int,
    intersection_id: str,
    *,
    waiting_n1: int = 0,
    density_c: float = 0.0,
    waiting_s2: int = 0,
    emergency: bool = False,
) -> TelemetryRecord:
    """Build a valid immutable telemetry snapshot covering all sample lanes/roads."""
    return TelemetryRecord(
        step=step,
        time_of_day=8.0,
        intersection_id=intersection_id,
        phase_id=0,
        phase_name="NS_GREEN",
        phase_time=10.0,
        lane_waiting={
            "lane_N1": waiting_n1,
            "lane_E1": 0,
            "lane_N2": 0,
            "lane_S2": waiting_s2,
            "lane_E2": 0,
        },
        road_vehicle_count={"road_A": 1, "road_B": 1, "road_C": 1, "road_D": 1},
        road_avg_speed={"road_A": 5.0, "road_B": 5.0, "road_C": 5.0, "road_D": 5.0},
        road_density={"road_A": 0.1, "road_B": 0.1, "road_C": density_c, "road_D": 0.1},
        emergency_near=emergency,
    )


def _start_workers(
    roadnet: RoadNet,
    rules: tuple[Rule, ...],
    state: SharedState,
    stop_event: threading.Event,
    evaluator=evaluate,
) -> list[IntersectionAgentWorker]:
    """Create and start one worker thread per intersection in roadnet."""
    workers = [
        IntersectionAgentWorker(
            intersection_id=iid,
            rules=rules,
            roadnet=roadnet,
            shared_state=state,
            stop_event=stop_event,
            evaluator=evaluator,
        )
        for iid in sorted(roadnet.get_intersections())
    ]
    for worker in workers:
        worker.start()
    return workers


def _shutdown_workers(
    workers: list[IntersectionAgentWorker],
    state: SharedState,
    stop_event: threading.Event,
) -> None:
    """Signal stop, unblock waiting threads, and assert all workers join cleanly."""
    stop_event.set()
    state.close()
    for worker in workers:
        worker.join(timeout=2.0)
        assert not worker.is_alive(), f"worker {worker.name} failed to exit"


def test_shared_state_validation_and_timeout() -> None:
    """Validate SharedState preconditions, timeout behavior, and close wakeup.

    Args: None.
    Returns: None.
    Raises: AssertionError if validation or timeout semantics fail.
    Requires (pre): SharedState uses one Lock and one Condition on that lock.
    Ensures (post): Invalid inputs raise ValueError; wait_for_step times out cleanly.
    """
    with pytest.raises(ValueError):
        SharedState(())

    state = SharedState(("int_1", "int_2"))
    assert state._check_rep()

    records = {
        "int_1": _make_telemetry(0, "int_1"),
        "int_2": _make_telemetry(0, "int_2"),
    }
    state.publish_telemetry(0, records)
    assert state.get_telemetry("int_1") == records["int_1"]

    with pytest.raises(ValueError):
        state.publish_telemetry(0, records)

    with pytest.raises(ValueError):
        state.push_requests(
            0,
            (ActionRequest(1, "int_1", "r1", 0, "next_phase", ("int_1",)),),
        )

    assert state.wait_for_step(0, timeout=0.05) is False
    state.close()
    assert state.wait_for_step(0, timeout=0.5) is False


def test_four_workers_lockstep_many_iterations_no_lost_or_duplicated_requests() -> None:
    """Run 4 workers for 60 lockstep steps with exact request accounting.

    Args: None.
    Returns: None.
    Raises: AssertionError if any request is lost, duplicated, or out of order.
    Requires (pre): Rules span int_1, int_2, and int_4 (via road_C).
    Ensures (post): Every step matches the exact expected set with zero duplicates.
    """
    roadnet = _load_roadnet()
    rules = _load_policy()
    state = SharedState(roadnet.get_intersections())
    stop_event = threading.Event()
    workers = _start_workers(roadnet, rules, state, stop_event)

    try:
        for step in range(60):
            waiting_n1 = 12 if step % 2 == 0 else 0
            waiting_s2 = 20 if step % 3 == 0 else 0
            density_c = 0.9 if step % 5 == 0 else 0.2
            telemetry = {
                iid: _make_telemetry(
                    step,
                    iid,
                    waiting_n1=waiting_n1,
                    waiting_s2=waiting_s2,
                    density_c=density_c,
                )
                for iid in roadnet.get_intersections()
            }
            state.publish_telemetry(step, telemetry)
            assert state.wait_for_step(step, timeout=2.0)

            requests = state.take_requests(step)
            # Second take must be empty (no duplicate processing).
            assert state.take_requests(step) == ()

            got_keys = [(r.intersection_id, r.rule_id, r.name, r.args) for r in requests]
            # No duplicates.
            assert len(got_keys) == len(set(got_keys))

            # Always active: r10 (time_of_day=8.0 in [7,9]).
            expected = {("int_1", "r10", "set_cycle", ("int_1", 90))}
            if waiting_n1 > 10:
                expected.add(("int_1", "r1", "set_phase", ("int_1", "NS_GREEN")))
            if waiting_s2 > 15:
                expected.add(("int_2", "r8", "set_phase", ("int_2", "NS_GREEN")))
            if density_c > 0.8:
                expected.add(("int_4", "r9", "reroute", ("road_C", "road_D")))

            assert set(got_keys) == expected
            assert all(r.step == step for r in requests)
            assert all(worker.get_errors() == () for worker in workers)
    finally:
        _shutdown_workers(workers, state, stop_event)


def test_workers_only_own_and_emit_owned_rules() -> None:
    """Ensure every worker filters strictly to rules owned by its intersection.

    Args: None.
    Returns: None.
    Raises: AssertionError if ownership overlaps or misses any rule.
    Requires (pre): All 10 policy rules are passed to all 4 workers.
    Ensures (post): Partition of owned_rules across workers is disjoint and complete.
    """
    roadnet = _load_roadnet()
    rules = _load_policy()
    state = SharedState(roadnet.get_intersections())
    stop_event = threading.Event()
    workers = {
        w.intersection_id: w
        for w in _start_workers(roadnet, rules, state, stop_event)
    }

    try:
        owned_map = {
            iid: {rule.id for rule in worker.owned_rules}
            for iid, worker in workers.items()
        }
        assert owned_map == {
            "int_1": {"r1", "r2", "r3", "r5", "r6", "r7", "r10"},
            "int_2": {"r4", "r8"},
            "int_3": set(),
            "int_4": {"r9"},
        }
    finally:
        _shutdown_workers(list(workers.values()), state, stop_event)


def _run_lockstep_sim(steps: int) -> tuple[list[Event], dict[str, int], float | None]:
    """Run one complete 4-worker lockstep simulation with fixed seed=0."""
    roadnet = _load_roadnet()
    flows = json.loads(_FLOW_PATH.read_text(encoding="utf-8"))
    config = json.loads(_CONFIG_PATH.read_text(encoding="utf-8"))
    rules = _load_policy()

    sim = Simulator(roadnet, flows, config)
    intersection_ids = tuple(sorted(roadnet.get_intersections()))
    state = SharedState(intersection_ids)
    stop_event = threading.Event()
    workers = _start_workers(roadnet, rules, state, stop_event)
    all_events: list[Event] = []

    try:
        for step in range(steps):
            records = {iid: sim.telemetry(iid) for iid in intersection_ids}
            state.publish_telemetry(step, records)
            assert state.wait_for_step(step, timeout=2.0)
            requests = state.take_requests(step)
            all_events.extend(sim.apply(list(requests)))
            sim.next_step()

        assert sim._check_rep()
        assert state._check_rep()
        assert all(worker.get_errors() == () for worker in workers)
        return (
            all_events,
            dict(sim.get_lane_vehicle_count()),
            sim.get_average_travel_time(),
        )
    finally:
        _shutdown_workers(workers, state, stop_event)


def test_deterministic_lockstep_simulation_for_same_seed() -> None:
    """Produce identical events, counts, and travel time for two runs with same seed.

    Args: None.
    Returns: None.
    Raises: AssertionError if thread scheduling introduces nondeterminism.
    Requires (pre): Lockstep execution runs 4 concurrent workers for 80 steps.
    Ensures (post): Both runs yield identical outcomes and satisfy invariants.
    """
    events_1, counts_1, avg_1 = _run_lockstep_sim(80)
    events_2, counts_2, avg_2 = _run_lockstep_sim(80)

    assert events_1 == events_2
    assert counts_1 == counts_2
    assert avg_1 == avg_2
    assert len(events_1) > 0


def test_dsl_runtime_error_is_logged_and_worker_stays_alive() -> None:
    """Skip rules raising DSLRuntimeError without killing the worker thread.

    Args: None.
    Returns: None.
    Raises: AssertionError if the worker dies, deadlocks, or skips valid rules.
    Requires (pre): Bad rule references an unknown lane id on int_1.
    Ensures (post): Valid rule keeps firing every step and error is recorded.
    """
    roadnet = _load_roadnet()
    bad_policy = (
        "RULE bad: IF waiting(lane_missing) > 0 THEN next_phase(int_1)\n"
        "RULE good: IF time_of_day IN_RANGE(7, 9) THEN set_cycle(int_1, 90)\n"
    )
    rules, issues = build_policy(bad_policy)
    assert issues == ()

    state = SharedState(roadnet.get_intersections())
    stop_event = threading.Event()
    workers = _start_workers(roadnet, rules, state, stop_event)

    try:
        for step in range(5):
            records = {
                iid: _make_telemetry(step, iid) for iid in roadnet.get_intersections()
            }
            state.publish_telemetry(step, records)
            assert state.wait_for_step(step, timeout=2.0)
            requests = state.take_requests(step)
            assert [(r.rule_id, r.name) for r in requests] == [("good", "set_cycle")]

        int_1_worker = next(w for w in workers if w.intersection_id == "int_1")
        assert int_1_worker.is_alive()
        errors = int_1_worker.get_errors()
        assert len(errors) == 5
        assert all(rule_id == "bad" for _, rule_id, _ in errors)
    finally:
        _shutdown_workers(workers, state, stop_event)


def test_unexpected_exception_in_worker_does_not_deadlock_step() -> None:
    """Ensure an unexpected exception during evaluation never deadlocks lockstep.

    Args: None.
    Returns: None.
    Raises: AssertionError if wait_for_step times out or subsequent steps fail.
    Requires (pre): Custom evaluator raises RuntimeError on step 1 for int_1.
    Ensures (post): Step 1 finishes cleanly and step 2 still emits requests.
    """
    roadnet = _load_roadnet()
    rules, issues = build_policy(
        "RULE r10: IF time_of_day IN_RANGE(7, 9) THEN set_cycle(int_1, 90)"
    )
    assert issues == ()

    def flaky_eval(rule: Rule, telemetry: TelemetryRecord) -> Action | None:
        if telemetry.step == 1 and telemetry.intersection_id == "int_1":
            raise RuntimeError("injected failure")
        return evaluate(rule, telemetry)

    state = SharedState(roadnet.get_intersections())
    stop_event = threading.Event()
    workers = _start_workers(roadnet, rules, state, stop_event, evaluator=flaky_eval)

    try:
        for step in range(3):
            records = {
                iid: _make_telemetry(step, iid) for iid in roadnet.get_intersections()
            }
            state.publish_telemetry(step, records)
            assert state.wait_for_step(step, timeout=2.0)
            requests = state.take_requests(step)
            if step == 1:
                assert requests == ()
            else:
                assert [r.rule_id for r in requests] == ["r10"]

        int_1_worker = next(w for w in workers if w.intersection_id == "int_1")
        assert int_1_worker.is_alive()
        assert any("RuntimeError" in msg for _, _, msg in int_1_worker.get_errors())
    finally:
        _shutdown_workers(workers, state, stop_event)


def test_clean_shutdown_before_any_telemetry() -> None:
    """Exit all worker threads cleanly when stopped before any step is published.

    Args: None.
    Returns: None.
    Raises: AssertionError if any worker thread hangs on shutdown.
    Requires (pre): Workers are waiting inside wait_for_telemetry.
    Ensures (post): All workers join promptly after stop_event and close().
    """
    roadnet = _load_roadnet()
    state = SharedState(roadnet.get_intersections())
    stop_event = threading.Event()
    workers = _start_workers(roadnet, (), state, stop_event)
    _shutdown_workers(workers, state, stop_event)


def test_shared_state_prunes_completed_reported_steps() -> None:
    """Ensure completed prior steps are pruned from SharedState._reported on publish.

    Args: None.
    Returns: None.
    Raises: AssertionError if completed step entries accumulate unboundedly.
    Requires (pre): Each step completes with all intersections calling mark_done.
    Ensures (post): _reported retains only the active step rather than all historical steps.
    """
    state = SharedState(("int_1", "int_2"))
    for step in range(10):
        records = {
            "int_1": _make_telemetry(step, "int_1"),
            "int_2": _make_telemetry(step, "int_2"),
        }
        state.publish_telemetry(step, records)
        state.mark_done(step, "int_1")
        state.mark_done(step, "int_2")
        assert state.wait_for_step(step, timeout=1.0) is True
        state.take_requests(step)
        assert len(state._reported) == 1
        assert set(state._reported) == {step}

    # Pruned completed steps still satisfy wait_for_step and ignore stale mark_done.
    assert state.wait_for_step(0, timeout=0.05) is True
    state.mark_done(0, "int_1")
    assert set(state._reported) == {9}
