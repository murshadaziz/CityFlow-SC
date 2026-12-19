"""Smoke and precedence tests for the ANTLR-generated Traffic parser."""

import pytest
from antlr4 import CommonTokenStream, InputStream
from antlr4.error.ErrorListener import ErrorListener

from cityflow_lite.dsl.generated.TrafficLexer import TrafficLexer
from cityflow_lite.dsl.generated.TrafficParser import TrafficParser


class _CollectingErrorListener(ErrorListener):
    """Collect ANTLR lexer and parser syntax errors for test assertions.

    Args: None.
    Returns: None.
    Raises: None.
    Requires (pre): None.
    Ensures (post): Reported errors are appended to self.errors as strings.
    """

    def __init__(self) -> None:
        """Initialize an empty error list.

        Args: None.
        Returns: None.
        Raises: None.
        Requires (pre): None.
        Ensures (post): self.errors starts empty.
        """
        super().__init__()
        self.errors: list[str] = []

    def syntaxError(self, recognizer, offendingSymbol, line, column, msg, e) -> None:  # noqa: N802, N803
        """Record a syntax error reported by ANTLR.

        Args: recognizer: Lexer or parser emitting the error.
        offendingSymbol: Token or character causing the error.
        line: 1-based line number.
        column: 0-based column number.
        msg: Diagnostic message from ANTLR.
        e: RecognitionException instance or None.
        Returns: None.
        Raises: None.
        Requires (pre): line >= 1 and column >= 0.
        Ensures (post): A formatted message is appended to self.errors.
        """
        assert line >= 1 and column >= 0
        self.errors.append(f"{line}:{column} {msg}")


def _parse(text: str) -> tuple[TrafficParser.PolicyContext, list[str]]:
    """Lex and parse policy text with the generated Traffic parser.

    Args: text: DSL policy source text.
    Returns: Tuple of (PolicyContext parse tree, list of syntax error strings).
    Raises: AssertionError if text is not a str.
    Requires (pre): text is a str.
    Ensures (post): Default console error listeners are replaced with a collector.
    """
    assert isinstance(text, str)
    listener = _CollectingErrorListener()

    lexer = TrafficLexer(InputStream(text))
    lexer.removeErrorListeners()
    lexer.addErrorListener(listener)

    tokens = CommonTokenStream(lexer)
    parser = TrafficParser(tokens)
    parser.removeErrorListeners()
    parser.addErrorListener(listener)

    tree = parser.policy()
    return tree, listener.errors


def test_parse_single_valid_rule_smoke() -> None:
    """Parse one valid rule without syntax errors.

    Args: None.
    Returns: None.
    Raises: AssertionError if parsing fails or produces unexpected structure.
    Requires (pre): Generated TrafficLexer and TrafficParser exist.
    Ensures (post): Exactly one ruleDecl with expected id, condition, and action parses.
    """
    tree, errors = _parse(
        "RULE r1: IF waiting(lane_N1) > 10 THEN set_phase(int_1, NS_GREEN)"
    )

    assert errors == []
    rules = tree.ruleDecl()
    assert len(rules) == 1
    assert rules[0].ID().getText() == "r1"
    assert isinstance(rules[0].cond(), TrafficParser.CompareCondContext)
    assert rules[0].action().ID().getText() == "set_phase"


def test_parse_multiple_rules_and_comments() -> None:
    """Skip comments and parse multiple rules up to EOF.

    Args: None.
    Returns: None.
    Raises: AssertionError if comments interfere or rules are dropped.
    Requires (pre): Policy contains line comments and two valid rules.
    Ensures (post): Both rules parse in order with zero syntax errors.
    """
    text = (
        "# header comment\n"
        "RULE r1: IF waiting(lane_N1) > 10 THEN set_phase(int_1, NS_GREEN) # inline\n"
        "RULE r2: IF emergency_vehicle_near(int_1) THEN set_phase(int_1, EMERGENCY_GREEN)\n"
    )
    tree, errors = _parse(text)

    assert errors == []
    ids = [r.ID().getText() for r in tree.ruleDecl()]
    assert ids == ["r1", "r2"]
    assert isinstance(tree.ruleDecl(1).cond(), TrafficParser.BoolCallContext)


def test_parse_negative_numbers_and_in_range() -> None:
    """Accept negative integer and decimal literals plus IN_RANGE bounds.

    Args: None.
    Returns: None.
    Raises: AssertionError if negative numbers or IN_RANGE fail to parse.
    Requires (pre): Grammar NUMBER allows optional leading minus and fraction.
    Ensures (post): Zero syntax errors and RangeCond preserves bound text.
    """
    tree, errors = _parse(
        "RULE r_neg: IF avg_speed(road_A) >= -3.5 THEN extend_green(int_1, -10)\n"
        "RULE r_range: IF time_of_day IN_RANGE(-1, 9.5) THEN set_cycle(int_1, 90)\n"
    )

    assert errors == []
    cmp_cond = tree.ruleDecl(0).cond()
    assert isinstance(cmp_cond, TrafficParser.CompareCondContext)
    assert cmp_cond.expr(1).getText() == "-3.5"

    range_cond = tree.ruleDecl(1).cond()
    assert isinstance(range_cond, TrafficParser.RangeCondContext)
    assert range_cond.NUMBER(0).getText() == "-1"
    assert range_cond.NUMBER(1).getText() == "9.5"


@pytest.mark.parametrize("op", [">", "<", ">=", "<=", "==", "!="])
def test_parse_all_comparison_operators(op: str) -> None:
    """Accept every comparison operator defined by CMP.

    Args: op: Comparison operator token text.
    Returns: None.
    Raises: AssertionError if any operator fails to lex or parse.
    Requires (pre): op is one of the six CMP literals.
    Ensures (post): Parsed CompareCond records the exact operator text.
    """
    tree, errors = _parse(
        f"RULE r: IF vehicle_count(road_A) {op} 0 THEN next_phase(int_1)"
    )

    assert errors == []
    cond = tree.ruleDecl(0).cond()
    assert isinstance(cond, TrafficParser.CompareCondContext)
    assert cond.CMP().getText() == op


def test_not_binds_tighter_than_or() -> None:
    """Group 'NOT a() OR b()' as '(NOT a()) OR b()'.

    Args: None.
    Returns: None.
    Raises: AssertionError if NOT captures the entire OR expression.
    Requires (pre): NOT is declared as the highest-precedence cond alternative.
    Ensures (post): Root is OrCond with NotCond left child and BoolCall right child.
    """
    tree, errors = _parse("RULE r: IF NOT a() OR b() THEN act()")

    assert errors == []
    cond = tree.ruleDecl(0).cond()
    assert isinstance(cond, TrafficParser.OrCondContext)
    assert isinstance(cond.cond(0), TrafficParser.NotCondContext)
    assert cond.cond(0).cond().getText() == "a()"
    assert isinstance(cond.cond(1), TrafficParser.BoolCallContext)
    assert cond.cond(1).getText() == "b()"


def test_not_binds_tighter_than_and() -> None:
    """Group 'NOT a() AND b()' as '(NOT a()) AND b()'.

    Args: None.
    Returns: None.
    Raises: AssertionError if NOT captures the entire AND expression.
    Requires (pre): NOT is declared before AND in cond.
    Ensures (post): Root is AndCond with NotCond left child and BoolCall right child.
    """
    tree, errors = _parse("RULE r: IF NOT a() AND b() THEN act()")

    assert errors == []
    cond = tree.ruleDecl(0).cond()
    assert isinstance(cond, TrafficParser.AndCondContext)
    assert isinstance(cond.cond(0), TrafficParser.NotCondContext)
    assert cond.cond(0).cond().getText() == "a()"
    assert isinstance(cond.cond(1), TrafficParser.BoolCallContext)
    assert cond.cond(1).getText() == "b()"


@pytest.mark.parametrize(
    ("expr", "expected_left_type", "expected_right_type"),
    [
        ("a() OR b() AND c()", TrafficParser.BoolCallContext, TrafficParser.AndCondContext),
        ("a() AND b() OR c()", TrafficParser.AndCondContext, TrafficParser.BoolCallContext),
    ],
)
def test_and_binds_tighter_than_or(
    expr: str, expected_left_type: type, expected_right_type: type
) -> None:
    """Group AND tighter than OR regardless of operand order.

    Args: expr: Boolean condition expression containing AND and OR.
    expected_left_type: Expected context type of the root OR's left operand.
    expected_right_type: Expected context type of the root OR's right operand.
    Returns: None.
    Raises: AssertionError if OR binds tighter than or equal to AND.
    Requires (pre): AND is declared before OR in cond.
    Ensures (post): Root is OrCond with AndCond nested under the tighter side.
    """
    tree, errors = _parse(f"RULE r: IF {expr} THEN act()")

    assert errors == []
    cond = tree.ruleDecl(0).cond()
    assert isinstance(cond, TrafficParser.OrCondContext)
    assert isinstance(cond.cond(0), expected_left_type)
    assert isinstance(cond.cond(1), expected_right_type)


def test_parentheses_override_precedence() -> None:
    """Allow parentheses to group OR inside NOT and AND.

    Args: None.
    Returns: None.
    Raises: AssertionError if parentheses do not override default precedence.
    Requires (pre): ParenCond is a cond alternative.
    Ensures (post): Outer operator wraps ParenCond containing the inner OR.
    """
    tree, errors = _parse(
        "RULE r1: IF NOT (a() OR b()) THEN act()\n"
        "RULE r2: IF (a() OR b()) AND c() THEN act()\n"
    )

    assert errors == []
    not_cond = tree.ruleDecl(0).cond()
    assert isinstance(not_cond, TrafficParser.NotCondContext)
    assert isinstance(not_cond.cond(), TrafficParser.ParenCondContext)
    assert isinstance(not_cond.cond().cond(), TrafficParser.OrCondContext)

    and_cond = tree.ruleDecl(1).cond()
    assert isinstance(and_cond, TrafficParser.AndCondContext)
    assert isinstance(and_cond.cond(0), TrafficParser.ParenCondContext)
    assert isinstance(and_cond.cond(0).cond(), TrafficParser.OrCondContext)


def test_not_on_comparison_binds_tighter_than_or() -> None:
    """Group 'NOT waiting(lane_N1) > 10 OR waiting(lane_E1) < 5' properly.

    Args: None.
    Returns: None.
    Raises: AssertionError if NOT spans across OR on comparison conditions.
    Requires (pre): CompareCond is a valid operand of NotCond and OrCond.
    Ensures (post): Root is OrCond with NotCond(CompareCond) on the left.
    """
    tree, errors = _parse(
        "RULE r: IF NOT waiting(lane_N1) > 10 OR waiting(lane_E1) < 5 THEN act()"
    )

    assert errors == []
    cond = tree.ruleDecl(0).cond()
    assert isinstance(cond, TrafficParser.OrCondContext)
    assert isinstance(cond.cond(0), TrafficParser.NotCondContext)
    assert isinstance(cond.cond(0).cond(), TrafficParser.CompareCondContext)
    assert isinstance(cond.cond(1), TrafficParser.CompareCondContext)


def test_double_not_parses_right_associatively() -> None:
    """Parse nested NOT prefix operators as NOT (NOT a()).

    Args: None.
    Returns: None.
    Raises: AssertionError if consecutive NOT operators fail to nest.
    Requires (pre): NotCond is right-recursive.
    Ensures (post): Outer NotCond wraps an inner NotCond wrapping BoolCall.
    """
    tree, errors = _parse("RULE r: IF NOT NOT a() THEN act()")

    assert errors == []
    outer = tree.ruleDecl(0).cond()
    assert isinstance(outer, TrafficParser.NotCondContext)
    inner = outer.cond()
    assert isinstance(inner, TrafficParser.NotCondContext)
    assert isinstance(inner.cond(), TrafficParser.BoolCallContext)


def test_missing_then_reports_syntax_error() -> None:
    """Report syntax error when required THEN keyword is omitted.

    Args: None.
    Returns: None.
    Raises: AssertionError if invalid input parses without errors.
    Requires (pre): ruleDecl requires 'THEN' between cond and action.
    Ensures (post): At least one syntax error is collected.
    """
    _, errors = _parse("RULE bad: IF waiting(lane_N1) > 10 set_phase(int_1, NS_GREEN)")
    assert errors
