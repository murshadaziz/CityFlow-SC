"""Tests for vehicle invariants and the car-following speed model."""

import math

import pytest

from cityflow_lite.vehicle import Vehicle, next_speed


def _vehicle(**overrides: object) -> Vehicle:
    """Create a valid vehicle with selected fields overridden.

    Args: overrides: Vehicle fields to replace.
    Returns: A valid vehicle for tests.
    Raises: TypeError if overrides are invalid constructor arguments.
    Requires (pre): Each override is a Vehicle field.
    Ensures (post): The returned vehicle has valid default values otherwise.
    """
    values: dict[str, object] = {
        "id": "veh_1",
        "position": 0.0,
        "speed": 10.0,
        "max_speed": 20.0,
        "length": 4.0,
        "min_gap": 2.0,
        "headway": 1.0,
        "max_pos_acc": 2.0,
        "max_neg_acc": 4.0,
        "emergency": False,
        "spawn_time": 0.0,
        "finish_time": None,
    }
    values.update(overrides)
    return Vehicle(**values)  # type: ignore[arg-type]


def test_free_road_accelerates_within_limits() -> None:
    """Accelerate toward max_speed on a free road.

    Args: None.
    Returns: None.
    Raises: AssertionError if the speed exceeds its acceleration or speed limit.
    Requires (pre): The vehicle is below max_speed and has positive acceleration.
    Ensures (post): Speed increases by no more than max_pos_acc times dt.
    """
    vehicle = _vehicle()

    assert next_speed(vehicle, math.inf, 0.5) == 11.0
    assert next_speed(_vehicle(speed=19.5), math.inf, 1.0) == 20.0


def test_close_leader_triggers_limited_braking() -> None:
    """Brake by at most max_neg_acc times dt when the gap is unsafe.

    Args: None.
    Returns: None.
    Raises: AssertionError if the unsafe gap does not trigger bounded braking.
    Requires (pre): The leader gap is below min_gap plus headway times speed.
    Ensures (post): Speed decreases by the configured braking limit.
    """
    vehicle = _vehicle()

    assert next_speed(vehicle, 11.0, 0.5) == 8.0


def test_stopped_leader_cannot_be_overlapped() -> None:
    """Limit movement to the available bumper-to-bumper gap.

    Args: None.
    Returns: None.
    Raises: AssertionError if this vehicle would move through a stopped leader.
    Requires (pre): The leader is stopped and the available gap is 0.5 meters.
    Ensures (post): The resulting speed cannot traverse more than the gap in dt.
    """
    speed = next_speed(_vehicle(), 0.5, 1.0)

    assert speed == 0.5
    assert speed * 1.0 <= 0.5


def test_gap_equal_to_min_gap_does_not_trigger_braking() -> None:
    """Use the specified strict less-than threshold for braking.

    Args: None.
    Returns: None.
    Raises: AssertionError if equality is treated as an unsafe gap.
    Requires (pre): headway is zero and leader_gap equals min_gap.
    Ensures (post): The vehicle accelerates rather than brakes.
    """
    vehicle = _vehicle(headway=0.0)

    assert next_speed(vehicle, vehicle.min_gap, 0.1) == 10.2


def test_acceleration_is_limited_by_max_positive_acceleration() -> None:
    """Respect the maximum positive acceleration over dt.

    Args: None.
    Returns: None.
    Raises: AssertionError if acceleration exceeds the configured limit.
    Requires (pre): The gap is safe and speed is below max_speed.
    Ensures (post): Resulting acceleration is at most max_pos_acc.
    """
    vehicle = _vehicle(speed=0.0, max_pos_acc=1.5)

    assert next_speed(vehicle, math.inf, 0.2) == pytest.approx(0.3)


@pytest.mark.parametrize(
    ("leader_gap", "dt"),
    [(-0.1, 1.0), (1.0, 0.0), (1.0, -1.0), (math.nan, 1.0)],
)
def test_invalid_gap_or_time_step_raises_value_error(
    leader_gap: float, dt: float
) -> None:
    """Reject invalid gaps and non-positive or non-finite time steps.

    Args: leader_gap: Candidate bumper gap.
    dt: Candidate simulation interval.
    Returns: None.
    Raises: AssertionError if invalid model inputs are accepted.
    Requires (pre): At least one input violates the model's input constraints.
    Ensures (post): Invalid inputs raise ValueError.
    """
    with pytest.raises(ValueError):
        next_speed(_vehicle(), leader_gap, dt)
