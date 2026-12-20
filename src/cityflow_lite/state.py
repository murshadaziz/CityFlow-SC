"""Thread-safe lockstep shared state connecting simulator and agent workers."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
import threading
import time

from cityflow_lite.dto import ActionRequest, TelemetryRecord


def _is_nonnegative_int(value: object) -> bool:
    """Return whether value is a non-negative int and not a bool."""
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


class SharedState:
    """Monitor coordinating lockstep execution between simulator and workers.

    AF: Represents the latest published telemetry snapshot, queued action
        requests per step, completion reports per step, and shutdown state.
    RI: One Lock backs one Condition; intersection_ids is non-empty; telemetry
        matches _current_step; requests and reported sets reference only known
        intersections and non-negative steps.
    """

    def __init__(self, intersection_ids: Iterable[str]) -> None:
        """Create lockstep shared state for the given intersection identifiers.

        Args: intersection_ids: Non-empty iterable of unique intersection ids.
        Returns: None.
        Raises: ValueError if intersection_ids is empty or contains invalid ids.
        Requires (pre): intersection_ids is an iterable of non-empty strings.
        Ensures (post): State starts with no published step and self._check_rep() holds.
        """
        try:
            ids = tuple(intersection_ids)
        except TypeError as error:
            raise ValueError("intersection_ids must be iterable") from error
        if not ids or any(not isinstance(item, str) or not item for item in ids):
            raise ValueError("intersection_ids must be non-empty strings")
        self._intersection_ids: frozenset[str] = frozenset(ids)
        self._lock = threading.Lock()
        self._condition = threading.Condition(self._lock)
        self._current_step: int | None = None
        self._telemetry: dict[str, TelemetryRecord] = {}
        self._requests: dict[int, list[ActionRequest]] = {}
        self._reported: dict[int, set[str]] = {}
        self._contiguous_completed: int = -1
        self._closed = False
        with self._lock:
            assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether the shared-state representation invariant holds.

        Caller must hold self._lock.
        """
        if not self._intersection_ids or any(
            not isinstance(item, str) or not item for item in self._intersection_ids
        ):
            return False
        if not isinstance(self._closed, bool):
            return False
        if self._current_step is None:
            if self._telemetry:
                return False
        else:
            if not _is_nonnegative_int(self._current_step):
                return False
            if any(
                key not in self._intersection_ids
                or not isinstance(record, TelemetryRecord)
                or record.step != self._current_step
                or record.intersection_id != key
                for key, record in self._telemetry.items()
            ):
                return False
        for step, requests in self._requests.items():
            if not _is_nonnegative_int(step) or not isinstance(requests, list):
                return False
            if any(
                not isinstance(req, ActionRequest)
                or req.step != step
                or req.intersection_id not in self._intersection_ids
                for req in requests
            ):
                return False
        if (
            isinstance(self._contiguous_completed, bool)
            or not isinstance(self._contiguous_completed, int)
            or self._contiguous_completed < -1
        ):
            return False
        for step, reporters in self._reported.items():
            if (
                not _is_nonnegative_int(step)
                or step <= self._contiguous_completed
                or not isinstance(reporters, set)
            ):
                return False
            if not reporters.issubset(self._intersection_ids):
                return False
        return True

    def publish_telemetry(
        self, step: int, records: Mapping[str, TelemetryRecord]
    ) -> None:
        """Publish immutable telemetry snapshots for all intersections at step.

        Args: step: Strictly increasing non-negative simulation step index.
        records: Mapping from every intersection id to its TelemetryRecord.
        Returns: None.
        Raises: ValueError for invalid step or incomplete/mismatched records;
            AssertionError if the representation invariant fails.
        Requires (pre): Called by the simulator thread in strictly increasing step order.
        Ensures (post): Waiting workers are notified of the new telemetry snapshot.
        """
        if not _is_nonnegative_int(step):
            raise ValueError("step must be a non-negative integer")
        if not isinstance(records, Mapping):
            raise ValueError("records must be a mapping")
        copied = dict(records)
        if set(copied) != self._intersection_ids:
            raise ValueError("records must contain exactly all intersection ids")
        for intersection_id, record in copied.items():
            if (
                not isinstance(record, TelemetryRecord)
                or not record._check_rep()
                or record.step != step
                or record.intersection_id != intersection_id
            ):
                raise ValueError(
                    f"invalid telemetry record for {intersection_id!r} at step {step}"
                )

        with self._condition:
            assert self._check_rep()
            if self._current_step is not None and step <= self._current_step:
                raise ValueError(
                    f"step {step} must be greater than current step {self._current_step}"
                )
            self._current_step = step
            self._telemetry = copied
            while (
                self._contiguous_completed + 1 < step
                and self._intersection_ids.issubset(
                    self._reported.get(self._contiguous_completed + 1, ())
                )
            ):
                self._contiguous_completed += 1
                self._reported.pop(self._contiguous_completed, None)
            self._requests.setdefault(step, [])
            self._reported.setdefault(step, set())
            assert all(
                prior_step > self._contiguous_completed
                for prior_step in self._reported
            )
            self._condition.notify_all()
            assert self._check_rep()

    def get_telemetry(self, intersection_id: str) -> TelemetryRecord | None:
        """Return the latest published immutable telemetry for one intersection.

        Args: intersection_id: Target intersection identifier.
        Returns: Latest TelemetryRecord or None before the first publish.
        Raises: ValueError if intersection_id is unknown; AssertionError on RI failure.
        Requires (pre): intersection_id is registered in this SharedState.
        Ensures (post): Internal state is unchanged.
        """
        if intersection_id not in self._intersection_ids:
            raise ValueError(f"unknown intersection id: {intersection_id!r}")
        with self._lock:
            assert self._check_rep()
            result = self._telemetry.get(intersection_id)
            assert self._check_rep()
            return result

    def wait_for_telemetry(
        self,
        intersection_id: str,
        last_step: int,
        stop_event: threading.Event,
        poll_interval: float = 0.05,
    ) -> tuple[int, TelemetryRecord] | None:
        """Block until telemetry newer than last_step is published or stopped.

        Args: intersection_id: Worker's intersection identifier.
        last_step: Last step processed by the worker (-1 before first step).
        stop_event: Event signaled to request clean worker shutdown.
        poll_interval: Max sleep interval between stop_event checks (seconds).
        Returns: Tuple (step, TelemetryRecord), or None if stopped or closed.
        Raises: ValueError for unknown intersection_id or non-positive poll_interval;
            AssertionError on RI failure.
        Requires (pre): intersection_id is registered; stop_event is a threading.Event.
        Ensures (post): Returns an immutable record strictly newer than last_step,
            or None on shutdown.
        """
        if intersection_id not in self._intersection_ids:
            raise ValueError(f"unknown intersection id: {intersection_id!r}")
        assert isinstance(stop_event, threading.Event)
        if not isinstance(poll_interval, (int, float)) or poll_interval <= 0:
            raise ValueError("poll_interval must be positive")

        with self._condition:
            assert self._check_rep()
            while True:
                if stop_event.is_set() or self._closed:
                    assert self._check_rep()
                    return None
                if (
                    self._current_step is not None
                    and self._current_step > last_step
                    and intersection_id in self._telemetry
                ):
                    result = (self._current_step, self._telemetry[intersection_id])
                    assert self._check_rep()
                    return result
                self._condition.wait(timeout=poll_interval)

    def push_requests(self, step: int, requests: Iterable[ActionRequest]) -> None:
        """Append action requests tagged with step to the shared queue.

        Args: step: Simulation step that produced these requests.
        requests: Iterable of ActionRequest instances tagged with step.
        Returns: None.
        Raises: ValueError for invalid step or mismatched/unknown requests;
            AssertionError on RI failure.
        Requires (pre): Every request targets a known intersection and matches step.
        Ensures (post): Requests are stored atomically under the shared lock.
        """
        if not _is_nonnegative_int(step):
            raise ValueError("step must be a non-negative integer")
        try:
            copied = list(requests)
        except TypeError as error:
            raise ValueError("requests must be iterable") from error
        for req in copied:
            if (
                not isinstance(req, ActionRequest)
                or not req._check_rep()
                or req.step != step
                or req.intersection_id not in self._intersection_ids
            ):
                raise ValueError(f"invalid ActionRequest for step {step}")

        with self._lock:
            assert self._check_rep()
            self._requests.setdefault(step, []).extend(copied)
            assert self._check_rep()

    def take_requests(self, step: int) -> tuple[ActionRequest, ...]:
        """Atomically remove and return all requests for step in deterministic order.

        Args: step: Non-negative simulation step index.
        Returns: Deterministically ordered immutable tuple of ActionRequest items.
        Raises: ValueError if step is invalid; AssertionError on RI failure.
        Requires (pre): step is a non-negative integer.
        Ensures (post): Subsequent calls for the same step return an empty tuple.
        """
        if not _is_nonnegative_int(step):
            raise ValueError("step must be a non-negative integer")
        with self._lock:
            assert self._check_rep()
            raw = self._requests.pop(step, [])
            ordered = tuple(
                sorted(
                    raw,
                    key=lambda req: (
                        req.intersection_id,
                        req.rule_index,
                        req.rule_id,
                        req.name,
                        tuple(str(arg) for arg in req.args),
                    ),
                )
            )
            assert self._check_rep()
            return ordered

    def mark_done(self, step: int, intersection_id: str) -> None:
        """Record that one intersection worker finished processing step.

        Args: step: Non-negative simulation step index.
        intersection_id: Worker's intersection identifier.
        Returns: None.
        Raises: ValueError for invalid step or unknown intersection_id;
            AssertionError on RI failure.
        Requires (pre): intersection_id is registered in this SharedState.
        Ensures (post): Waiters on wait_for_step are notified.
        """
        if not _is_nonnegative_int(step):
            raise ValueError("step must be a non-negative integer")
        if intersection_id not in self._intersection_ids:
            raise ValueError(f"unknown intersection id: {intersection_id!r}")
        with self._condition:
            assert self._check_rep()
            if step > self._contiguous_completed:
                self._reported.setdefault(step, set()).add(intersection_id)
                self._condition.notify_all()
            assert self._check_rep()

    def wait_for_step(self, step: int, timeout: float | None = None) -> bool:
        """Wait until every registered intersection worker reports step done.

        Args: step: Non-negative simulation step index.
        timeout: Optional maximum wait time in seconds.
        Returns: True if all workers reported step; False on timeout or close().
        Raises: ValueError if step is invalid or timeout is negative;
            AssertionError on RI failure.
        Requires (pre): step is a non-negative integer.
        Ensures (post): Internal state is valid when returning.
        """
        if not _is_nonnegative_int(step):
            raise ValueError("step must be a non-negative integer")
        if timeout is not None and (
            isinstance(timeout, bool)
            or not isinstance(timeout, (int, float))
            or timeout < 0
        ):
            raise ValueError("timeout must be a non-negative number or None")
        deadline = None if timeout is None else time.monotonic() + timeout

        with self._condition:
            assert self._check_rep()
            while (
                step > self._contiguous_completed
                and not self._intersection_ids.issubset(self._reported.get(step, ()))
            ):
                if self._closed:
                    assert self._check_rep()
                    return False
                if deadline is not None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        assert self._check_rep()
                        return False
                    self._condition.wait(timeout=remaining)
                else:
                    self._condition.wait()
            assert self._check_rep()
            return True

    def close(self) -> None:
        """Mark shared state closed and wake all threads blocked on its condition.

        Args: None.
        Returns: None.
        Raises: AssertionError on RI failure.
        Requires (pre): None.
        Ensures (post): Future waits return immediately indicating shutdown.
        """
        with self._condition:
            assert self._check_rep()
            self._closed = True
            self._condition.notify_all()
            assert self._check_rep()
