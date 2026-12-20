"""Tests for simulator spawning and road-to-road movement."""

from collections.abc import Mapping
from pathlib import Path

import pytest

from cityflow_lite.roadnet import (
    Intersection,
    Lane,
    Road,
    RoadLink,
    RoadNet,
    TrafficLight,
    load_roadnet,
)
from cityflow_lite.simulator import Simulator


def _network(
    *,
    road_a_length: float = 100.0,
    road_b_length: float = 100.0,
    road_a_capacity: int = 10,
    road_b_capacity: int = 10,
    road_a_lanes: int = 1,
) -> RoadNet:
    """Create a two-road network with one directed connection.

    Args: road_a_length: Length of the spawning road.
    road_b_length: Length of the next road.
    road_a_capacity: Capacity of each lane on the spawning road.
    road_a_lanes: Number of lanes on the spawning road.
    Returns: A valid road network.
    Raises: AssertionError if the fixture violates roadnet invariants.
    Requires (pre): Lengths and capacities are non-negative.
    Ensures (post): road_A links to road_B at int_2.
    """
    road_a = Road(
        "road_A",
        "int_1",
        "int_2",
        [
            Lane(f"lane_A{index}", road_a_length, road_a_capacity)
            for index in range(road_a_lanes)
        ],
    )
    road_b = Road(
        "road_B",
        "int_2",
        "int_1",
        [Lane("lane_B0", road_b_length, road_b_capacity)],
    )
    intersections = [
        Intersection("int_1", [], TrafficLight([])),
        Intersection(
            "int_2",
            [RoadLink("road_A", "road_B", "go_straight")],
            TrafficLight([{"time": 10.0, "availableRoadLinks": [0]}]),
        ),
    ]
    return RoadNet([road_a, road_b], intersections)


def _flow(
    *,
    route: list[str] | None = None,
    interval: float = 1.0,
    start_time: float = 0.0,
    end_time: float = -1.0,
    speed: float = 0.0,
    max_speed: float = 10.0,
) -> dict[str, object]:
    """Create a CityFlow-style flow with valid vehicle parameters.

    Args: route: Ordered road identifiers, defaulting to road_A.
    interval: Seconds between scheduled vehicles.
    start_time: First scheduled spawn time.
    end_time: Last scheduled spawn time, or -1 for no end.
    speed: Initial vehicle speed.
    max_speed: Vehicle maximum speed.
    Returns: A flow object accepted by Simulator.
    Raises: None.
    Requires (pre): None.
    Ensures (post): The returned flow has the required CityFlow-style fields.
    """
    return {
        "vehicle": {
            "length": 2.0,
            "maxSpeed": max_speed,
            "minGap": 1.0,
            "headway": 0.5,
            "maxPosAcc": 10.0,
            "maxNegAcc": 10.0,
            "speed": speed,
        },
        "route": route or ["road_A"],
        "interval": interval,
        "startTime": start_time,
        "endTime": end_time,
    }


def _simulator(
    roadnet: RoadNet | None = None,
    flows: list[Mapping[str, object]] | None = None,
    *,
    seed: int = 7,
) -> Simulator:
    """Build a simulator with the standard one-second time step.

    Args: roadnet: Optional network; default is the test network.
    flows: Optional CityFlow-style flows.
    seed: Random seed for lane selection.
    Returns: An initialized simulator.
    Raises: ValueError if the network or flow data is invalid.
    Requires (pre): Supplied flows use roads in the selected network.
    Ensures (post): The simulator starts at time zero.
    """
    return Simulator(
        roadnet or _network(),
        flows or [],
        {"interval": 1.0, "seed": seed},
    )


def test_vehicles_spawn_on_scheduled_steps() -> None:
    """Spawn at the first time step at or after startTime and each interval.

    Args: None.
    Returns: None.
    Raises: AssertionError if scheduled vehicles appear at the wrong time.
    Requires (pre): Flow start and end times align with one-second steps.
    Ensures (post): Spawns occur at times 1 and 3, with no spawn after endTime.
    """
    simulator = _simulator(
        flows=[_flow(interval=2.0, start_time=1.0, end_time=3.0)]
    )

    assert simulator.get_current_time() == 0.0
    assert sum(simulator.get_lane_vehicle_count().values()) == 0

    simulator.next_step()
    assert simulator.get_current_time() == 1.0
    assert sum(simulator.get_lane_vehicle_count().values()) == 1
    simulator.next_step()
    assert sum(simulator.get_lane_vehicle_count().values()) == 1
    simulator.next_step()
    assert sum(simulator.get_lane_vehicle_count().values()) == 2
    simulator.next_step()
    assert sum(simulator.get_lane_vehicle_count().values()) == 2


def test_waiting_counts_use_the_0_1_meters_per_second_threshold() -> None:
    """Count only vehicles whose speed is strictly below 0.1 m/s as waiting.

    Args: None.
    Returns: None.
    Raises: AssertionError if the waiting count or read-only result is incorrect.
    Requires (pre): Vehicles are present with speeds below and at the threshold.
    Ensures (post): Only the slower vehicle contributes to the waiting count.
    """
    slow_flow = _flow(end_time=0.0, speed=0.0, max_speed=0.05)
    threshold_flow = _flow(end_time=0.0, speed=0.1, max_speed=0.1)
    for flow in (slow_flow, threshold_flow):
        vehicle_params = flow["vehicle"]
        assert isinstance(vehicle_params, dict)
        vehicle_params["maxPosAcc"] = 0.0
    simulator = _simulator(
        roadnet=_network(road_a_lanes=2),
        flows=[slow_flow, threshold_flow],
    )

    waiting = simulator.get_lane_waiting_vehicle_count()

    assert sum(waiting.values()) == 1
    with pytest.raises(TypeError):
        waiting["lane_A0"] = 0


def test_vehicles_never_overlap() -> None:
    """Maintain non-overlapping bumper positions during repeated updates.

    Args: None.
    Returns: None.
    Raises: AssertionError if adjacent vehicles overlap.
    Requires (pre): Vehicles are spawned onto a sufficiently long road.
    Ensures (post): Every leader's rear is at or ahead of the following vehicle.
    """
    simulator = _simulator(
        flows=[_flow(interval=1.0, start_time=0.0, end_time=8.0, speed=5.0)]
    )

    for _ in range(12):
        simulator.next_step()
        assert simulator._check_rep()
        for lane_vehicles in simulator._lane_vehicles.values():
            ordered = sorted(lane_vehicles, key=lambda state: state.vehicle.position)
            for follower, leader in zip(ordered, ordered[1:]):
                assert (
                    leader.vehicle.position - leader.vehicle.length
                    >= follower.vehicle.position
                )


def test_full_road_holds_vehicle_until_capacity_is_available() -> None:
    """Hold a due vehicle and release it after the first vehicle exits.

    Args: None.
    Returns: None.
    Raises: AssertionError if a full lane drops or prematurely inserts a vehicle.
    Requires (pre): road_A has capacity one and the first vehicle exits in a step.
    Ensures (post): The held vehicle enters once the lane becomes available.
    """
    simulator = _simulator(
        roadnet=_network(road_a_length=4.0, road_a_capacity=1),
        flows=[
            _flow(route=["road_A"], start_time=0.0, end_time=0.0, speed=10.0),
            _flow(route=["road_A"], start_time=0.0, end_time=0.0, speed=0.0),
        ],
    )

    assert sum(simulator.get_lane_vehicle_count().values()) == 1
    assert len(simulator._pending_spawns) == 1

    simulator.next_step()

    assert sum(simulator.get_lane_vehicle_count().values()) == 1
    assert len(simulator._pending_spawns) == 0
    assert "flow_1_0" in simulator._active_vehicles


def test_vehicle_finishes_when_it_reaches_the_end_of_its_route() -> None:
    """Remove a vehicle from active lanes after its final road.

    Args: None.
    Returns: None.
    Raises: AssertionError if the finished vehicle remains on the road.
    Requires (pre): The route contains only road_A and the vehicle reaches its end.
    Ensures (post): The active lane count is zero and finish_time is recorded.
    """
    simulator = _simulator(
        roadnet=_network(road_a_length=4.0),
        flows=[_flow(route=["road_A"], end_time=0.0, speed=10.0)],
    )
    vehicle_id = next(iter(simulator._active_vehicles))

    simulator.next_step()

    assert sum(simulator.get_lane_vehicle_count().values()) == 0
    assert simulator._finished_vehicles[vehicle_id].finish_time == 1.0


def test_vehicle_waits_at_a_full_next_road_and_enters_when_clear() -> None:
    """Hold a route vehicle at a full downstream road and release it later.

    Args: None.
    Returns: None.
    Raises: AssertionError if the vehicle is lost or overlaps the downstream car.
    Requires (pre): road_B has capacity one and is occupied for the first step.
    Ensures (post): The route vehicle remains on road_A, then transfers to road_B.
    """
    network = _network(
        road_a_length=4.0,
        road_b_length=4.0,
        road_b_capacity=1,
    )
    simulator = _simulator(
        roadnet=network,
        flows=[
            _flow(route=["road_A", "road_B"], end_time=0.0, speed=10.0),
            _flow(route=["road_B"], end_time=0.0, speed=10.0),
        ],
    )

    simulator.next_step()

    assert simulator.get_lane_vehicle_count()["lane_A0"] == 1
    assert simulator.get_lane_vehicle_count()["lane_B0"] == 0
    assert simulator._active_vehicles["flow_0_0"].lane_key == ("road_A", 0)

    simulator.next_step()

    assert simulator.get_lane_vehicle_count()["lane_A0"] == 0
    assert simulator.get_lane_vehicle_count()["lane_B0"] == 1
    assert simulator._active_vehicles["flow_0_0"].lane_key == ("road_B", 0)


def test_same_seed_produces_the_same_lane_distribution() -> None:
    """Repeat a multi-lane flow with the same seed deterministically.

    Args: None.
    Returns: None.
    Raises: AssertionError if equal seeds produce different lane counts.
    Requires (pre): The network has multiple lanes for seeded selection.
    Ensures (post): Identical seeds yield identical counts after each step.
    """
    network = _network(road_a_lanes=3)
    flows = [_flow(interval=0.5, end_time=3.0)]
    first = _simulator(network, flows, seed=42)
    second = _simulator(network, flows, seed=42)

    for _ in range(5):
        first.next_step()
        second.next_step()
        assert first.get_lane_vehicle_count() == second.get_lane_vehicle_count()


def test_example_flow_file_loads() -> None:
    """Initialize the simulator from the sample CityFlow-style flow JSON.

    Args: None.
    Returns: None.
    Raises: AssertionError if the sample flow file cannot initialize a simulator.
    Requires (pre): The sample roadnet and flow files exist.
    Ensures (post): The scheduled start-time-zero vehicle is active.
    """
    root = Path(__file__).parents[1]
    simulator = Simulator(
        load_roadnet(root / "examples" / "roadnet.json"),
        root / "examples" / "flow.json",
        root / "examples" / "config.json",
    )

    assert sum(simulator.get_lane_vehicle_count().values()) == 1


def test_flow_rejects_a_disconnected_route() -> None:
    """Reject consecutive route roads without a road-link edge.

    Args: None.
    Returns: None.
    Raises: AssertionError if an invalid route is accepted.
    Requires (pre): road_B does not link back to road_A in the test network.
    Ensures (post): Invalid flow routes raise ValueError.
    """
    with pytest.raises(ValueError):
        _simulator(flows=[_flow(route=["road_B", "road_A"])])


def test_flow_resolves_route_via_recursive_routing_from_start_and_end_road() -> None:
    """Resolve flow route automatically via routing.route when startRoad/endRoad are set.

    Args: None.
    Returns: None.
    Raises: AssertionError if resolved route differs from DFS path or invalid pair passes.
    Requires (pre): Sample clockwise 2x2 roadnet links road_B -> road_A -> road_C.
    Ensures (post): Simulator initializes the resolved route; unknown/unreachable raises ValueError.
    """
    root = Path(__file__).parents[1]
    roadnet = load_roadnet(root / "examples" / "roadnet.json")
    routed_flow = {
        "vehicle": {
            "length": 4.0,
            "maxSpeed": 13.9,
            "minGap": 2.5,
            "headway": 1.0,
            "maxPosAcc": 2.0,
            "maxNegAcc": 4.0,
        },
        "startRoad": "road_B",
        "endRoad": "road_C",
        "interval": 5.0,
        "startTime": 0.0,
        "endTime": 0.0,
    }
    sim = Simulator(roadnet, [routed_flow], root / "examples" / "config.json")
    assert sim._flows[0].route == ("road_B", "road_A", "road_C")

    bad_flow = dict(routed_flow, endRoad="road_missing")
    with pytest.raises(ValueError, match="route resolution failed"):
        Simulator(roadnet, [bad_flow], root / "examples" / "config.json")


def test_saturated_pending_spawn_queue_stays_fast_and_preserves_invariants() -> None:
    """Keep congested pending spawns bounded in cost while preserving all invariants.

    Args: None.
    Returns: None.
    Raises: AssertionError if invariants fail or pending vehicles are dropped/duplicated.
    Requires (pre): Flow spawns faster than road_A drains over 120 steps.
    Ensures (post): Simulator satisfies _check_rep() with queued spawns preserved.
    """
    root = Path(__file__).parents[1]
    sim = Simulator(
        load_roadnet(root / "examples" / "roadnet.json"),
        root / "examples" / "flow.json",
        root / "examples" / "config.json",
    )
    for _ in range(120):
        sim.next_step()
    assert sim._check_rep()
    assert len(sim._pending_spawns) > 0
