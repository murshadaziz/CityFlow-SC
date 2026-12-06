"""Tests for recursive road-to-road routing."""

import pytest

from cityflow_lite.roadnet import Intersection, Road, RoadLink, RoadNet, TrafficLight
from cityflow_lite.routing import NoRouteError, route


def _network() -> RoadNet:
    """Build a directed graph with a direct route and a disconnected road.

    Args: None.
    Returns: A valid road network for routing tests.
    Raises: AssertionError if the fixture violates a network invariant.
    Requires (pre): None.
    Ensures (post): The graph has cycle A->B->C->A and an isolated road D.
    """
    roads = (
        Road("road_A", "int_1", "int_2"),
        Road("road_B", "int_2", "int_3"),
        Road("road_C", "int_3", "int_4"),
        Road("road_D", "int_4", "int_1"),
    )
    intersections = (
        Intersection(
            "int_1",
            [RoadLink("road_A", "road_B", "go_straight")],
            TrafficLight([{"time": 1.0, "availableRoadLinks": [0]}]),
        ),
        Intersection(
            "int_2",
            [RoadLink("road_B", "road_C", "go_straight")],
            TrafficLight([{"time": 1.0, "availableRoadLinks": [0]}]),
        ),
        Intersection(
            "int_3",
            [RoadLink("road_C", "road_A", "turn_left")],
            TrafficLight([{"time": 1.0, "availableRoadLinks": [0]}]),
        ),
        Intersection("int_4", [], TrafficLight([])),
    )
    return RoadNet(roads, intersections)


def test_route_when_start_is_goal() -> None:
    """Return a one-road route when start and goal are equal.

    Args: None.
    Returns: None.
    Raises: AssertionError if the route is not the single start road.
    Requires (pre): The start road exists in the network.
    Ensures (post): No other road is included in the route.
    """
    assert route(_network(), "road_A", "road_A") == ("road_A",)


def test_route_to_direct_neighbor() -> None:
    """Find a route along one road-link edge.

    Args: None.
    Returns: None.
    Raises: AssertionError if the direct route is not returned.
    Requires (pre): road_A links directly to road_B.
    Ensures (post): The route contains the start and goal roads in order.
    """
    assert route(_network(), "road_A", "road_B") == ("road_A", "road_B")


def test_route_across_multiple_hops() -> None:
    """Find a route requiring multiple recursive steps.

    Args: None.
    Returns: None.
    Raises: AssertionError if the multi-hop route is not returned.
    Requires (pre): road_A links through road_B to road_C.
    Ensures (post): Each consecutive pair in the route is a road-link edge.
    """
    assert route(_network(), "road_A", "road_C") == (
        "road_A",
        "road_B",
        "road_C",
    )


def test_unreachable_goal_raises_no_route_error() -> None:
    """Raise NoRouteError when no path reaches the goal.

    Args: None.
    Returns: None.
    Raises: AssertionError if an unreachable goal is not reported.
    Requires (pre): road_D is disconnected from road_A.
    Ensures (post): NoRouteError reports the missing route.
    """
    with pytest.raises(NoRouteError):
        route(_network(), "road_A", "road_D")


@pytest.mark.parametrize(
    ("start_road", "goal_road"),
    [("road_missing", "road_A"), ("road_A", "road_missing")],
)
def test_unknown_road_id_raises_value_error(
    start_road: str, goal_road: str
) -> None:
    """Reject an unknown start or goal road identifier.

    Args: start_road: Requested route start.
    goal_road: Requested route goal.
    Returns: None.
    Raises: AssertionError if an unknown id is not reported.
    Requires (pre): At least one requested id is not in the network.
    Ensures (post): ValueError identifies the invalid request.
    """
    with pytest.raises(ValueError):
        route(_network(), start_road, goal_road)
