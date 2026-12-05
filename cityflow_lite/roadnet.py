"""Immutable road-network ADTs with representation invariants."""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from math import isfinite
from types import MappingProxyType


_ROAD_LINK_DIRECTIONS = frozenset({"go_straight", "turn_left", "turn_right"})


def _is_nonnegative_int(value: object) -> bool:
    """Return whether value is a non-negative integer and not a bool.

    Args: value: Value to inspect.
    Returns: Whether value is a non-negative integer.
    Raises: None.
    Requires (pre): None.
    Ensures (post): The result is true only for non-negative integers.
    """
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _is_nonnegative_number(value: object) -> bool:
    """Return whether value is a finite, non-negative number.

    Args: value: Value to inspect.
    Returns: Whether value is finite and non-negative.
    Raises: None.
    Requires (pre): None.
    Ensures (post): The result is true only for finite, non-negative numbers.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return isfinite(value) and value >= 0


def _is_positive_number(value: object) -> bool:
    """Return whether value is a finite, positive number.

    Args: value: Value to inspect.
    Returns: Whether value is finite and positive.
    Raises: None.
    Requires (pre): None.
    Ensures (post): The result is true only for finite, positive numbers.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return isfinite(value) and value > 0


@dataclass(frozen=True, slots=True)
class Lane:
    """One lane and its vehicle occupancy.

    AF: Represents a lane with a fixed length, capacity, and vehicle sequence.
    RI: Length and capacity are non-negative; occupancy does not exceed capacity.
    Args: lane_id, length, capacity, and optional vehicle identifiers.
    Returns: A frozen lane.
    Raises: AssertionError if the lane representation invariant is violated.
    Requires (pre): vehicles is iterable.
    Ensures (post): Vehicles are stored as an immutable tuple.
    """

    lane_id: str
    length: float
    capacity: int
    vehicles: tuple[str, ...] = ()

    def __post_init__(self) -> None:
        """Copy vehicle identifiers and verify the lane invariant.

        Args: None.
        Returns: None.
        Raises: AssertionError if the lane representation invariant is violated.
        Requires (pre): The lane fields are supplied.
        Ensures (post): The lane is immutable and satisfies its RI.
        """
        object.__setattr__(self, "vehicles", tuple(self.vehicles))
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether the lane representation invariant holds."""
        return (
            isinstance(self.lane_id, str)
            and bool(self.lane_id)
            and _is_nonnegative_number(self.length)
            and _is_nonnegative_int(self.capacity)
            and isinstance(self.vehicles, tuple)
            and all(isinstance(vehicle, str) and vehicle for vehicle in self.vehicles)
            and len(self.vehicles) <= self.capacity
            and len(set(self.vehicles)) == len(self.vehicles)
        )

    def get_lane_id(self) -> str:
        """Return this lane's identifier.

        Args: None.
        Returns: The lane identifier.
        Raises: AssertionError if the lane representation invariant is violated.
        Requires (pre): The lane representation invariant holds.
        Ensures (post): The lane identifier is unchanged.
        """
        assert self._check_rep()
        result = self.lane_id
        assert self._check_rep()
        return result

    def get_length(self) -> float:
        """Return this lane's length.

        Args: None.
        Returns: The lane length.
        Raises: AssertionError if the lane representation invariant is violated.
        Requires (pre): The lane representation invariant holds.
        Ensures (post): The lane length is unchanged.
        """
        assert self._check_rep()
        result = self.length
        assert self._check_rep()
        return result

    def get_capacity(self) -> int:
        """Return this lane's vehicle capacity.

        Args: None.
        Returns: The lane capacity.
        Raises: AssertionError if the lane representation invariant is violated.
        Requires (pre): The lane representation invariant holds.
        Ensures (post): The lane capacity is unchanged.
        """
        assert self._check_rep()
        result = self.capacity
        assert self._check_rep()
        return result

    def get_vehicles(self) -> tuple[str, ...]:
        """Return the immutable vehicle identifiers on this lane.

        Args: None.
        Returns: A tuple of vehicle identifiers.
        Raises: AssertionError if the lane representation invariant is violated.
        Requires (pre): The lane representation invariant holds.
        Ensures (post): The returned tuple cannot expose mutable lane state.
        """
        assert self._check_rep()
        result = self.vehicles
        assert self._check_rep()
        return result


@dataclass(frozen=True, slots=True)
class Road:
    """A directed road between two intersections.

    AF: Represents one road and its ordered lanes.
    RI: The road and intersection identifiers are non-empty; lane ids are unique.
    Args: road_id, endpoint intersection ids, and optional lanes.
    Returns: A frozen road.
    Raises: AssertionError if the road representation invariant is violated.
    Requires (pre): lanes is iterable.
    Ensures (post): Lanes are stored as an immutable tuple.
    """

    road_id: str
    start_intersection: str
    end_intersection: str
    lanes: tuple[Lane, ...] = ()

    def __post_init__(self) -> None:
        """Copy lanes and verify the road invariant.

        Args: None.
        Returns: None.
        Raises: AssertionError if the road representation invariant is violated.
        Requires (pre): The road fields are supplied.
        Ensures (post): Lanes are immutable and the road satisfies its RI.
        """
        object.__setattr__(self, "lanes", tuple(self.lanes))
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether the road representation invariant holds."""
        return (
            isinstance(self.road_id, str)
            and bool(self.road_id)
            and isinstance(self.start_intersection, str)
            and bool(self.start_intersection)
            and isinstance(self.end_intersection, str)
            and bool(self.end_intersection)
            and isinstance(self.lanes, tuple)
            and all(isinstance(lane, Lane) and lane._check_rep() for lane in self.lanes)
            and len({lane.lane_id for lane in self.lanes}) == len(self.lanes)
        )

    def get_road_id(self) -> str:
        """Return this road's identifier.

        Args: None.
        Returns: The road identifier.
        Raises: AssertionError if the road representation invariant is violated.
        Requires (pre): The road representation invariant holds.
        Ensures (post): The road identifier is unchanged.
        """
        assert self._check_rep()
        result = self.road_id
        assert self._check_rep()
        return result

    def get_endpoints(self) -> tuple[str, str]:
        """Return the start and end intersection identifiers.

        Args: None.
        Returns: A pair of endpoint identifiers.
        Raises: AssertionError if the road representation invariant is violated.
        Requires (pre): The road representation invariant holds.
        Ensures (post): The returned tuple cannot expose mutable road state.
        """
        assert self._check_rep()
        result = (self.start_intersection, self.end_intersection)
        assert self._check_rep()
        return result

    def get_lanes(self) -> tuple[Lane, ...]:
        """Return the immutable lanes on this road.

        Args: None.
        Returns: A tuple of lanes.
        Raises: AssertionError if the road representation invariant is violated.
        Requires (pre): The road representation invariant holds.
        Ensures (post): The returned tuple cannot expose mutable road state.
        """
        assert self._check_rep()
        result = self.lanes
        assert self._check_rep()
        return result


@dataclass(frozen=True, slots=True)
class RoadLink:
    """A permitted movement from one road to another.

    AF: Represents a directed movement between two road identifiers.
    RI: Road identifiers are non-empty and direction is a supported movement.
    Args: start_road, end_road, and direction.
    Returns: A frozen road link.
    Raises: AssertionError if the road-link representation invariant is violated.
    Requires (pre): The road-link fields are supplied.
    Ensures (post): The road link is immutable.
    """

    start_road: str
    end_road: str
    direction: str

    def __post_init__(self) -> None:
        """Verify the road-link invariant.

        Args: None.
        Returns: None.
        Raises: AssertionError if the road-link representation invariant is violated.
        Requires (pre): The road-link fields are supplied.
        Ensures (post): The road link satisfies its RI.
        """
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether the road-link representation invariant holds."""
        return (
            isinstance(self.start_road, str)
            and bool(self.start_road)
            and isinstance(self.end_road, str)
            and bool(self.end_road)
            and isinstance(self.direction, str)
            and self.direction in _ROAD_LINK_DIRECTIONS
        )

    def get_roads(self) -> tuple[str, str]:
        """Return the start and end road identifiers.

        Args: None.
        Returns: A pair of road identifiers.
        Raises: AssertionError if the road-link representation invariant is violated.
        Requires (pre): The road-link representation invariant holds.
        Ensures (post): The returned tuple cannot expose mutable link state.
        """
        assert self._check_rep()
        result = (self.start_road, self.end_road)
        assert self._check_rep()
        return result

    def get_direction(self) -> str:
        """Return this road link's movement direction.

        Args: None.
        Returns: The movement direction.
        Raises: AssertionError if the road-link representation invariant is violated.
        Requires (pre): The road-link representation invariant holds.
        Ensures (post): The direction is unchanged.
        """
        assert self._check_rep()
        result = self.direction
        assert self._check_rep()
        return result


@dataclass(frozen=True, slots=True)
class TrafficLight:
    """An ordered sequence of light phases.

    AF: Represents the light phases and their permitted road-link indices.
    RI: Each phase has a positive duration and immutable non-negative indices.
    Args: An iterable of phase mappings with time and availableRoadLinks.
    Returns: A frozen traffic light.
    Raises: ValueError for malformed phase mappings; AssertionError for RI violations.
    Requires (pre): Each phase is a mapping with required phase fields.
    Ensures (post): Phases and availableRoadLinks are immutable copies.
    """

    lightphases: tuple[Mapping[str, object], ...]

    def __post_init__(self) -> None:
        """Copy phases and verify their invariants.

        Args: None.
        Returns: None.
        Raises: ValueError for malformed phases; AssertionError for RI violations.
        Requires (pre): lightphases is iterable.
        Ensures (post): Phases are read-only mappings containing immutable index tuples.
        """
        normalized: list[Mapping[str, object]] = []
        try:
            for phase in self.lightphases:
                if not isinstance(phase, Mapping):
                    raise ValueError("each light phase must be a mapping")
                values = dict(phase)
                time = values["time"]
                available = tuple(values["availableRoadLinks"])
                if set(values) - {"time", "availableRoadLinks", "name"}:
                    raise ValueError("light phase contains unknown fields")
                normalized_phase: dict[str, object] = {
                    "time": time,
                    "availableRoadLinks": available,
                }
                if "name" in values:
                    normalized_phase["name"] = values["name"]
                normalized.append(MappingProxyType(normalized_phase))
        except (KeyError, TypeError) as error:
            raise ValueError("light phase requires time and availableRoadLinks") from error
        object.__setattr__(self, "lightphases", tuple(normalized))
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether every light phase satisfies its representation invariant."""
        return isinstance(self.lightphases, tuple) and all(
            isinstance(phase, MappingProxyType)
            and _is_positive_number(phase.get("time"))
            and isinstance(phase.get("availableRoadLinks"), tuple)
            and all(
                _is_nonnegative_int(index)
                for index in phase.get("availableRoadLinks", ())
            )
            and ("name" not in phase or isinstance(phase.get("name"), str))
            for phase in self.lightphases
        )

    def get_lightphases(self) -> tuple[Mapping[str, object], ...]:
        """Return the immutable ordered light phases.

        Args: None.
        Returns: A tuple of read-only phase mappings.
        Raises: AssertionError if the traffic-light representation invariant is violated.
        Requires (pre): The traffic-light representation invariant holds.
        Ensures (post): The returned phases cannot expose mutable light state.
        """
        assert self._check_rep()
        result = self.lightphases
        assert self._check_rep()
        return result


@dataclass(frozen=True, slots=True)
class Intersection:
    """An intersection with road links and a traffic light.

    AF: Represents an intersection and its ordered movement and signal data.
    RI: Phase indices refer to existing road links; its components are immutable.
    Args: intersection_id, road_links, and traffic_light.
    Returns: A frozen intersection.
    Raises: AssertionError if the intersection representation invariant is violated.
    Requires (pre): road_links is iterable and traffic_light is a TrafficLight.
    Ensures (post): Road links are stored as an immutable tuple.
    """

    intersection_id: str
    road_links: tuple[RoadLink, ...]
    traffic_light: TrafficLight

    def __post_init__(self) -> None:
        """Copy road links and verify the intersection invariant.

        Args: None.
        Returns: None.
        Raises: AssertionError if the intersection representation invariant is violated.
        Requires (pre): The intersection fields are supplied.
        Ensures (post): Road links are immutable and phase indices are valid.
        """
        object.__setattr__(self, "road_links", tuple(self.road_links))
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether this intersection satisfies its representation invariant."""
        return (
            isinstance(self.intersection_id, str)
            and bool(self.intersection_id)
            and isinstance(self.road_links, tuple)
            and all(
                isinstance(link, RoadLink) and link._check_rep()
                for link in self.road_links
            )
            and isinstance(self.traffic_light, TrafficLight)
            and self.traffic_light._check_rep()
            and all(
                index < len(self.road_links)
                for phase in self.traffic_light.lightphases
                for index in phase["availableRoadLinks"]
            )
        )

    def get_intersection_id(self) -> str:
        """Return this intersection's identifier.

        Args: None.
        Returns: The intersection identifier.
        Raises: AssertionError if the intersection representation invariant is violated.
        Requires (pre): The intersection representation invariant holds.
        Ensures (post): The identifier is unchanged.
        """
        assert self._check_rep()
        result = self.intersection_id
        assert self._check_rep()
        return result

    def get_road_links(self) -> tuple[RoadLink, ...]:
        """Return this intersection's immutable road links.

        Args: None.
        Returns: A tuple of road links.
        Raises: AssertionError if the intersection representation invariant is violated.
        Requires (pre): The intersection representation invariant holds.
        Ensures (post): The returned tuple cannot expose mutable intersection state.
        """
        assert self._check_rep()
        result = self.road_links
        assert self._check_rep()
        return result

    def get_traffic_light(self) -> TrafficLight:
        """Return this intersection's immutable traffic light.

        Args: None.
        Returns: The intersection traffic light.
        Raises: AssertionError if the intersection representation invariant is violated.
        Requires (pre): The intersection representation invariant holds.
        Ensures (post): The returned traffic light cannot expose mutable state.
        """
        assert self._check_rep()
        result = self.traffic_light
        assert self._check_rep()
        return result


@dataclass(frozen=True, slots=True)
class RoadNet:
    """A connected collection of roads and intersections.

    AF: Represents the road network indexed by road and intersection identifiers.
    RI: References resolve, phase indices exist, and each vehicle occupies one lane.
    Args: Iterable collections of Road and Intersection objects.
    Returns: A frozen road network.
    Raises: AssertionError if network-wide representation invariants are violated.
    Requires (pre): Both arguments are iterable.
    Ensures (post): Inputs are copied into immutable tuples.
    """

    roads: tuple[Road, ...]
    intersections: tuple[Intersection, ...]

    def __post_init__(self) -> None:
        """Copy the network components and verify cross-reference invariants.

        Args: None.
        Returns: None.
        Raises: AssertionError if a network-wide invariant is violated.
        Requires (pre): roads and intersections are iterable.
        Ensures (post): Components are immutable and cross-references resolve.
        """
        object.__setattr__(self, "roads", tuple(self.roads))
        object.__setattr__(self, "intersections", tuple(self.intersections))
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether all road-network invariants hold."""
        if not (
            isinstance(self.roads, tuple)
            and isinstance(self.intersections, tuple)
            and all(isinstance(road, Road) and road._check_rep() for road in self.roads)
            and all(
                isinstance(intersection, Intersection) and intersection._check_rep()
                for intersection in self.intersections
            )
        ):
            return False
        road_ids = [road.road_id for road in self.roads]
        intersection_ids = [item.intersection_id for item in self.intersections]
        if len(set(road_ids)) != len(road_ids) or len(set(intersection_ids)) != len(
            intersection_ids
        ):
            return False
        road_id_set = set(road_ids)
        intersection_id_set = set(intersection_ids)
        if any(
            road.start_intersection not in intersection_id_set
            or road.end_intersection not in intersection_id_set
            for road in self.roads
        ):
            return False
        if any(
            link.start_road not in road_id_set or link.end_road not in road_id_set
            for intersection in self.intersections
            for link in intersection.road_links
        ):
            return False
        vehicle_ids = [
            vehicle
            for road in self.roads
            for lane in road.lanes
            for vehicle in lane.vehicles
        ]
        return len(set(vehicle_ids)) == len(vehicle_ids)

    def get_roads(self) -> Mapping[str, Road]:
        """Return roads indexed by identifier in a read-only mapping.

        Args: None.
        Returns: A mapping proxy of road identifiers to roads.
        Raises: AssertionError if the network representation invariant is violated.
        Requires (pre): The network representation invariant holds.
        Ensures (post): The mapping cannot expose mutable network state.
        """
        assert self._check_rep()
        result = MappingProxyType({road.road_id: road for road in self.roads})
        assert self._check_rep()
        return result

    def get_intersections(self) -> Mapping[str, Intersection]:
        """Return intersections indexed by identifier in a read-only mapping.

        Args: None.
        Returns: A mapping proxy of intersection identifiers to intersections.
        Raises: AssertionError if the network representation invariant is violated.
        Requires (pre): The network representation invariant holds.
        Ensures (post): The mapping cannot expose mutable network state.
        """
        assert self._check_rep()
        result = MappingProxyType(
            {item.intersection_id: item for item in self.intersections}
        )
        assert self._check_rep()
        return result

    def get_road(self, road_id: str) -> Road:
        """Return a road by identifier.

        Args: road_id: Identifier of the requested road.
        Returns: The requested road.
        Raises: ValueError if road_id is unknown; AssertionError if the network is invalid.
        Requires (pre): The network representation invariant holds.
        Ensures (post): The returned road is an immutable network member.
        """
        assert self._check_rep()
        for road in self.roads:
            if road.road_id == road_id:
                assert self._check_rep()
                return road
        assert self._check_rep()
        raise ValueError(f"unknown road id: {road_id}")

    def get_intersection(self, intersection_id: str) -> Intersection:
        """Return an intersection by identifier.

        Args: intersection_id: Identifier of the requested intersection.
        Returns: The requested intersection.
        Raises: ValueError if intersection_id is unknown; AssertionError if the network is invalid.
        Requires (pre): The network representation invariant holds.
        Ensures (post): The returned intersection is an immutable network member.
        """
        assert self._check_rep()
        for intersection in self.intersections:
            if intersection.intersection_id == intersection_id:
                assert self._check_rep()
                return intersection
        assert self._check_rep()
        raise ValueError(f"unknown intersection id: {intersection_id}")
