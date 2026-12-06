"""Recursive depth-first routing over road-link graphs."""

from cityflow_lite.roadnet import RoadNet


class NoRouteError(Exception):
    """Raised when a destination road is unreachable from the start road."""


def route(roadnet: RoadNet, start_road: str, goal_road: str) -> tuple[str, ...]:
    """Find a route between two roads using recursive depth-first search.

    Base cases: return the current road when the goal is reached; return no
    route when the current road has no unvisited neighbors.
    Termination: every recursive call adds its current road to the visited set
    before exploring further. The set therefore strictly grows, and the road
    graph is finite.

    Args: roadnet: Valid road network to search.
    start_road: Identifier of the first road.
    goal_road: Identifier of the destination road.
    Returns: A tuple of road identifiers from start_road to goal_road.
    Raises: ValueError if either road identifier is unknown; NoRouteError if
        goal_road is unreachable.
    Requires (pre): roadnet satisfies its representation invariant.
    Ensures (post): The returned route starts and ends at the requested roads,
        and each consecutive pair is connected by a road link.
    """
    assert isinstance(roadnet, RoadNet) and roadnet._check_rep()
    assert isinstance(start_road, str) and isinstance(goal_road, str)
    roads = roadnet.get_roads()
    if start_road not in roads:
        raise ValueError(f"unknown start road: {start_road}")
    if goal_road not in roads:
        raise ValueError(f"unknown goal road: {goal_road}")

    adjacency: dict[str, list[str]] = {road_id: [] for road_id in roads}
    for intersection in roadnet.get_intersections().values():
        for road_link in intersection.get_road_links():
            adjacency[road_link.start_road].append(road_link.end_road)

    visited: set[str] = set()

    def search(current_road: str) -> tuple[str, ...] | None:
        """Search from current_road without revisiting roads.

        Args: current_road: Road at the current recursive step.
        Returns: A route suffix, or None if no unvisited path succeeds.
        Raises: None.
        Requires (pre): current_road is a known road not already visited.
        Ensures (post): Every searched road is added to visited.
        """
        assert current_road in adjacency and current_road not in visited
        visited.add(current_road)
        if current_road == goal_road:
            return (current_road,)

        for neighbor in adjacency[current_road]:
            if neighbor not in visited:
                suffix = search(neighbor)
                if suffix is not None:
                    return (current_road,) + suffix
        return None

    result = search(start_road)
    if result is None:
        assert roadnet._check_rep()
        raise NoRouteError(
            f"no route from {start_road!r} to {goal_road!r}"
        )

    assert result[0] == start_road and result[-1] == goal_road
    assert all(
        next_road in adjacency[current_road]
        for current_road, next_road in zip(result, result[1:])
    )
    assert roadnet._check_rep()
    return result
