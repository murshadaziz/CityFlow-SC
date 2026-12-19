"""Tests for the DSL rule interpreter."""

import pytest

from cityflow_lite.dsl.ast_nodes import Action, Rule
from cityflow_lite.dsl.builder import build_policy
from cityflow_lite.dsl.interpreter import DSLRuntimeError, evaluate
from cityflow_lite.dto import TelemetryRecord


def _telemetry(**overrides: object) -> TelemetryRecord:
    """Create a valid immutable TelemetryRecord fixture with optional overrides.

    Args: overrides: Field values to override on the default snapshot.
    Returns: A valid TelemetryRecord instance.
    Raises: ValueError if an override violates a DTO invariant.
    Requires (pre): Overrides match TelemetryRecord field names.
    Ensures (post): Maps are read-only copies and invariants hold.
    """
    defaults: dict[str, object] = {
        "step": 10,
        "time_of_day": 8.0,
        "intersection_id": "int_1",
        "phase_id": 0,
        "phase_name": "NS_GREEN",
        "phase_time": 12.0,
        "lane_waiting": {"lane_N1": 10, "lane_E1": 4, "lane_S2": 0},
        "road_vehicle_count": {"road_A": 5, "road_B": 0, "road_C": 8},
        "road_avg_speed": {"road_A": 3.0, "road_B": 0.0, "road_C": 2.5},
        "road_density": {"road_A": 0.5, "road_B": 0.0, "road_C": 0.8},
        "emergency_near": False,
    }
    defaults.update(overrides)
    return TelemetryRecord(**defaults)  # type: ignore[arg-type]


def _rule(text: str) -> Rule:
    """Parse a single valid rule string into a Rule AST node.

    Args: text: Single-rule DSL policy text.
    Returns: The parsed Rule node.
    Raises: AssertionError if parsing reports issues or does not yield one rule.
    Requires (pre): text contains exactly one valid rule.
    Ensures (post): Returned Rule satisfies its RI.
    """
    rules, issues = build_policy(text)
    assert issues == ()
    assert len(rules) == 1
    return rules[0]


@pytest.mark.parametrize(
    ("expr", "expected_fire"),
    [
        ("waiting(lane_N1) > 9", True),
        ("waiting(lane_N1) > 10", False),
        ("waiting(lane_N1) >= 10", True),
        ("waiting(lane_N1) >= 11", False),
        ("waiting(lane_N1) < 11", True),
        ("waiting(lane_N1) < 10", False),
        ("waiting(lane_N1) <= 10", True),
        ("waiting(lane_N1) <= 9", False),
        ("waiting(lane_N1) == 10", True),
        ("waiting(lane_N1) == 9", False),
        ("waiting(lane_N1) != 9", True),
        ("waiting(lane_N1) != 10", False),
    ],
)
def test_comparison_operators_and_exact_boundaries(
    expr: str, expected_fire: bool
) -> None:
    """Evaluate all six comparison operators including exact boundary thresholds.

    Args: expr: Comparison condition against lane_N1 waiting count (10).
    expected_fire: Whether the rule should return an Action.
    Returns: None.
    Raises: AssertionError if evaluation disagrees with expected_fire.
    Requires (pre): lane_N1 has waiting count 10 in fixture telemetry.
    Ensures (post): Strict vs inclusive comparisons differ at the exact threshold.
    """
    rule = _rule(f"RULE r: IF {expr} THEN set_phase(int_1, NS_GREEN)")
    result = evaluate(rule, _telemetry())
    if expected_fire:
        assert result == Action("set_phase", ("int_1", "NS_GREEN"))
    else:
        assert result is None


def test_in_range_inclusive_boundaries() -> None:
    """Treat IN_RANGE(low, high) bounds as inclusive on time_of_day.

    Args: None.
    Returns: None.
    Raises: AssertionError if boundary checks are wrong.
    Requires (pre): time_of_day is tested at 7.0, 9.0, and 9.1.
    Ensures (post): 7.0 and 9.0 match IN_RANGE(7, 9); 9.1 does not.
    """
    rule = _rule("RULE r10: IF time_of_day IN_RANGE(7, 9) THEN set_cycle(int_1, 90)")
    assert evaluate(rule, _telemetry(time_of_day=7.0)) == Action(
        "set_cycle", ("int_1", 90)
    )
    assert evaluate(rule, _telemetry(time_of_day=9.0)) == Action(
        "set_cycle", ("int_1", 90)
    )
    assert evaluate(rule, _telemetry(time_of_day=9.1)) is None


def test_all_telemetry_functions_and_supported_actions() -> None:
    """Evaluate every telemetry builtin and return each supported action with plain values.

    Args: None.
    Returns: None.
    Raises: AssertionError if any builtin lookup or action tuple is incorrect.
    Requires (pre): Telemetry fixture contains matching lane, road, and intersection ids.
    Ensures (post): Actions carry evaluated strings/numbers, never AST wrapper nodes.
    """
    telemetry = _telemetry(emergency_near=True)
    cases = [
        (
            "RULE r1: IF waiting(lane_N1) == 10 THEN set_phase(int_1, EW_GREEN)",
            Action("set_phase", ("int_1", "EW_GREEN")),
        ),
        (
            "RULE r2: IF avg_speed(road_A) == 3 THEN extend_green(int_1, 10)",
            Action("extend_green", ("int_1", 10)),
        ),
        (
            "RULE r3: IF vehicle_count(road_B) == 0 THEN skip_phase(int_1)",
            Action("skip_phase", ("int_1",)),
        ),
        (
            "RULE r4: IF density(road_C) == 0.8 THEN reroute(road_C, road_D)",
            Action("reroute", ("road_C", "road_D")),
        ),
        (
            "RULE r5: IF phase_time(int_1) == 12 THEN next_phase(int_1)",
            Action("next_phase", ("int_1",)),
        ),
        (
            "RULE r6: IF emergency_vehicle_near(int_1) THEN set_phase(int_1, EMERGENCY_GREEN)",
            Action("set_phase", ("int_1", "EMERGENCY_GREEN")),
        ),
    ]
    for text, expected in cases:
        assert evaluate(_rule(text), telemetry) == expected


def test_boolean_and_or_not_precedence() -> None:
    """Respect NOT > AND > OR precedence during evaluation.

    Args: None.
    Returns: None.
    Raises: AssertionError if evaluation flattens or mis-groups operators.
    Requires (pre): emergency_near=False, waiting(lane_N1)=10, waiting(lane_E1)=4.
    Ensures (post): Expressions evaluate according to AST precedence and parentheses.
    """
    telemetry = _telemetry(emergency_near=False)

    # (NOT False) OR (False AND True) => True
    r1 = _rule(
        "RULE r1: IF NOT emergency_vehicle_near(int_1) OR waiting(lane_N1) > 20 AND waiting(lane_E1) < 5 "
        "THEN set_phase(int_1, NS_GREEN)"
    )
    assert evaluate(r1, telemetry) == Action("set_phase", ("int_1", "NS_GREEN"))

    # (NOT True) OR (False AND True) => False
    assert evaluate(r1, _telemetry(emergency_near=True)) is None

    # NOT (True OR False) => False, whereas (NOT True) OR False => False;
    # test distinguishing case: NOT (False OR True) => False vs (NOT False) OR True => True.
    r_unparen = _rule(
        "RULE r2: IF NOT emergency_vehicle_near(int_1) OR waiting(lane_N1) == 10 THEN next_phase(int_1)"
    )
    r_paren = _rule(
        "RULE r3: IF NOT (emergency_vehicle_near(int_1) OR waiting(lane_N1) == 10) THEN next_phase(int_1)"
    )
    assert evaluate(r_unparen, _telemetry(emergency_near=True)) == Action(
        "next_phase", ("int_1",)
    )
    assert evaluate(r_paren, _telemetry(emergency_near=True)) is None


def test_unknown_function_raises_dsl_runtime_error() -> None:
    """Raise DSLRuntimeError for unknown condition, expression, or action functions.

    Args: None.
    Returns: None.
    Raises: AssertionError if DSLRuntimeError is not raised.
    Requires (pre): Function names are not registered builtins/actions.
    Ensures (post): DSLRuntimeError is raised for each unknown function.
    """
    telemetry = _telemetry()
    for text in (
        "RULE r1: IF bogus_pred(int_1) THEN next_phase(int_1)",
        "RULE r2: IF bogus_metric(road_A) > 1 THEN next_phase(int_1)",
        "RULE r3: IF waiting(lane_N1) == 10 THEN bogus_action(int_1)",
    ):
        with pytest.raises(DSLRuntimeError):
            evaluate(_rule(text), telemetry)


@pytest.mark.parametrize(
    "text",
    [
        "RULE r1: IF waiting(lane_missing) > 0 THEN next_phase(int_1)",
        "RULE r2: IF avg_speed(road_missing) < 5 THEN next_phase(int_1)",
        "RULE r3: IF vehicle_count(road_missing) == 0 THEN next_phase(int_1)",
        "RULE r4: IF density(road_missing) > 0.5 THEN next_phase(int_1)",
        "RULE r5: IF phase_time(int_other) > 1 THEN next_phase(int_1)",
        "RULE r6: IF emergency_vehicle_near(int_other) THEN next_phase(int_1)",
    ],
)
def test_unknown_or_wrong_scope_id_raises_dsl_runtime_error(text: str) -> None:
    """Raise DSLRuntimeError for unknown lane/road ids or another intersection.

    Args: text: Rule referencing an unknown lane/road or non-matching intersection.
    Returns: None.
    Raises: AssertionError if DSLRuntimeError is not raised.
    Requires (pre): Referenced id is absent or differs from telemetry.intersection_id.
    Ensures (post): DSLRuntimeError is raised.
    """
    with pytest.raises(DSLRuntimeError):
        evaluate(_rule(text), _telemetry())


@pytest.mark.parametrize(
    "text",
    [
        "RULE r1: IF waiting() > 0 THEN next_phase(int_1)",
        "RULE r2: IF waiting(lane_N1, lane_E1) > 0 THEN next_phase(int_1)",
        "RULE r3: IF phase_time() > 0 THEN next_phase(int_1)",
        "RULE r4: IF emergency_vehicle_near() THEN next_phase(int_1)",
        "RULE r5: IF waiting(lane_N1) == 10 THEN set_phase(int_1)",
        "RULE r6: IF waiting(lane_N1) == 10 THEN next_phase(int_1, EXTRA)",
        "RULE r7: IF waiting(lane_N1) == 10 THEN reroute(road_C)",
    ],
)
def test_wrong_argument_count_raises_dsl_runtime_error(text: str) -> None:
    """Raise DSLRuntimeError when builtin or action argument count is wrong.

    Args: text: Rule calling a known builtin or action with wrong arity.
    Returns: None.
    Raises: AssertionError if DSLRuntimeError is not raised.
    Requires (pre): Rule parses syntactically with an invalid arity.
    Ensures (post): DSLRuntimeError is raised.
    """
    with pytest.raises(DSLRuntimeError):
        evaluate(_rule(text), _telemetry())


def test_non_boolean_call_in_condition_raises_dsl_runtime_error() -> None:
    """Reject numeric telemetry functions used directly as a boolean condition.

    Args: None.
    Returns: None.
    Raises: AssertionError if DSLRuntimeError is not raised.
    Requires (pre): waiting(lane_N1) returns an int rather than a bool.
    Ensures (post): DSLRuntimeError is raised.
    """
    with pytest.raises(DSLRuntimeError):
        evaluate(_rule("RULE r: IF waiting(lane_N1) THEN next_phase(int_1)"), _telemetry())
