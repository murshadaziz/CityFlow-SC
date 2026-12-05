"""Tests for immutable data-transfer objects."""

from collections.abc import Callable
from dataclasses import FrozenInstanceError

import pytest

from cityflow_lite.dto import ActionRequest, Event, EventLog, TelemetryRecord


def _record(**overrides: object) -> TelemetryRecord:
    """Create a valid telemetry record with selected fields overridden.

    Args: overrides: TelemetryRecord fields to replace.
    Returns: A telemetry record for tests.
    Raises: TypeError if overrides are invalid constructor arguments.
    Requires (pre): Each override is a TelemetryRecord field.
    Ensures (post): The record uses valid default values for other fields.
    """
    values: dict[str, object] = {
        "step": 0,
        "time_of_day": 0.0,
        "intersection_id": "int_1",
        "phase_id": 0,
        "phase_name": "NS_GREEN",
        "phase_time": 0.0,
        "lane_waiting": {"lane_1": 0},
        "road_vehicle_count": {"road_1": 0},
        "road_avg_speed": {"road_1": 0.0},
        "road_density": {"road_1": 0.0},
        "emergency_near": False,
    }
    values.update(overrides)
    return TelemetryRecord(**values)  # type: ignore[arg-type]


def test_telemetry_copies_maps_and_exposes_them_read_only() -> None:
    """Ensure map inputs are defensively copied and read-only.

    Args: None.
    Returns: None.
    Raises: AssertionError if input mutation changes the record.
    Requires (pre): TelemetryRecord supports the declared telemetry fields.
    Ensures (post): The record retains its original, immutable map contents.
    """
    lane_waiting = {"lane_1": 2}
    road_vehicle_count = {"road_1": 3}
    road_avg_speed = {"road_1": 4.0}
    road_density = {"road_1": 0.5}
    record = _record(
        lane_waiting=lane_waiting,
        road_vehicle_count=road_vehicle_count,
        road_avg_speed=road_avg_speed,
        road_density=road_density,
    )

    lane_waiting["lane_1"] = 9
    road_vehicle_count["road_1"] = 9
    road_avg_speed["road_1"] = 9.0
    road_density["road_1"] = 9.0

    assert record.lane_waiting["lane_1"] == 2
    assert record.road_vehicle_count["road_1"] == 3
    assert record.road_avg_speed["road_1"] == 4.0
    assert record.road_density["road_1"] == 0.5
    with pytest.raises(TypeError):
        record.lane_waiting["lane_1"] = 3
    with pytest.raises(TypeError):
        record.road_vehicle_count["road_1"] = 4
    with pytest.raises(TypeError):
        record.road_avg_speed["road_1"] = 5.0
    with pytest.raises(TypeError):
        record.road_density["road_1"] = 0.6
    with pytest.raises(FrozenInstanceError):
        record.step = 1  # type: ignore[misc]
    assert record.lane_waiting["lane_1"] == 2


def test_zero_values_are_valid_and_time_of_day_is_bounded() -> None:
    """Accept zero-valued fields and valid endpoints for time of day.

    Args: None.
    Returns: None.
    Raises: AssertionError if valid boundary values are rejected.
    Requires (pre): DTO constructors accept the documented fields.
    Ensures (post): Zero values and time_of_day below 24 are preserved.
    """
    record = _record(time_of_day=23.999)
    request = ActionRequest(0, "int_1", "r1", 0, "set_phase", ("NS_GREEN",))
    event = Event(0, "int_1", "r1", "set_phase", ("NS_GREEN",), False)
    log = EventLog(iter((event,)))

    assert record.step == 0
    assert record.phase_time == 0.0
    assert record.time_of_day == 23.999
    assert request.step == request.rule_index == 0
    assert log.events == (event,)


@pytest.mark.parametrize(
    "overrides",
    [
        {"step": -1},
        {"time_of_day": -0.1},
        {"time_of_day": 24.0},
        {"phase_id": -1},
        {"phase_time": -0.1},
        {"lane_waiting": {"lane_1": -1}},
        {"road_vehicle_count": {"road_1": -1}},
        {"road_avg_speed": {"road_1": -0.1}},
        {"road_density": {"road_1": -0.1}},
    ],
)
def test_telemetry_rejects_negative_values_and_invalid_time(
    overrides: dict[str, object],
) -> None:
    """Reject negative numeric values and time_of_day outside [0, 24).

    Args: overrides: Invalid TelemetryRecord fields.
    Returns: None.
    Raises: AssertionError if invalid data is accepted instead of ValueError.
    Requires (pre): Overrides describe an invalid telemetry field value.
    Ensures (post): Invalid telemetry construction raises ValueError.
    """
    with pytest.raises(ValueError):
        _record(**overrides)


@pytest.mark.parametrize(
    "factory",
    [
        lambda: ActionRequest(-1, "int_1", "r1", 0, "set_phase", ()),
        lambda: ActionRequest(0, "int_1", "r1", -1, "set_phase", ()),
        lambda: Event(-1, "int_1", "r1", "set_phase", (), False),
    ],
)
def test_action_and_event_reject_negative_indices(
    factory: Callable[[], object],
) -> None:
    """Reject negative step and rule index values.

    Args: factory: A constructor call containing an invalid negative value.
    Returns: None.
    Raises: AssertionError if invalid construction does not raise ValueError.
    Requires (pre): The factory constructs an ActionRequest or Event.
    Ensures (post): Invalid numeric values are rejected with ValueError.
    """
    with pytest.raises(ValueError):
        factory()


def test_mutable_argument_lists_are_copied_to_tuples() -> None:
    """Convert mutable args and event collections to immutable tuples.

    Args: None.
    Returns: None.
    Raises: AssertionError if source list mutation changes a DTO.
    Requires (pre): DTO constructors accept iterable args and events.
    Ensures (post): DTOs store tuple snapshots independent of source lists.
    """
    args = ["NS_GREEN"]
    request = ActionRequest(0, "int_1", "r1", 0, "set_phase", args)  # type: ignore[arg-type]
    event = Event(0, "int_1", "r1", "set_phase", args, False)  # type: ignore[arg-type]
    events = [event]
    log = EventLog(events)

    args.append("EW_GREEN")
    events.clear()

    assert request.args == ("NS_GREEN",)
    assert event.args == ("NS_GREEN",)
    assert log.events == (event,)
