"""Tests for DSL AST nodes, syntax error collection, and builder recovery."""

import pytest

from cityflow_lite.dsl.ast_nodes import (
    Action,
    And,
    Call,
    Compare,
    InRange,
    Name,
    Not,
    Number,
    Or,
    Rule,
)
from cityflow_lite.dsl.builder import build_policy
from cityflow_lite.dsl.errors import CollectingErrorListener, SyntaxIssue


def test_build_single_valid_rule() -> None:
    """Build a complete Rule AST for one valid rule.

    Args: None.
    Returns: None.
    Raises: AssertionError if the AST or issue tuple does not match expectations.
    Requires (pre): Policy text contains one valid rule.
    Ensures (post): Zero issues are returned and Rule preserves id and index.
    """
    rules, issues = build_policy(
        "RULE r1: IF waiting(lane_N1) > 10 THEN set_phase(int_1, NS_GREEN)"
    )

    assert issues == ()
    assert rules == (
        Rule(
            id="r1",
            index=0,
            condition=Compare(
                left=Call(name="waiting", args=(Name("lane_N1"),)),
                op=">",
                right=Number(10),
            ),
            action=Action(name="set_phase", args=(Name("int_1"), Name("NS_GREEN"))),
        ),
    )


def test_build_each_condition_type() -> None:
    """Build AST nodes for Not, And, Or, paren, Compare, InRange, and BoolCall.

    Args: None.
    Returns: None.
    Raises: AssertionError if any condition variant maps to the wrong AST node.
    Requires (pre): Policy exercises every condition alternative in Traffic.g4.
    Ensures (post): Each rule yields the expected frozen AST structure in order.
    """
    policy = """
    RULE r_not: IF NOT emergency_vehicle_near(int_1) THEN next_phase(int_1)
    RULE r_and_or: IF waiting(lane_N1) > 5 AND (density(road_A) <= 0.8 OR vehicle_count(road_B) == 0) THEN skip_phase(int_2)
    RULE r_range: IF time_of_day IN_RANGE(-1, 9.5) THEN set_cycle(int_1, 90)
    RULE r_call: IF emergency_vehicle_near(int_1) THEN set_phase(int_1, EMERGENCY_GREEN)
    RULE r_neg: IF avg_speed(road_A) >= -3.5 THEN extend_green(int_1, -10)
    """
    rules, issues = build_policy(policy)

    assert issues == ()
    assert [rule.id for rule in rules] == [
        "r_not",
        "r_and_or",
        "r_range",
        "r_call",
        "r_neg",
    ]
    assert [rule.index for rule in rules] == [0, 1, 2, 3, 4]

    assert rules[0].condition == Not(
        operand=Call(name="emergency_vehicle_near", args=(Name("int_1"),))
    )
    assert rules[1].condition == And(
        left=Compare(
            left=Call(name="waiting", args=(Name("lane_N1"),)),
            op=">",
            right=Number(5),
        ),
        right=Or(
            left=Compare(
                left=Call(name="density", args=(Name("road_A"),)),
                op="<=",
                right=Number(0.8),
            ),
            right=Compare(
                left=Call(name="vehicle_count", args=(Name("road_B"),)),
                op="==",
                right=Number(0),
            ),
        ),
    )
    assert rules[2].condition == InRange(
        expr=Name("time_of_day"),
        low=-1,
        high=9.5,
    )
    assert rules[3].condition == Call(
        name="emergency_vehicle_near", args=(Name("int_1"),)
    )
    assert rules[4].condition == Compare(
        left=Call(name="avg_speed", args=(Name("road_A"),)),
        op=">=",
        right=Number(-3.5),
    )
    assert rules[4].action == Action(
        name="extend_green", args=(Name("int_1"), Number(-10))
    )


def test_build_preserves_boolean_precedence() -> None:
    """Build AST honoring NOT > AND > OR precedence.

    Args: None.
    Returns: None.
    Raises: AssertionError if operator nesting violates grammar precedence.
    Requires (pre): Condition omits parentheses around NOT and AND.
    Ensures (post): Or wraps Not(a()) and And(b(), c()).
    """
    rules, issues = build_policy("RULE r: IF NOT a() OR b() AND c() THEN act()")

    assert issues == ()
    assert len(rules) == 1
    assert rules[0].condition == Or(
        left=Not(Call("a", ())),
        right=And(Call("b", ()), Call("c", ())),
    )


def test_syntax_error_missing_then_skips_bad_rule_only() -> None:
    """Skip a rule missing THEN while loading valid rules before and after it.

    Args: None.
    Returns: None.
    Raises: AssertionError if valid rules are lost, bad rule loads, or no issue is reported.
    Requires (pre): Middle rule omits the required THEN keyword.
    Ensures (post): First and third rules load with file order indices; issues is non-empty.
    """
    policy = (
        "RULE r1: IF waiting(lane_N1) > 10 THEN set_phase(int_1, NS_GREEN)\n"
        "RULE bad: IF waiting(lane_N1) > 10 set_phase(int_1, NS_GREEN)\n"
        "RULE r2: IF vehicle_count(road_B) == 0 THEN skip_phase(int_2)\n"
    )
    rules, issues = build_policy(policy)

    assert [rule.id for rule in rules] == ["r1", "r2"]
    assert rules[0].index < rules[1].index
    assert len(issues) >= 1
    assert all(isinstance(issue, SyntaxIssue) for issue in issues)
    assert any(issue.line == 2 for issue in issues)


def test_syntax_error_bad_condition_skips_rule_and_recovers() -> None:
    """Skip a rule with an incomplete comparison and keep the next valid rule.

    Args: None.
    Returns: None.
    Raises: AssertionError if parser crashes or fails to recover.
    Requires (pre): First rule is missing the right operand of '>'.
    Ensures (post): Only the valid second rule loads and an issue is collected.
    """
    policy = (
        "RULE bad: IF a() > THEN act()\n"
        "RULE ok: IF b() > 1 THEN act()\n"
    )
    rules, issues = build_policy(policy)

    assert [rule.id for rule in rules] == ["ok"]
    assert len(issues) >= 1


@pytest.mark.parametrize(
    "text",
    [
        "garbage tokens here",
        "@@@ $$$ !!!",
        "RULE : IF THEN",
    ],
)
def test_garbage_input_collects_issues_without_crashing(text: str) -> None:
    """Return zero rules and at least one SyntaxIssue for garbage input.

    Args: text: Malformed policy text.
    Returns: None.
    Raises: AssertionError if parsing crashes, returns rules, or hides errors.
    Requires (pre): text is invalid DSL input.
    Ensures (post): No exception escapes and issues records the failure.
    """
    rules, issues = build_policy(text)

    assert rules == ()
    assert len(issues) >= 1
    assert all(isinstance(issue, SyntaxIssue) for issue in issues)


@pytest.mark.parametrize("text", ["", "   \n\t  ", "# comment only\n"])
def test_empty_or_comment_only_policy(text: str) -> None:
    """Return empty rules and no errors for empty or comment-only files.

    Args: text: Empty, whitespace-only, or comment-only policy text.
    Returns: None.
    Raises: AssertionError if empty input crashes or emits spurious issues.
    Requires (pre): text contains no rule tokens.
    Ensures (post): Both rules and issues are empty tuples.
    """
    rules, issues = build_policy(text)

    assert rules == ()
    assert issues == ()


def test_ast_nodes_and_syntax_issue_are_immutable() -> None:
    """Enforce frozen dataclasses and tuple defensive copying on AST nodes.

    Args: None.
    Returns: None.
    Raises: AssertionError if nodes can be mutated or retain input list aliases.
    Requires (pre): Action and Call accept iterable args.
    Ensures (post): Mutating caller list does not alter node args; attribute assignment fails.
    """
    args = [Name("int_1"), Name("NS_GREEN")]
    action = Action(name="set_phase", args=args)
    args.append(Name("EXTRA"))

    assert action.args == (Name("int_1"), Name("NS_GREEN"))
    with pytest.raises(AttributeError):
        action.name = "other"  # type: ignore[misc]

    issue = SyntaxIssue(line=1, column=0, message="unexpected token")
    with pytest.raises(AttributeError):
        issue.line = 2  # type: ignore[misc]


def test_collecting_error_listener_returns_tuple_copy() -> None:
    """Ensure CollectingErrorListener exposes issues as an immutable tuple.

    Args: None.
    Returns: None.
    Raises: AssertionError if listener exposes internal mutable state.
    Requires (pre): syntaxError is invoked with valid line and column.
    Ensures (post): issues property returns a tuple of SyntaxIssue objects.
    """
    listener = CollectingErrorListener()
    listener.syntaxError(None, None, 3, 4, "bad syntax", None)

    assert listener.issues == (SyntaxIssue(line=3, column=4, message="bad syntax"),)
    assert isinstance(listener.issues, tuple)


def test_lexer_error_inside_rule_skips_corrupted_rule_and_keeps_valid_neighbors() -> None:
    """Skip a rule containing an unrecognized lexer token while loading valid peers.

    Args: None.
    Returns: None.
    Raises: AssertionError if the rule with a lexer error is loaded or neighbors fail.
    Requires (pre): Rule r1 contains illegal '@' between valid tokens; r0 and r2 are valid.
    Ensures (post): Only r0 and r2 are returned with preserved file order indices.
    """
    policy = (
        "RULE r0: IF waiting(lane_N1) > 5 THEN set_phase(int_1, NS_GREEN)\n"
        "RULE r1: IF waiting(lane_N1) > 10 @ THEN set_phase(int_1, NS_GREEN)\n"
        "RULE r2: IF waiting(lane_E1) > 10 THEN set_phase(int_1, EW_GREEN)\n"
    )
    rules, issues = build_policy(policy)

    assert [(rule.id, rule.index) for rule in rules] == [("r0", 0), ("r2", 2)]
    assert len(issues) >= 1
    assert any(issue.line == 2 for issue in issues)
