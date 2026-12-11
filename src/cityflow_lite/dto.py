"""Immutable data-transfer objects used by the simulator and rule engine."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from types import MappingProxyType
from typing import TypeVar


_Value = TypeVar("_Value")


def _freeze_mapping(values: Mapping[str, _Value], field: str) -> Mapping[str, _Value]:
    """Return a read-only copy of a mapping.

    Args: values: Mapping to copy.
    field: Name of the DTO field being validated.
    Returns: A read-only mapping containing a shallow copy of values.
    Raises: ValueError if values is not a mapping with string keys.
    Requires (pre): values is the input for a DTO mapping field.
    Ensures (post): The returned mapping cannot be mutated.
    """
    if not isinstance(values, Mapping):
        raise ValueError(f"{field} must be a mapping")
    copied = dict(values)
    if any(not isinstance(key, str) for key in copied):
        raise ValueError(f"{field} keys must be strings")
    return MappingProxyType(copied)


def _is_nonnegative_int(value: object) -> bool:
    """Return whether value is a non-negative integer and not a bool.

    Args: value: Value to inspect.
    Returns: Whether value is a non-negative integer.
    Raises: None.
    Requires (pre): None.
    Ensures (post): The result is true only for non-negative integers.
    """
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def _require_nonnegative_int(value: object, field: str) -> None:
    """Require a non-negative integer DTO value.

    Args: value: Value to validate.
    field: Name of the value being validated.
    Returns: None.
    Raises: ValueError if value is not a non-negative integer.
    Requires (pre): value is a DTO field value.
    Ensures (post): A return confirms value is a non-negative integer.
    """
    if not _is_nonnegative_int(value):
        raise ValueError(f"{field} must be a non-negative integer")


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


def _require_nonnegative_number(value: object, field: str) -> None:
    """Require a finite, non-negative numeric DTO value.

    Args: value: Value to validate.
    field: Name of the value being validated.
    Returns: None.
    Raises: ValueError if value is not finite and non-negative.
    Requires (pre): value is a DTO field value.
    Ensures (post): A return confirms value is finite and non-negative.
    """
    if not _is_nonnegative_number(value):
        raise ValueError(f"{field} must be a finite, non-negative number")


@dataclass(frozen=True)
class TelemetryRecord:
    """Immutable snapshot of network telemetry for one intersection.

    AF: Represents the values of one telemetry sample.
    RI: Count and metric maps are read-only copies; numeric values are valid;
        phase_id -1 is reserved for an active emergency phase.
    Args: The telemetry fields listed in the dataclass signature.
    Returns: A frozen telemetry snapshot.
    Raises: ValueError for invalid values or an emergency phase without proximity.
    Requires (pre): Mapping fields contain string keys and numeric values.
    Ensures (post): Mapping inputs are copied and exposed read-only.
    """

    step: int
    time_of_day: float
    intersection_id: str
    phase_id: int
    phase_name: str
    phase_time: float
    lane_waiting: Mapping[str, int]
    road_vehicle_count: Mapping[str, int]
    road_avg_speed: Mapping[str, float]
    road_density: Mapping[str, float]
    emergency_near: bool

    def __post_init__(self) -> None:
        """Copy mutable maps and enforce telemetry value constraints.

        Args: None.
        Returns: None.
        Raises: ValueError if a numeric field or map value is invalid.
        Requires (pre): The DTO fields are supplied.
        Ensures (post): Maps are read-only copies and all numeric values are valid.
        """
        object.__setattr__(
            self, "lane_waiting", _freeze_mapping(self.lane_waiting, "lane_waiting")
        )
        object.__setattr__(
            self,
            "road_vehicle_count",
            _freeze_mapping(self.road_vehicle_count, "road_vehicle_count"),
        )
        object.__setattr__(
            self,
            "road_avg_speed",
            _freeze_mapping(self.road_avg_speed, "road_avg_speed"),
        )
        object.__setattr__(
            self, "road_density", _freeze_mapping(self.road_density, "road_density")
        )
        _require_nonnegative_int(self.step, "step")
        _require_nonnegative_number(self.time_of_day, "time_of_day")
        if self.time_of_day >= 24:
            raise ValueError("time_of_day must be in [0, 24)")
        if not isinstance(self.emergency_near, bool):
            raise ValueError("emergency_near must be a boolean")
        if (
            isinstance(self.phase_id, bool)
            or not isinstance(self.phase_id, int)
            or self.phase_id < -1
            or (self.phase_id == -1 and not self.emergency_near)
        ):
            raise ValueError("phase_id must be non-negative or -1 for an emergency")
        _require_nonnegative_number(self.phase_time, "phase_time")

        for field in ("lane_waiting", "road_vehicle_count"):
            for value in getattr(self, field).values():
                _require_nonnegative_int(value, field)
        for field in ("road_avg_speed", "road_density"):
            for value in getattr(self, field).values():
                _require_nonnegative_number(value, field)
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether all telemetry fields satisfy the representation invariant."""
        return all(
            isinstance(value, MappingProxyType)
            for value in (
                self.lane_waiting,
                self.road_vehicle_count,
                self.road_avg_speed,
                self.road_density,
            )
        ) and (
            _is_nonnegative_int(self.step)
            and _is_nonnegative_number(self.time_of_day)
            and self.time_of_day < 24
            and isinstance(self.phase_id, int)
            and not isinstance(self.phase_id, bool)
            and self.phase_id >= -1
            and (self.phase_id != -1 or self.emergency_near)
            and _is_nonnegative_number(self.phase_time)
            and isinstance(self.emergency_near, bool)
            and all(
                isinstance(key, str) and _is_nonnegative_int(value)
                for field in (self.lane_waiting, self.road_vehicle_count)
                for key, value in field.items()
            )
            and all(
                isinstance(key, str) and _is_nonnegative_number(value)
                for field in (self.road_avg_speed, self.road_density)
                for key, value in field.items()
            )
        )


@dataclass(frozen=True)
class ActionRequest:
    """Immutable request for a rule-produced simulator action.

    AF: Represents one proposed action, including its rule ordering metadata.
    RI: Step and rule_index are non-negative; args is a tuple.
    Args: The fields listed in the dataclass signature.
    Returns: A frozen action request.
    Raises: ValueError if step or rule_index is negative or invalid.
    Requires (pre): args is a tuple or list of action arguments.
    Ensures (post): args is stored as a tuple.
    """

    step: int
    intersection_id: str
    rule_id: str
    rule_index: int
    name: str
    args: tuple

    def __post_init__(self) -> None:
        """Copy args to a tuple and validate numeric fields.

        Args: None.
        Returns: None.
        Raises: ValueError if step or rule_index is invalid.
        Requires (pre): All action request fields are supplied.
        Ensures (post): args is a tuple and numeric values are non-negative.
        """
        object.__setattr__(self, "args", tuple(self.args))
        _require_nonnegative_int(self.step, "step")
        _require_nonnegative_int(self.rule_index, "rule_index")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether args is stored as a tuple."""
        return (
            isinstance(self.args, tuple)
            and _is_nonnegative_int(self.step)
            and _is_nonnegative_int(self.rule_index)
        )


@dataclass(frozen=True)
class Event:
    """Immutable result of resolving one action request.

    AF: Represents the outcome of an action request.
    RI: Step is non-negative; args is a tuple.
    Args: The fields listed in the dataclass signature.
    Returns: A frozen action event.
    Raises: ValueError if step is negative or invalid.
    Requires (pre): args is a tuple or list of action arguments.
    Ensures (post): args is stored as a tuple.
    """

    step: int
    intersection_id: str
    rule_id: str
    action_name: str
    args: tuple
    applied: bool

    def __post_init__(self) -> None:
        """Copy args to a tuple and validate the event step.

        Args: None.
        Returns: None.
        Raises: ValueError if step is invalid.
        Requires (pre): All event fields are supplied.
        Ensures (post): args is a tuple and step is non-negative.
        """
        object.__setattr__(self, "args", tuple(self.args))
        _require_nonnegative_int(self.step, "step")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether args is stored as a tuple."""
        return isinstance(self.args, tuple) and _is_nonnegative_int(self.step)


@dataclass(frozen=True)
class EventLog:
    """Immutable ordered collection of action events.

    AF: Represents the ordered event history from one run.
    RI: events is a tuple containing only Event instances.
    Args: An iterable of events.
    Returns: A frozen event log.
    Raises: ValueError if events contains a non-Event value.
    Requires (pre): events is iterable.
    Ensures (post): The input iterable is consumed into an immutable tuple.
    """

    events: tuple[Event, ...]

    def __post_init__(self) -> None:
        """Copy the input event iterable into a tuple.

        Args: None.
        Returns: None.
        Raises: ValueError if an item is not an Event.
        Requires (pre): events is iterable.
        Ensures (post): events is an immutable tuple of Event objects.
        """
        try:
            events = tuple(self.events)
        except TypeError as error:
            raise ValueError("events must be iterable") from error
        if any(not isinstance(event, Event) for event in events):
            raise ValueError("events must contain only Event instances")
        object.__setattr__(self, "events", events)
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether events is a tuple of Event instances."""
        return isinstance(self.events, tuple) and all(
            isinstance(event, Event) for event in self.events
        )
