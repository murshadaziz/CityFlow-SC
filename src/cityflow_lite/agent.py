"""Concurrent intersection worker threads evaluating owned DSL rules."""

from __future__ import annotations

from collections.abc import Callable, Iterable
import logging
import threading

from cityflow_lite.dsl.ast_nodes import Action, Rule
from cityflow_lite.dsl.interpreter import DSLRuntimeError, evaluate
from cityflow_lite.dsl.policy import rule_owner
from cityflow_lite.dto import ActionRequest, TelemetryRecord
from cityflow_lite.roadnet import RoadNet
from cityflow_lite.state import SharedState


_LOGGER = logging.getLogger(__name__)


class IntersectionAgentWorker(threading.Thread):
    """Worker thread that evaluates only the DSL rules owned by one intersection.

    AF: Represents one autonomous sense-evaluate-propose loop attached to a
        single intersection and communicating solely via SharedState DTOs.
    RI: intersection_id is a known non-empty string; owned_rules is a tuple of
        valid Rules owned by intersection_id; shared_state and stop_event are
        valid synchronization objects; evaluator is callable.
    """

    def __init__(
        self,
        intersection_id: str,
        rules: Iterable[Rule],
        roadnet: RoadNet,
        shared_state: SharedState,
        stop_event: threading.Event,
        evaluator: Callable[[Rule, TelemetryRecord], Action | None] = evaluate,
        name: str | None = None,
    ) -> None:
        """Create an intersection worker owning only its matching rules.

        Args: intersection_id: Target intersection identifier.
        rules: Iterable of candidate Rule AST nodes (filtered by rule_owner).
        roadnet: Immutable RoadNet used to resolve rule ownership.
        shared_state: SharedState monitor for lockstep coordination.
        stop_event: Threading event signaling clean shutdown.
        evaluator: Rule evaluation callable (defaults to dsl.interpreter.evaluate).
        name: Optional thread name.
        Returns: None.
        Raises: ValueError if intersection_id is unknown or a rule owner cannot
            be resolved; AssertionError on invalid arguments/RI.
        Requires (pre): roadnet, shared_state, stop_event, and evaluator are valid.
        Ensures (post): Worker holds only rules owned by intersection_id and
            never retains a reference to any Simulator instance.
        """
        assert isinstance(roadnet, RoadNet) and roadnet._check_rep()
        assert isinstance(shared_state, SharedState)
        assert isinstance(stop_event, threading.Event)
        assert callable(evaluator)
        if (
            not isinstance(intersection_id, str)
            or intersection_id not in roadnet.get_intersections()
        ):
            raise ValueError(f"unknown intersection id: {intersection_id!r}")

        owned = tuple(
            rule for rule in rules if rule_owner(rule, roadnet) == intersection_id
        )

        super().__init__(name=name or f"agent-{intersection_id}")
        self._intersection_id = intersection_id
        self._owned_rules = owned
        self._shared_state = shared_state
        self._stop_event = stop_event
        self._evaluator = evaluator
        self._error_lock = threading.Lock()
        self._errors: list[tuple[int, str, str]] = []
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether the worker representation invariant holds."""
        return (
            isinstance(self._intersection_id, str)
            and bool(self._intersection_id)
            and isinstance(self._owned_rules, tuple)
            and all(
                isinstance(rule, Rule) and rule._check_rep()
                for rule in self._owned_rules
            )
            and isinstance(self._shared_state, SharedState)
            and isinstance(self._stop_event, threading.Event)
            and callable(self._evaluator)
        )

    @property
    def intersection_id(self) -> str:
        """Return the intersection identifier served by this worker.

        Args: None.
        Returns: Intersection identifier string.
        Raises: AssertionError on RI failure.
        Requires (pre): The worker representation invariant holds.
        Ensures (post): Internal worker state is unchanged.
        """
        assert self._check_rep()
        result = self._intersection_id
        assert self._check_rep()
        return result

    @property
    def owned_rules(self) -> tuple[Rule, ...]:
        """Return the immutable tuple of rules owned by this worker.

        Args: None.
        Returns: Immutable tuple of Rule AST nodes owned by this intersection.
        Raises: AssertionError on RI failure.
        Requires (pre): The worker representation invariant holds.
        Ensures (post): Callers cannot mutate internal worker rule state.
        """
        assert self._check_rep()
        result = self._owned_rules
        assert self._check_rep()
        return result

    def _record_error(self, step: int, rule_id: str, message: str) -> None:
        """Append one evaluation error record safely under the error lock."""
        with self._error_lock:
            self._errors.append((step, rule_id, message))

    def get_errors(self) -> tuple[tuple[int, str, str], ...]:
        """Return recorded rule evaluation errors as an immutable tuple.

        Args: None.
        Returns: Tuple of (step, rule_id, message) records.
        Raises: AssertionError on RI failure.
        Requires (pre): The worker representation invariant holds.
        Ensures (post): Callers cannot mutate internal worker error state.
        """
        assert self._check_rep()
        with self._error_lock:
            result = tuple(self._errors)
        assert self._check_rep()
        return result

    def run(self) -> None:
        """Execute the lockstep sense-evaluate-propose loop until stopped.

        Args: None.
        Returns: None.
        Raises: AssertionError on RI failure.
        Requires (pre): Started via Thread.start().
        Ensures (post): Every received step reports mark_done even if a rule
            raises DSLRuntimeError or another exception; exits when stopped.
        """
        assert self._check_rep()
        last_step = -1
        while not self._stop_event.is_set():
            item = self._shared_state.wait_for_telemetry(
                self._intersection_id,
                last_step,
                self._stop_event,
            )
            if item is None:
                break
            step, telemetry = item
            last_step = step
            try:
                requests: list[ActionRequest] = []
                for rule in self._owned_rules:
                    try:
                        action = self._evaluator(rule, telemetry)
                    except DSLRuntimeError as error:
                        self._record_error(step, rule.id, str(error))
                        _LOGGER.warning(
                            "DSLRuntimeError in worker %s rule %s step %d: %s",
                            self._intersection_id,
                            rule.id,
                            step,
                            error,
                        )
                        continue
                    except Exception as error:  # noqa: BLE001
                        self._record_error(
                            step, rule.id, f"{type(error).__name__}: {error}"
                        )
                        _LOGGER.exception(
                            "Unexpected error in worker %s rule %s step %d",
                            self._intersection_id,
                            rule.id,
                            step,
                        )
                        continue
                    if action is not None:
                        requests.append(
                            ActionRequest(
                                step=step,
                                intersection_id=self._intersection_id,
                                rule_id=rule.id,
                                rule_index=rule.index,
                                name=action.name,
                                args=action.args,
                            )
                        )
                if requests:
                    self._shared_state.push_requests(step, requests)
            finally:
                self._shared_state.mark_done(step, self._intersection_id)
        assert self._check_rep()
