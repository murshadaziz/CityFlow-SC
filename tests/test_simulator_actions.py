"""Tests for simulator actions, emergency handling, and travel-time metrics."""

from collections.abc import Mapping

import pytest

from cityflow_lite.dto import ActionRequest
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
    {"time": 10.0, "availableRoadLinks": [0, 1, 2], "name": "NS_GREEN"},
    {"time": 10.0, "availableRoadLinks": [0, 1, 2], "name": "EW_GREEN"},
    {"time": 10.0, "availableRoadLinks": [0, 1, 2], "name": "NS_YELLOW"},
]


def _network() -> RoadNet:
    """Build a four-road network with three movements at its center.

    Args: None.
    Returns: A valid road network.
    Raises: AssertionError if the fixture violates the road-network invariant.
    Requires (pre): None.
    Ensures (post): road_A and road_C can enter road_B or road_D at int_2.
    """
    return RoadNet(
        [
            Road("road_A", "int_1", "int_2", [Lane("lane_A", 4.0, 10)]),
            Road("road_B", "int_2", "int_3", [Lane("lane_B", 100.0, 10)]),
            Road("road_C", "int_4", "int_2", [Lane("lane_C", 10.0, 10)]),
            Road("road_D", "int_2", "int_5", [Lane("lane_D", 100.0, 10)]),
        ],
        [
            Intersection("int_1", [], TrafficLight([])),
            Intersection(
                "int_2",
                [
                    RoadLink("road_A", "road_B", "go_straight"),
                    RoadLink("road_C", "road_B", "turn_left"),
                    RoadLink("road_C", "road_D", "go_straight"),
                ],
                TrafficLight(_PHASES),
            ),
            Intersection("int_3", [], TrafficLight([])),
            Intersection("int_4", [], TrafficLight([])),
            Intersection("int_5", [], TrafficLight([])),
        ],
    )


def _flow(
    route: list[str],
    *,
    emergency: bool = False,
    speed: float = 0.0,
    start_time: float = 0.0,
    end_time: float = 0.0,
    interval: float = 1.0,
) -> dict[str, object]:
    """Create a CityFlow-style flow for the action tests.

    Args: route: Ordered roads used by the flow.
    emergency: Whether the flow contains emergency vehicles.
    speed: Initial vehicle speed in meters per second.
    start_time: Time at which the first vehicle is scheduled.
    end_time: Last scheduled spawn time.
    interval: Seconds between scheduled vehicles.
    Returns: A valid flow definition.
    Raises: None.
    Requires (pre): route is connected in the fixture network.
    Ensures (post): The flow uses valid vehicle and schedule fields.
    """
    return {
        "vehicle": {
            "length": 2.0,
            "maxSpeed": 10.0,
            "minGap": 1.0,
            "headway": 0.5,
            "maxPosAcc": 10.0,
            "maxNegAcc": 10.0,
            "speed": speed,
        },
        "route": route,
        "interval": interval,
        "startTime": start_time,
        "endTime": end_time,
        "emergency": emergency,
    }


def _simulator(
    flows: list[Mapping[str, object]] | None = None,
    *,
    min_green: float = 0.0,
    emergency_radius: float = 50.0,
) -> Simulator:
    """Build a simulator with configurable Task 6c settings.

    Args: flows: Optional vehicle flows.
    min_green: Minimum seconds for a normal phase before it can change.
    emergency_radius: Maximum emergency approach distance in meters.
    Returns: An initialized simulator.
    Raises: ValueError if the configuration or flows are invalid.
    Requires (pre): Supplied flows use roads in the fixture network.
    Ensures (post): All configured flows due at time zero are inserted or queued.
    """
    return Simulator(
        _network(),
        [] if flows is None else flows,
        {
            "interval": 1.0,
            "seed": 11,
            "min_green": min_green,
            "emergency_radius": emergency_radius,
        },
    )


def _request(
    rule_index: int,
    name: str,
    *args: object,
    intersection_id: str = "int_2",
    step: int = 0,
) -> ActionRequest:
    """Create an action request for the current simulator step.

    Args: rule_index: Source rule ordering index.
    name: Action name.
    args: Positional action arguments.
    intersection_id: Intersection that owns the request.
    step: Simulator step associated with the request.
    Returns: An immutable action request.
    Raises: ValueError if the DTO fields are invalid.
    Requires (pre): The request fields satisfy ActionRequest's contract.
    Ensures (post): args is stored as an immutable tuple.
    """
    return ActionRequest(
        step,
        intersection_id,
        f"r{rule_index}",
        rule_index,
        name,
        args,
    )


def test_emergency_phase_request_wins_over_every_normal_phase_request() -> None:
    """Give EMERGENCY_GREEN priority over rules with earlier file indexes.

    Args: None.
    Returns: None.
    Raises: AssertionError if emergency priority or its dynamic phase is wrong.
    Requires (pre): An emergency vehicle is approaching int_2.
    Ensures (post): Emergency applies, normal phase changes lose, and telemetry
        reports the dynamic phase.
    """
    simulator = _simulator(
        [_flow(["road_A", "road_B"], emergency=True)],
        min_green=5.0,
    )
    requests = [
        _request(0, "set_phase", "int_2", "EW_GREEN"),
        _request(9, "set_phase", "int_2", "EMERGENCY_GREEN"),
        _request(1, "next_phase", "int_2"),
    ]

    events = simulator.apply(requests)

    assert [event.applied for event in events] == [False, True, False]
    assert simulator.telemetry("int_2").phase_id == -1
    assert simulator.telemetry("int_2").phase_name == "EMERGENCY_GREEN"


def test_lowest_rule_index_wins_normal_phase_conflict() -> None:
    """Select the phase action belonging to the earliest policy rule.

    Args: None.
    Returns: None.
    Raises: AssertionError if conflict resolution ignores rule ordering.
    Requires (pre): The current phase has met min_green.
    Ensures (post): Only the lowest-index phase action applies.
    """
    simulator = _simulator()

    events = simulator.apply(
        [
            _request(8, "set_phase", "int_2", "NS_YELLOW"),
            _request(2, "set_phase", "int_2", "EW_GREEN"),
            _request(4, "set_phase", "int_2", "NS_GREEN"),
        ]
    )

    assert [event.applied for event in events] == [False, True, False]
    assert simulator.telemetry("int_2").phase_id == 1


def test_at_most_one_phase_change_is_applied_per_intersection_and_step() -> None:
    """Limit each intersection to one phase change in a simulation step.

    Args: None.
    Returns: None.
    Raises: AssertionError if multiple phase changes apply in one step.
    Requires (pre): The current step is zero and min_green is zero.
    Ensures (post): A later apply call cannot add a second phase change.
    """
    simulator = _simulator()
    first_events = simulator.apply(
        [
            _request(0, "next_phase", "int_2"),
            _request(1, "skip_phase", "int_2"),
        ]
    )
    second_events = simulator.apply([_request(0, "set_phase", "int_2", "NS_GREEN")])

    assert [event.applied for event in first_events] == [True, False]
    assert [event.applied for event in second_events] == [False]
    assert simulator.telemetry("int_2").phase_id == 1


def test_non_phase_actions_combine_with_a_phase_change() -> None:
    """Apply duration and route actions alongside the selected phase change.

    Args: None.
    Returns: None.
    Raises: AssertionError if non-phase actions conflict with a phase change.
    Requires (pre): A future flow uses road_A followed by road_B.
    Ensures (post): The phase changes, timings update, and the flow reroutes.
    """
    flow = _flow(
        ["road_A", "road_B"],
        start_time=0.0,
        end_time=1.0,
        interval=1.0,
    )
    simulator = _simulator([flow])
    initial_route = simulator._active_vehicles["flow_0_0"].route

    events = simulator.apply(
        [
            _request(0, "set_phase", "int_2", "EW_GREEN"),
            _request(1, "extend_green", "int_2", 2.0),
            _request(2, "set_cycle", "int_2", 36.0),
            _request(3, "reroute", "road_A", "road_C"),
        ]
    )

    assert [event.applied for event in events] == [True, True, True, True]
    assert simulator.telemetry("int_2").phase_id == 1
    assert simulator._signals["int_2"].phase_durations == pytest.approx(
        (11.25, 13.5, 11.25)
    )
    assert simulator._flows[0].route == ("road_C", "road_B")
    assert initial_route == ("road_A", "road_B")

    simulator.next_step()

    assert simulator._active_vehicles["flow_0_1"].lane_key == ("road_C", 0)


def test_min_green_ignores_normal_phase_change_but_emergency_bypasses_it() -> None:
    """Block normal phase changes before min_green but allow emergencies.

    Args: None.
    Returns: None.
    Raises: AssertionError if min_green is not applied consistently.
    Requires (pre): The normal phase has elapsed zero seconds.
    Ensures (post): Normal change is logged false; emergency change is accepted.
    """
    normal = _simulator(min_green=5.0)
    ignored = normal.apply([_request(0, "next_phase", "int_2")])
    assert [event.applied for event in ignored] == [False]
    assert normal.telemetry("int_2").phase_id == 0

    eligible = _simulator(min_green=5.0)
    for _ in range(5):
        eligible.next_step()
    accepted = eligible.apply(
        [_request(0, "next_phase", "int_2", step=5)]
    )
    assert [event.applied for event in accepted] == [True]
    assert eligible.telemetry("int_2").phase_id == 1

    emergency = _simulator(
        [_flow(["road_A", "road_B"], emergency=True)],
        min_green=5.0,
    )
    applied = emergency.apply(
        [_request(5, "set_phase", "int_2", "EMERGENCY_GREEN")]
    )
    assert [event.applied for event in applied] == [True]
    assert emergency.telemetry("int_2").phase_id == -1


def test_losing_and_ignored_actions_are_logged_as_not_applied() -> None:
    """Return one event per request and flag all losers and gate failures.

    Args: None.
    Returns: None.
    Raises: AssertionError if an ignored request is omitted or marked applied.
    Requires (pre): One phase request loses and another is blocked by min_green.
    Ensures (post): Every request has an event with the correct applied flag.
    """
    simulator = _simulator(min_green=5.0)
    events = simulator.apply(
        [
            _request(0, "next_phase", "int_2"),
            _request(1, "set_phase", "int_2", "EW_GREEN"),
            _request(2, "unsupported_action", "int_2"),
            _request(3, "extend_green", "int_2", 2.0),
            _request(4, "extend_green", "int_2", 3.0),
        ]
    )

    assert [event.applied for event in events] == [
        False,
        False,
        False,
        True,
        False,
    ]
    assert [event.rule_id for event in events] == ["r0", "r1", "r2", "r3", "r4"]


def test_next_phase_and_skip_phase_choose_the_expected_following_phase() -> None:
    """Advance one phase normally and skip one phase with skip_phase.

    Args: None.
    Returns: None.
    Raises: AssertionError if phase navigation selects the wrong phase.
    Requires (pre): The intersection has three ordered phases.
    Ensures (post): next_phase selects index 1 and skip_phase selects index 2.
    """
    next_simulator = _simulator()
    next_event = next_simulator.apply([_request(0, "next_phase", "int_2")])
    assert [event.applied for event in next_event] == [True]
    assert next_simulator.telemetry("int_2").phase_id == 1

    skip_simulator = _simulator()
    skip_event = skip_simulator.apply([_request(0, "skip_phase", "int_2")])
    assert [event.applied for event in skip_event] == [True]
    assert skip_simulator.telemetry("int_2").phase_id == 2


def test_set_cycle_scales_all_phase_durations_proportionally() -> None:
    """Scale each fixed phase duration to the requested total cycle time.

    Args: None.
    Returns: None.
    Raises: AssertionError if cycle scaling is not proportional.
    Requires (pre): Three phases each have a ten-second duration.
    Ensures (post): A 60-second cycle gives each phase twenty seconds.
    """
    simulator = _simulator()

    events = simulator.apply([_request(0, "set_cycle", "int_2", 60.0)])

    assert [event.applied for event in events] == [True]
    assert simulator._signals["int_2"].phase_durations == (20.0, 20.0, 20.0)


def test_emergency_opens_only_nearest_movement() -> None:
    """Serve only the nearest emergency movement at one intersection.

    Args: None.
    Returns: None.
    Raises: AssertionError if emergency routing opens extra links.
    Requires (pre): Emergency vehicles approach int_2 on two different roads.
    Ensures (post): Only the closest emergency vehicle's route opens.
    """
    simulator = _simulator(
        [
            _flow(["road_A", "road_B"], emergency=True, speed=0.0),
            _flow(["road_C", "road_D"], emergency=True, speed=0.0),
        ]
    )

    events = simulator.apply(
        [_request(0, "set_phase", "int_2", "EMERGENCY_GREEN")]
    )

    assert [event.applied for event in events] == [True]
    assert simulator._link_is_open("road_A", "road_B")
    assert not simulator._link_is_open("road_C", "road_B")
    assert not simulator._link_is_open("road_C", "road_D")
    assert simulator.telemetry("int_2").phase_id == -1
    assert simulator.telemetry("int_2").emergency_near is True


def test_emergency_opens_full_approach_to_prevent_turning_car_deadlock() -> None:
    """Open all links from the emergency approach road so queued turning cars clear.

    Args: None.
    Returns: None.
    Raises: AssertionError if another movement on the same approach stays blocked.
    Requires (pre): A turning car is ahead of a straight emergency vehicle on road_A.
    Ensures (post): Both movements on road_A open while opposing road_C stays closed.
    """
    roadnet = RoadNet(
        roads=(
            Road("road_A", "int_1", "int_2", (Lane("lane_A", 100.0, 10),)),
            Road("road_B", "int_2", "int_3", (Lane("lane_B", 100.0, 10),)),
            Road("road_D", "int_2", "int_4", (Lane("lane_D", 100.0, 10),)),
            Road("road_C", "int_4", "int_2", (Lane("lane_C", 100.0, 10),)),
        ),
        intersections=(
            Intersection("int_1", (), TrafficLight(())),
            Intersection("int_3", (), TrafficLight(())),
            Intersection("int_4", (), TrafficLight(())),
            Intersection(
                "int_2",
                (
                    RoadLink("road_A", "road_B", "go_straight"),
                    RoadLink("road_A", "road_D", "turn_left"),
                    RoadLink("road_C", "road_B", "turn_right"),
                ),
                TrafficLight(
                    (
                        {"name": "EW_GREEN", "time": 20, "availableRoadLinks": [0, 1]},
                        {"name": "NS_GREEN", "time": 20, "availableRoadLinks": [2]},
                    )
                ),
            ),
        ),
    )
    simulator = Simulator(
        roadnet,
        [
            _flow(["road_A", "road_D"], emergency=False, speed=10.0),
            {**_flow(["road_A", "road_B"], emergency=True, speed=10.0), "startTime": 1.0, "endTime": 1.0},
        ],
        {"interval": 1.0, "seed": 0, "emergency_radius": 100.0},
    )
    simulator.next_step()
    events = simulator.apply(
        [_request(0, "set_phase", "int_2", "EMERGENCY_GREEN", step=1)]
    )
    assert [event.applied for event in events] == [True]
    assert simulator._link_is_open("road_A", "road_B")
    assert simulator._link_is_open("road_A", "road_D")
    assert not simulator._link_is_open("road_C", "road_B")


def test_emergency_completion_resumes_the_saved_signal_phase() -> None:
    """Restore the normal phase and its frozen clock when the vehicle clears.

    Args: None.
    Returns: None.
    Raises: AssertionError if the emergency mode does not restore its phase.
    Requires (pre): A single emergency vehicle can clear its stop line in a step.
    Ensures (post): The phase clock freezes during emergency mode and resumes later.
    """
    simulator = _simulator(
        [_flow(["road_A", "road_B"], emergency=True, speed=10.0)]
    )
    simulator.set_tl_phase("int_2", 2)
    previous_phase_time = simulator.telemetry("int_2").phase_time
    simulator.apply([_request(0, "set_phase", "int_2", "EMERGENCY_GREEN")])

    simulator.next_step()

    record = simulator.telemetry("int_2")
    assert record.emergency_near is False
    assert record.phase_id == 2
    assert record.phase_time == pytest.approx(previous_phase_time)

    simulator.next_step()

    assert simulator.telemetry("int_2").phase_time == pytest.approx(
        previous_phase_time + 1.0
    )


def test_telemetry_reports_nearby_emergency_before_emergency_phase_is_requested() -> None:
    """Expose emergency proximity independently of the active signal phase.

    Args: None.
    Returns: None.
    Raises: AssertionError if telemetry omits a nearby emergency vehicle.
    Requires (pre): An emergency vehicle is within the configured stop-line radius.
    Ensures (post): emergency_near is true before EMERGENCY_GREEN is requested.
    """
    simulator = _simulator(
        [_flow(["road_A", "road_B"], emergency=True)],
        emergency_radius=2.0,
    )

    assert simulator.telemetry("int_2").emergency_near is True
    outside = _simulator(
        [_flow(["road_C", "road_D"], emergency=True)],
        emergency_radius=2.0,
    )
    assert outside.telemetry("int_2").emergency_near is False


def test_invalid_reroute_is_ignored_and_logged_false() -> None:
    """Ignore a reroute that would disconnect a future vehicle's route.

    Args: None.
    Returns: None.
    Raises: AssertionError if an invalid reroute mutates a flow route.
    Requires (pre): road_D cannot connect to road_B at int_2.
    Ensures (post): The event is false and the original route remains intact.
    """
    simulator = _simulator([_flow(["road_A", "road_B"])])

    events = simulator.apply([_request(0, "reroute", "road_A", "road_D")])

    assert [event.applied for event in events] == [False]
    assert simulator._flows[0].route == ("road_A", "road_B")


def test_average_travel_time_uses_completed_trips_and_exposes_unfinished_count() -> None:
    """Average completed travel time while reporting active vehicles separately.

    Args: None.
    Returns: None.
    Raises: AssertionError if lifecycle steps or aggregate values are incorrect.
    Requires (pre): One vehicle finishes in one second and another remains active.
    Ensures (post): Average is based only on the completed trip.
    """
    simulator = _simulator(
        [
            _flow(["road_A"], speed=10.0),
            _flow(["road_B"], speed=0.0),
        ]
    )

    assert simulator.get_average_travel_time() == 0.0
    assert simulator.get_unfinished_vehicle_count() == 2
    simulator.next_step()

    assert simulator.get_average_travel_time() == pytest.approx(1.0)
    assert simulator.get_unfinished_vehicle_count() == 1


def test_set_phase_and_set_tl_phase_clear_active_emergency_override() -> None:
    """Ensure explicit phase setters override an active EMERGENCY_GREEN state.

    Args: None.
    Returns: None.
    Raises: AssertionError if EMERGENCY_GREEN remains active after set_phase/set_tl_phase.
    Requires (pre): int_2 is currently in EMERGENCY_GREEN due to a nearby emergency vehicle.
    Ensures (post): Telemetry reports the explicitly selected phase with phase_time 0.0.
    """
    simulator = _simulator(
        [_flow(["road_A", "road_B"], emergency=True)],
        emergency_radius=10.0,
    )
    events = simulator.apply([_request(0, "set_phase", "int_2", "EMERGENCY_GREEN")])
    assert [event.applied for event in events] == [True]
    assert simulator.telemetry("int_2").phase_name == "EMERGENCY_GREEN"
    assert simulator.telemetry("int_2").phase_id == -1

    simulator.set_phase("int_2", "NS_GREEN")
    after_named = simulator.telemetry("int_2")
    assert after_named.phase_name == "NS_GREEN"
    assert after_named.phase_id == 0
    assert after_named.phase_time == 0.0

    simulator_2 = _simulator(
        [_flow(["road_A", "road_B"], emergency=True)],
        emergency_radius=10.0,
    )
    events_2 = simulator_2.apply([_request(0, "set_phase", "int_2", "EMERGENCY_GREEN")])
    assert [event.applied for event in events_2] == [True]
    assert simulator_2.telemetry("int_2").phase_id == -1

    simulator_2.set_tl_phase("int_2", 1)
    after_index = simulator_2.telemetry("int_2")
    assert after_index.phase_id == 1
    assert after_index.phase_name == "EW_GREEN"
    assert after_index.phase_time == 0.0
