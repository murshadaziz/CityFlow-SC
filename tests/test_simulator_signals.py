"""Tests for fixed-time traffic signals and network-wide telemetry."""

import math

import pytest

from cityflow_lite.roadnet import (
    Intersection,
    Lane,
    Road,
    RoadLink,
    RoadNet,
    TrafficLight,
)
from cityflow_lite.simulator import Simulator


_PHASES = [
    {"time": 1.0, "availableRoadLinks": [0], "name": "NS_GREEN"},
    {"time": 2.0, "availableRoadLinks": [], "name": "NS_RED"},
]


def _network(phases: list[dict[str, object]] | None = None) -> RoadNet:
    """Build a two-road network with a controlled movement at int_2.

    Args: phases: Optional signal phases for int_2.
    Returns: A valid road network.
    Raises: AssertionError if the fixture violates the road-network invariant.
    Requires (pre): Each phase references an existing road link.
    Ensures (post): road_A may enter road_B only through int_2's signal.
    """
    return RoadNet(
        [
            Road("road_A", "int_1", "int_2", [Lane("lane_A", 4.0, 10)]),
            Road("road_B", "int_2", "int_3", [Lane("lane_B", 100.0, 10)]),
        ],
        [
            Intersection("int_1", [], TrafficLight([])),
            Intersection(
                "int_2",
                [RoadLink("road_A", "road_B", "go_straight")],
                TrafficLight(phases if phases is not None else _PHASES),
            ),
            Intersection("int_3", [], TrafficLight([])),
        ],
    )


def _flow(
    *,
    route: list[str] | None = None,
    speed: float = 10.0,
    end_time: float = 0.0,
) -> dict[str, object]:
    """Create one CityFlow-style flow for signal tests.

    Args: route: Optional road route, defaulting to road_A then road_B.
    speed: Initial vehicle speed in meters per second.
    end_time: Last scheduled spawn time, or -1 for no end.
    Returns: A valid flow definition.
    Raises: None.
    Requires (pre): None.
    Ensures (post): The flow uses valid vehicle and schedule fields.
    """
    return {
        "vehicle": {
            "length": 2.0,
            "maxSpeed": 10.0,
            "minGap": 1.0,
            "headway": 0.5,
            "maxPosAcc": 2.0,
            "maxNegAcc": 4.0,
            "speed": speed,
        },
        "route": route or ["road_A", "road_B"],
        "interval": 1.0,
        "startTime": 0.0,
        "endTime": end_time,
    }


def _simulator(
    *,
    phases: list[dict[str, object]] | None = None,
    flow: dict[str, object] | None = None,
    start_hour: float = 6.0,
) -> Simulator:
    """Create a simulator with an optional flow and signal schedule.

    Args: phases: Optional signal phase definitions.
    flow: Optional flow definition.
    start_hour: Hour used for time_of_day calculations.
    Returns: A simulator initialized at time zero.
    Raises: ValueError if the fixture inputs are invalid.
    Requires (pre): Supplied phases and flow reference valid roads and links.
    Ensures (post): The signal starts at its first phase.
    """
    return Simulator(
        _network(phases),
        [] if flow is None else [flow],
        {"interval": 1.0, "seed": 3, "start_hour": start_hour},
    )


def test_vehicles_stop_at_red_and_move_on_green() -> None:
    """Keep a vehicle at a red link and transfer it when the link turns green.

    Args: None.
    Returns: None.
    Raises: AssertionError if signal state does not control road crossing.
    Requires (pre): Phase 0 opens the link and phase 1 closes it.
    Ensures (post): The vehicle remains on road_A at red and enters road_B at green.
    """
    simulator = _simulator(flow=_flow())
    simulator.set_tl_phase("int_2", 1)

    simulator.next_step()

    assert simulator.get_lane_vehicle_count()["lane_A"] == 1
    assert simulator.get_lane_vehicle_count()["lane_B"] == 0
    assert simulator._active_vehicles["flow_0_0"].lane_key == ("road_A", 0)

    simulator.set_phase("int_2", "NS_GREEN")
    simulator.next_step()

    assert simulator.get_lane_vehicle_count()["lane_A"] == 0
    assert simulator.get_lane_vehicle_count()["lane_B"] == 1
    assert simulator._active_vehicles["flow_0_0"].lane_key == ("road_B", 0)


def test_fixed_time_cycle_advances_at_phase_durations() -> None:
    """Advance the signal when elapsed phase time reaches its duration.

    Args: None.
    Returns: None.
    Raises: AssertionError if phase index or elapsed phase time is incorrect.
    Requires (pre): The phases last one and two seconds.
    Ensures (post): The signal follows a repeating three-second cycle.
    """
    simulator = _simulator()

    assert simulator.telemetry("int_2").phase_id == 0
    assert simulator.telemetry("int_2").phase_time == 0.0
    simulator.next_step()
    assert simulator.telemetry("int_2").phase_id == 1
    assert simulator.telemetry("int_2").phase_time == 0.0
    simulator.next_step()
    assert simulator.telemetry("int_2").phase_id == 1
    assert simulator.telemetry("int_2").phase_time == 1.0
    simulator.next_step()
    assert simulator.telemetry("int_2").phase_id == 0
    assert simulator.telemetry("int_2").phase_time == 0.0


def test_set_tl_phase_and_set_phase_reset_phase_time() -> None:
    """Set a phase by index or name and reset its elapsed time.

    Args: None.
    Returns: None.
    Raises: AssertionError if setters do not select the phase or reset its clock.
    Requires (pre): int_2 contains the named phases.
    Ensures (post): Phase index, name, and elapsed time reflect each setter.
    """
    simulator = _simulator()
    simulator.next_step()
    assert simulator.telemetry("int_2").phase_time == 0.0

    simulator.set_tl_phase("int_2", 1)
    record = simulator.telemetry("int_2")
    assert record.phase_id == 1
    assert record.phase_name == "NS_RED"
    assert record.phase_time == 0.0

    simulator.set_phase("int_2", "NS_GREEN")
    record = simulator.telemetry("int_2")
    assert record.phase_id == 0
    assert record.phase_name == "NS_GREEN"
    assert record.phase_time == 0.0


def test_telemetry_matches_direct_network_counts_and_metrics() -> None:
    """Return network-wide counts, speeds, density, and time of day.

    Args: None.
    Returns: None.
    Raises: AssertionError if telemetry differs from simulator lane state.
    Requires (pre): One vehicle moves on road_A without leaving during the step.
    Ensures (post): Telemetry maps cover every lane and road in the network.
    """
    flow = _flow(route=["road_A"], speed=0.5)
    vehicle_params = flow["vehicle"]
    assert isinstance(vehicle_params, dict)
    vehicle_params["maxPosAcc"] = 0.0
    simulator = _simulator(flow=flow, start_hour=23.9999)
    simulator.next_step()

    record = simulator.telemetry("int_3")

    assert record.step == 1
    assert record.intersection_id == "int_3"
    assert record.time_of_day == pytest.approx((23.9999 + 1 / 3600) % 24)
    assert dict(record.lane_waiting) == dict(simulator.get_lane_waiting_vehicle_count())
    assert dict(record.road_vehicle_count) == {"road_A": 1, "road_B": 0}
    assert record.road_avg_speed["road_A"] == pytest.approx(0.5)
    assert record.road_avg_speed["road_B"] == 0.0
    assert record.road_density["road_A"] == pytest.approx(2.0 / 4.0)
    assert record.road_density["road_B"] == 0.0
    assert record.emergency_near is False


def test_telemetry_maps_are_read_only() -> None:
    """Prevent mutation of every telemetry map returned by the simulator.

    Args: None.
    Returns: None.
    Raises: AssertionError if a map is mutable or telemetry changes.
    Requires (pre): The network has known lane and road identifiers.
    Ensures (post): All telemetry mappings reject writes.
    """
    record = _simulator().telemetry("int_2")

    with pytest.raises(TypeError):
        record.lane_waiting["lane_A"] = 1
    with pytest.raises(TypeError):
        record.road_vehicle_count["road_A"] = 1
    with pytest.raises(TypeError):
        record.road_avg_speed["road_A"] = 2.0
    with pytest.raises(TypeError):
        record.road_density["road_A"] = 0.5


def test_unknown_intersections_and_phases_raise_value_error() -> None:
    """Reject unknown signal identifiers, indices, and names.

    Args: None.
    Returns: None.
    Raises: AssertionError if invalid signal requests are accepted.
    Requires (pre): Only int_2 has the two configured signal phases.
    Ensures (post): Invalid requests raise ValueError.
    """
    simulator = _simulator()

    with pytest.raises(ValueError):
        simulator.set_tl_phase("int_missing", 0)
    with pytest.raises(ValueError):
        simulator.set_tl_phase("int_2", 2)
    with pytest.raises(ValueError):
        simulator.set_phase("int_2", "MISSING")
    with pytest.raises(ValueError):
        simulator.telemetry("int_missing")


def test_simulator_invariants_hold_after_one_hundred_steps() -> None:
    """Keep traffic and signals valid over repeated cycles and spawn attempts.

    Args: None.
    Returns: None.
    Raises: AssertionError if any step violates simulator invariants.
    Requires (pre): The flow follows the signaled road link.
    Ensures (post): The simulator remains valid after 100 updates.
    """
    simulator = _simulator(
        flow=_flow(end_time=10.0),
    )

    for _ in range(100):
        simulator.next_step()
        assert simulator._check_rep()


def test_telemetry_rejects_non_finite_start_hour() -> None:
    """Reject a non-finite start hour when constructing the simulator.

    Args: None.
    Returns: None.
    Raises: AssertionError if an invalid config is accepted.
    Requires (pre): The config contains a non-finite start_hour.
    Ensures (post): Invalid time configuration raises ValueError.
    """
    with pytest.raises(ValueError):
        Simulator(_network(), [], {"interval": 1.0, "start_hour": math.nan})
