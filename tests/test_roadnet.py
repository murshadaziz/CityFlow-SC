"""Tests for road-network ADTs and their representation invariants."""

from collections.abc import Callable, Mapping

import pytest

from cityflow_lite.roadnet import (
    Intersection,
    Lane,
    Road,
    RoadLink,
    RoadNet,
    TrafficLight,
)


def _network() -> RoadNet:
    """Build a minimal valid two-intersection road network.

    Args: None.
    Returns: A valid road network.
    Raises: AssertionError if the fixture violates a representation invariant.
    Requires (pre): None.
    Ensures (post): The network has connected roads and valid phase indices.
    """
    lane_1 = Lane("lane_1", 100.0, 3, ["vehicle_1"])
    lane_2 = Lane("lane_2", 100.0, 3)
    road_1 = Road("road_1", "int_1", "int_2", [lane_1])
    road_2 = Road("road_2", "int_2", "int_1", [lane_2])
    link_1 = RoadLink("road_1", "road_2", "go_straight")
    link_2 = RoadLink("road_2", "road_1", "turn_left")
    light_1 = TrafficLight(
        [{"time": 10.0, "availableRoadLinks": [0], "name": "NS_GREEN"}]
    )
    light_2 = TrafficLight(
        [{"time": 10.0, "availableRoadLinks": [0], "name": "EW_GREEN"}]
    )
    intersection_1 = Intersection("int_1", [link_1], light_1)
    intersection_2 = Intersection("int_2", [link_2], light_2)
    return RoadNet([road_1, road_2], [intersection_1, intersection_2])


def test_valid_network_exposes_expected_immutable_values() -> None:
    """Construct and inspect a valid road network.

    Args: None.
    Returns: None.
    Raises: AssertionError if valid network fields are not preserved.
    Requires (pre): The road-network ADTs are available.
    Ensures (post): Valid roads, lanes, links, phases, and intersections are retained.
    """
    network = _network()

    assert network.get_road("road_1").get_lanes()[0].get_lane_id() == "lane_1"
    assert network.get_intersection("int_1").get_road_links()[0].get_direction() == (
        "go_straight"
    )
    assert network.get_intersection("int_1").get_traffic_light().get_lightphases()[0][
        "availableRoadLinks"
    ] == (0,)


@pytest.mark.parametrize(
    "build_invalid",
    [
        lambda: Lane("lane_1", -1.0, 1),
        lambda: Lane("lane_1", 1.0, -1),
        lambda: Lane("lane_1", 1.0, 0, ["vehicle_1"]),
        lambda: TrafficLight([{"time": 0.0, "availableRoadLinks": []}]),
        lambda: Intersection(
            "int_1",
            [RoadLink("road_1", "road_2", "go_straight")],
            TrafficLight([{"time": 1.0, "availableRoadLinks": [1]}]),
        ),
        lambda: RoadNet(
            [Road("road_1", "int_1", "int_2")],
            [
                Intersection(
                    "int_1",
                    [RoadLink("missing", "road_1", "go_straight")],
                    TrafficLight([{"time": 1.0, "availableRoadLinks": [0]}]),
                ),
                Intersection("int_2", [], TrafficLight([])),
            ],
        ),
    ],
)
def test_invalid_representation_raises_assertion_error(
    build_invalid: Callable[[], object],
) -> None:
    """Reject networks that violate a road-network representation invariant.

    Args: build_invalid: A callable that attempts to build an invalid ADT.
    Returns: None.
    Raises: AssertionError if an invalid representation is accepted.
    Requires (pre): build_invalid creates an invalid ADT.
    Ensures (post): Construction raises AssertionError.
    """
    with pytest.raises(AssertionError):
        build_invalid()


def test_getters_do_not_expose_mutable_representation() -> None:
    """Ensure every collection getter returns immutable snapshots or ADTs.

    Args: None.
    Returns: None.
    Raises: AssertionError if mutating returned data changes the network.
    Requires (pre): The network getter methods return immutable values.
    Ensures (post): Mutations through source data or getters cannot alter the network.
    """
    vehicles = ["vehicle_1"]
    lane = Lane("lane_1", 100.0, 3, vehicles)
    lanes = [lane]
    road = Road("road_1", "int_1", "int_2", lanes)
    road_links = [RoadLink("road_1", "road_2", "go_straight")]
    phase = {"time": 10.0, "availableRoadLinks": [0], "name": "NS_GREEN"}
    phases = [phase]
    traffic_light = TrafficLight(phases)
    intersection = Intersection("int_1", road_links, traffic_light)
    roadnet = RoadNet(
        [road, Road("road_2", "int_2", "int_1")],
        [
            intersection,
            Intersection("int_2", [], TrafficLight([])),
        ],
    )

    vehicles.append("vehicle_2")
    lanes.clear()
    road_links.clear()
    phase["availableRoadLinks"].append(1)
    phases.clear()

    assert lane.get_vehicles() == ("vehicle_1",)
    assert lane.get_lane_id() == "lane_1"
    assert lane.get_length() == 100.0
    assert lane.get_capacity() == 3
    assert road.get_road_id() == "road_1"
    assert road.get_endpoints() == ("int_1", "int_2")
    assert road.get_lanes() == (lane,)
    assert road_links == []
    assert RoadLink("road_1", "road_2", "go_straight").get_roads() == (
        "road_1",
        "road_2",
    )
    assert RoadLink("road_1", "road_2", "go_straight").get_direction() == (
        "go_straight"
    )
    assert traffic_light.get_lightphases()[0]["availableRoadLinks"] == (0,)
    assert intersection.get_intersection_id() == "int_1"
    assert intersection.get_road_links() == (
        RoadLink("road_1", "road_2", "go_straight"),
    )
    assert intersection.get_traffic_light() is traffic_light
    assert roadnet.get_road("road_1") is road
    assert roadnet.get_intersection("int_1") is intersection
    assert isinstance(roadnet.get_roads(), Mapping)
    assert isinstance(roadnet.get_intersections(), Mapping)

    with pytest.raises(AttributeError):
        lane.get_vehicles().append("vehicle_3")  # type: ignore[attr-defined]
    with pytest.raises(AttributeError):
        road.get_lanes().append(road)  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        traffic_light.get_lightphases()[0]["time"] = 20.0
    with pytest.raises(AttributeError):
        intersection.get_road_links().append(road_links)  # type: ignore[attr-defined]
    with pytest.raises(TypeError):
        roadnet.get_roads()["road_3"] = road
    with pytest.raises(TypeError):
        roadnet.get_intersections()["int_3"] = intersection


def test_roadnet_rejects_a_vehicle_in_two_lanes() -> None:
    """Reject a network that places one vehicle on multiple lanes.

    Args: None.
    Returns: None.
    Raises: AssertionError if duplicate vehicle placement is accepted.
    Requires (pre): Each lane can otherwise hold the declared vehicle.
    Ensures (post): RoadNet enforces network-wide vehicle uniqueness.
    """
    road_1 = Road("road_1", "int_1", "int_2", [Lane("lane_1", 10.0, 2, ["v1"])])
    road_2 = Road("road_2", "int_2", "int_1", [Lane("lane_2", 10.0, 2, ["v1"])])

    with pytest.raises(AssertionError):
        RoadNet(
            [road_1, road_2],
            [
                Intersection("int_1", [], TrafficLight([])),
                Intersection("int_2", [], TrafficLight([])),
            ],
        )


def test_unknown_road_lookup_raises_value_error() -> None:
    """Raise ValueError when a requested road identifier is unknown.

    Args: None.
    Returns: None.
    Raises: AssertionError if an unknown id does not raise ValueError.
    Requires (pre): The test network does not contain road_missing.
    Ensures (post): Unknown identifiers are reported as ValueError.
    """
    with pytest.raises(ValueError):
        _network().get_road("road_missing")
