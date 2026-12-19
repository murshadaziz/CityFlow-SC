"""Visitor that converts a Traffic.g4 parse tree into immutable AST nodes."""

from __future__ import annotations

from antlr4 import CommonTokenStream, InputStream, ParserRuleContext, Token
from antlr4.tree.Tree import ErrorNode

from cityflow_lite.dsl.ast_nodes import (
    Action,
    And,
    Call,
    Compare,
    Cond,
    Expr,
    InRange,
    Name,
    Not,
    Number,
    Or,
    Rule,
)
from cityflow_lite.dsl.errors import SyntaxIssue, attach_error_listener
from cityflow_lite.dsl.generated.TrafficLexer import TrafficLexer
from cityflow_lite.dsl.generated.TrafficParser import TrafficParser
from cityflow_lite.dsl.generated.TrafficVisitor import TrafficVisitor


def _parse_number(text: str) -> int | float:
    """Parse a NUMBER token string into an int or float.

    Args: text: Raw token text matching NUMBER.
    Returns: int when text has no decimal point, otherwise float.
    Raises: ValueError if text cannot be parsed as a number.
    Requires (pre): text is a valid NUMBER token string.
    Ensures (post): Returned value represents the numeric value of text.
    """
    assert isinstance(text, str) and text
    return float(text) if "." in text else int(text)


def _has_error(node: object) -> bool:
    """Return whether a parse-tree node or any descendant records a syntax error.

    Args: node: ANTLR parse tree node (rule context, terminal, or ErrorNode).
    Returns: True if node or any descendant is an ErrorNode or has an exception.
    Raises: None.
    Requires (pre): None.
    Ensures (post): Catches both rule exceptions and single-token-insertion errors.
    """
    if isinstance(node, ErrorNode):
        return True
    if isinstance(node, ParserRuleContext):
        if node.exception is not None:
            return True
        return any(_has_error(child) for child in node.getChildren())
    return False


class _ASTBuilder(TrafficVisitor):
    """ANTLR visitor converting valid TrafficParser contexts into AST nodes."""

    def __init__(self) -> None:
        """Initialize the AST builder state.

        Args: None.
        Returns: None.
        Raises: None.
        Requires (pre): None.
        Ensures (post): Builder starts with current rule index 0.
        """
        super().__init__()
        self._current_index = 0

    def _visit_optional_args(self, args_ctx: TrafficParser.ArgsContext | None) -> tuple[Expr, ...]:
        """Visit an optional args context and return a tuple of Expr nodes."""
        if args_ctx is None:
            return ()
        return self.visitArgs(args_ctx)

    def visitPolicy(self, ctx: TrafficParser.PolicyContext) -> tuple[Rule, ...]:  # noqa: N802
        """Visit a policy context, skipping any rule that contains parse errors."""
        rules: list[Rule] = []
        for idx, rule_ctx in enumerate(ctx.ruleDecl()):
            if _has_error(rule_ctx):
                continue
            self._current_index = idx
            rule = self.visitRuleDecl(rule_ctx)
            if rule is not None:
                rules.append(rule)
        return tuple(rules)

    def visitRuleDecl(self, ctx: TrafficParser.RuleDeclContext) -> Rule | None:  # noqa: N802
        """Visit a single rule declaration context."""
        rule_id = ctx.ID()
        cond_ctx = ctx.cond()
        action_ctx = ctx.action()
        if rule_id is None or cond_ctx is None or action_ctx is None:
            return None
        condition: Cond = self.visit(cond_ctx)
        action: Action = self.visitAction(action_ctx)
        return Rule(
            id=rule_id.getText(),
            index=self._current_index,
            condition=condition,
            action=action,
        )

    def visitNotCond(self, ctx: TrafficParser.NotCondContext) -> Not:  # noqa: N802
        """Visit a NOT condition."""
        return Not(operand=self.visit(ctx.cond()))

    def visitAndCond(self, ctx: TrafficParser.AndCondContext) -> And:  # noqa: N802
        """Visit an AND condition."""
        return And(left=self.visit(ctx.cond(0)), right=self.visit(ctx.cond(1)))

    def visitOrCond(self, ctx: TrafficParser.OrCondContext) -> Or:  # noqa: N802
        """Visit an OR condition."""
        return Or(left=self.visit(ctx.cond(0)), right=self.visit(ctx.cond(1)))

    def visitParenCond(self, ctx: TrafficParser.ParenCondContext) -> Cond:  # noqa: N802
        """Unwrap a parenthesized condition."""
        return self.visit(ctx.cond())

    def visitCompareCond(self, ctx: TrafficParser.CompareCondContext) -> Compare:  # noqa: N802
        """Visit a comparison condition."""
        return Compare(
            left=self.visit(ctx.expr(0)),
            op=ctx.CMP().getText(),
            right=self.visit(ctx.expr(1)),
        )

    def visitRangeCond(self, ctx: TrafficParser.RangeCondContext) -> InRange:  # noqa: N802
        """Visit an IN_RANGE condition."""
        return InRange(
            expr=self.visit(ctx.expr()),
            low=_parse_number(ctx.NUMBER(0).getText()),
            high=_parse_number(ctx.NUMBER(1).getText()),
        )

    def visitBoolCall(self, ctx: TrafficParser.BoolCallContext) -> Call:  # noqa: N802
        """Visit a boolean function call condition."""
        return Call(
            name=ctx.ID().getText(),
            args=self._visit_optional_args(ctx.args()),
        )

    def visitCallExpr(self, ctx: TrafficParser.CallExprContext) -> Call:  # noqa: N802
        """Visit a function call expression."""
        return Call(
            name=ctx.ID().getText(),
            args=self._visit_optional_args(ctx.args()),
        )

    def visitNumberExpr(self, ctx: TrafficParser.NumberExprContext) -> Number:  # noqa: N802
        """Visit a numeric literal expression."""
        return Number(value=_parse_number(ctx.NUMBER().getText()))

    def visitNameExpr(self, ctx: TrafficParser.NameExprContext) -> Name:  # noqa: N802
        """Visit a bare identifier expression."""
        return Name(value=ctx.ID().getText())

    def visitAction(self, ctx: TrafficParser.ActionContext) -> Action:  # noqa: N802
        """Visit a rule action call."""
        return Action(
            name=ctx.ID().getText(),
            args=self._visit_optional_args(ctx.args()),
        )

    def visitArgs(self, ctx: TrafficParser.ArgsContext) -> tuple[Expr, ...]:  # noqa: N802
        """Visit a comma-separated argument list."""
        return tuple(self.visit(expr) for expr in ctx.expr())


def build_policy(text: str) -> tuple[tuple[Rule, ...], tuple[SyntaxIssue, ...]]:
    """Parse DSL policy text into valid Rule AST nodes and syntax issues.

    Args: text: Source text containing zero or more DSL rules.
    Returns: Tuple of (valid Rule nodes in file order, collected SyntaxIssues).
    Raises: AssertionError if text is not a str.
    Requires (pre): text is a str.
    Ensures (post): Invalid input never crashes; rules containing syntax errors
        are skipped while valid rules in the same input are still returned.
        Empty or comment-only inputs return ((), ()).
    """
    assert isinstance(text, str)
    lexer = TrafficLexer(InputStream(text))
    tokens = CommonTokenStream(lexer)
    parser = TrafficParser(tokens)
    listener = attach_error_listener(lexer, parser)

    tokens.fill()
    if all(token.type == Token.EOF for token in tokens.tokens):
        return (), listener.issues

    tree = parser.policy()
    rules = _ASTBuilder().visitPolicy(tree)
    assert isinstance(rules, tuple)
    assert isinstance(listener.issues, tuple)
    return rules, listener.issues
