"""Vehicle ADT and safe car-following speed calculation."""

from dataclasses import dataclass
from math import isfinite, nextafter


def _is_finite_nonnegative(value: object) -> bool:
    """Return whether value is a finite, non-negative number.

    Args: value: Value to validate.
    Returns: Whether value is finite and non-negative.
    Raises: None.
    Requires (pre): None.
    Ensures (post): The result is true only for non-negative finite numbers.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return isfinite(value) and value >= 0


@dataclass(frozen=True, slots=True)
class Vehicle:
    """A vehicle's kinematic state and car-following parameters.

    AF: Represents one vehicle and its current state, limits, and lifecycle.
    RI: Numeric state is finite and non-negative; speed does not exceed max_speed;
        length is positive; finish_time is absent or not earlier than spawn_time.
    Args: id, position, speed, max_speed, length, min_gap, headway,
        max_pos_acc, max_neg_acc, emergency, spawn_time, and optional finish_time.
    Returns: A frozen vehicle value.
    Raises: AssertionError if the vehicle representation invariant is violated.
    Requires (pre): All supplied fields have the declared types.
    Ensures (post): The vehicle fields satisfy the representation invariant.
    """

    id: str
    position: float
    speed: float
    max_speed: float
    length: float
    min_gap: float
    headway: float
    max_pos_acc: float
    max_neg_acc: float
    emergency: bool
    spawn_time: float
    finish_time: float | None = None

    def __post_init__(self) -> None:
        """Check the vehicle representation invariant after initialization.

        Args: None.
        Returns: None.
        Raises: AssertionError if the vehicle representation invariant is violated.
        Requires (pre): All constructor fields have been initialized.
        Ensures (post): The vehicle is a valid immutable value.
        """
        assert self._check_rep()
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether the vehicle representation invariant holds."""
        return (
            isinstance(self.id, str)
            and bool(self.id)
            and all(
                _is_finite_nonnegative(value)
                for value in (
                    self.position,
                    self.speed,
                    self.max_speed,
                    self.min_gap,
                    self.headway,
                    self.max_pos_acc,
                    self.max_neg_acc,
                    self.spawn_time,
                )
            )
            and self.speed <= self.max_speed
            and _is_finite_nonnegative(self.length)
            and self.length > 0
            and isinstance(self.emergency, bool)
            and (
                self.finish_time is None
                or (
                    _is_finite_nonnegative(self.finish_time)
                    and self.finish_time >= self.spawn_time
                )
            )
        )


def next_speed(vehicle: Vehicle, leader_gap: float, dt: float) -> float:
    """Calculate the next speed with bounded acceleration and safe spacing.

    The leader_gap is bumper-to-bumper. The vehicle accelerates when the gap
    meets the desired headway and brakes when it is below that threshold. A
    final movement cap prevents this vehicle from traversing more than the
    available gap during dt, even if the configured braking limit cannot avoid
    a collision from the current state.

    Args: vehicle: Vehicle whose speed is being updated.
    leader_gap: Current bumper-to-bumper gap; positive infinity means no leader.
    dt: Positive finite time interval in seconds.
    Returns: A non-negative next speed no greater than max_speed.
    Raises: ValueError if leader_gap is negative or not numeric, or dt is not
        positive and finite.
    Requires (pre): vehicle satisfies its representation invariant.
    Ensures (post): Speed obeys the acceleration/braking limits unless the
        collision-avoidance movement cap is stricter, and does not overlap the
        leader during dt.
    """
    assert isinstance(vehicle, Vehicle) and vehicle._check_rep()
    if (
        isinstance(leader_gap, bool)
        or not isinstance(leader_gap, (int, float))
        or leader_gap < 0
        or (not isfinite(leader_gap) and leader_gap != float("inf"))
    ):
        raise ValueError("leader_gap must be non-negative and finite or infinity")
    if (
        isinstance(dt, bool)
        or not isinstance(dt, (int, float))
        or not isfinite(dt)
        or dt <= 0
    ):
        raise ValueError("dt must be a positive finite number")

    safe_gap = vehicle.min_gap + vehicle.headway * vehicle.speed
    if leader_gap < safe_gap:
        candidate = max(0.0, vehicle.speed - vehicle.max_neg_acc * dt)
    else:
        candidate = min(
            vehicle.max_speed, vehicle.speed + vehicle.max_pos_acc * dt
        )

    if leader_gap == float("inf"):
        result = candidate
    else:
        movement_limit = leader_gap / dt
        while movement_limit * dt > leader_gap:
            movement_limit = nextafter(movement_limit, 0.0)
        result = min(candidate, movement_limit)
    assert result >= 0
    assert result <= vehicle.max_speed
    assert result * dt <= leader_gap
    assert vehicle._check_rep()
    return result
