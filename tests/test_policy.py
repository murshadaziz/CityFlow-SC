"""Tests for policies/rules.tl parsing, validation, and rule ownership."""

from pathlib import Path

import pytest

from cityflow_lite.dsl.builder import build_policy
from cityflow_lite.dsl.policy import rule_owner, validate_policy
from cityflow_lite.roadnet import RoadNet, load_roadnet


_ROOT = Path(__file__).resolve().parents[1]
_POLICY_PATH = _ROOT / "policies" / "rules.tl"
_ROADNET_PATH = _ROOT / "examples" / "roadnet.json"


def _load_sample_roadnet() -> RoadNet:
    """Load the sample 2x2 road network from examples/roadnet.json.

    Args: None.
    Returns: Valid RoadNet instance.
    Raises: ValueError if the sample JSON is invalid.
    Requires (pre): examples/roadnet.json exists.
    Ensures (post): Returned network satisfies its RI.
    """
    return load_roadnet(_ROADNET_PATH)


def test_sample_policy_parses_with_zero_errors() -> None:
    """Parse policies/rules.tl and verify all 10 rules load cleanly.

    Args: None.
    Returns: None.
    Raises: AssertionError if syntax issues appear or rule count/ids differ.
    Requires (pre): policies/rules.tl exists.
    Ensures (post): Ten rules r1..r10 load with zero syntax issues.
    """
    text = _POLICY_PATH.read_text(encoding="utf-8")
    rules, issues = build_policy(text)

    assert issues == ()
    assert len(rules) == 10
    assert [rule.id for rule in rules] == [f"r{i}" for i in range(1, 11)]
    assert [rule.index for rule in rules] == list(range(10))


def test_sample_policy_validates_against_sample_roadnet() -> None:
    """Validate that every id and phase referenced in rules.tl exists.

    Args: None.
    Returns: None.
    Raises: AssertionError if validate_policy reports any problem.
    Requires (pre): Sample policy and roadnet files exist.
    Ensures (post): validate_policy returns an empty problem list.
    """
    rules, issues = build_policy(_POLICY_PATH.read_text(encoding="utf-8"))
    assert issues == ()
    roadnet = _load_sample_roadnet()

    assert validate_policy(rules, roadnet) == []


def test_sample_policy_rule_owners_resolve_per_decision_4() -> None:
    """Resolve the owning intersection for each of the 10 rules.

    Args: None.
    Returns: None.
    Raises: AssertionError if any rule owner differs from decision 4.
    Requires (pre): r9 acts on road_C whose end_intersection is int_4.
    Ensures (post): Every rule maps to a valid intersection id in the sample net.
    """
    rules, issues = build_policy(_POLICY_PATH.read_text(encoding="utf-8"))
    assert issues == ()
    roadnet = _load_sample_roadnet()

    expected_owners = {
        "r1": "int_1",
        "r2": "int_1",
        "r3": "int_1",
        "r4": "int_2",
        "r5": "int_1",
        "r6": "int_1",
        "r7": "int_1",
        "r8": "int_2",
        "r9": "int_4",
        "r10": "int_1",
    }
    actual_owners = {rule.id: rule_owner(rule, roadnet) for rule in rules}
    assert actual_owners == expected_owners
    assert set(actual_owners.values()).issubset(roadnet.get_intersections())


@pytest.mark.parametrize(
    ("text", "expected_fragment"),
    [
        ("RULE bad_lane: IF waiting(lane_missing) > 1 THEN next_phase(int_1)", "lane_missing"),
        ("RULE bad_road: IF avg_speed(road_missing) < 3 THEN next_phase(int_1)", "road_missing"),
        ("RULE bad_int: IF phase_time(int_missing) > 5 THEN next_phase(int_1)", "int_missing"),
        ("RULE bad_scope: IF phase_time(int_2) > 5 THEN next_phase(int_1)", "owner"),
        ("RULE bad_phase: IF waiting(lane_N1) > 1 THEN set_phase(int_1, NO_SUCH_PHASE)", "NO_SUCH_PHASE"),
        ("RULE bad_reroute: IF density(road_C) > 0.5 THEN reroute(road_C, road_missing)", "road_missing"),
        ("RULE bad_fn: IF unknown_fn(road_A) > 1 THEN next_phase(int_1)", "unknown_fn"),
        ("RULE bad_action: IF waiting(lane_N1) > 1 THEN bogus_action(int_1)", "bogus_action"),
        ("RULE bad_arity: IF waiting(lane_N1) > 1 THEN skip_phase(int_1, EXTRA)", "expects 1"),
        ("RULE bad_owner: IF waiting(lane_N1) > 1 THEN set_phase(int_missing, NS_GREEN)", "int_missing"),
    ],
)
def test_validate_policy_reports_problems(text: str, expected_fragment: str) -> None:
    """Report clear problems for unknown ids, phases, functions, actions, or owners.

    Args: text: Invalid single-rule policy text.
    expected_fragment: Substring expected in the returned problem messages.
    Returns: None.
    Raises: AssertionError if no problem or wrong diagnostic is returned.
    Requires (pre): Rule parses syntactically but fails semantic validation.
    Ensures (post): validate_policy returns a non-empty list mentioning the problem.
    """
    rules, issues = build_policy(text)
    assert issues == ()
    problems = validate_policy(rules, _load_sample_roadnet())

    assert problems
    assert any(expected_fragment in problem for problem in problems)


def test_rule_owner_raises_for_unresolvable_action_target() -> None:
    """Raise ValueError when a rule's action has no known intersection or road id.

    Args: None.
    Returns: None.
    Raises: AssertionError if ValueError is not raised.
    Requires (pre): Action target id does not exist in roadnet.
    Ensures (post): ValueError reports the unresolved owner.
    """
    rules, issues = build_policy(
        "RULE orphan: IF waiting(lane_N1) > 1 THEN set_phase(int_missing, NS_GREEN)"
    )
    assert issues == ()

    with pytest.raises(ValueError):
        rule_owner(rules[0], _load_sample_roadnet())
