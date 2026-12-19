"""Immutable AST node dataclasses for the CityFlow-Lite policy DSL."""

from __future__ import annotations

from dataclasses import dataclass
from math import isfinite
from typing import Union


_VALID_COMPARATORS = frozenset({">", "<", ">=", "<=", "==", "!="})


def _is_finite_number(value: object) -> bool:
    """Return whether value is a finite int or float and not a bool.

    Args: value: Value to inspect.
    Returns: True if value is a finite int or float (excluding bool).
    Raises: None.
    Requires (pre): None.
    Ensures (post): Booleans and non-finite floats return False.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return isfinite(value)


def _is_nonnegative_int(value: object) -> bool:
    """Return whether value is a non-negative integer and not a bool.

    Args: value: Value to inspect.
    Returns: True if value is an int >= 0 and not a bool.
    Raises: None.
    Requires (pre): None.
    Ensures (post): Booleans and negative integers return False.
    """
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


@dataclass(frozen=True)
class Number:
    """Numeric literal expression in the DSL.

    AF: Represents the numeric constant value.
    RI: value is a finite int or float (not bool).
    Args: value: Parsed numeric literal.
    Returns: A frozen Number node.
    Raises: ValueError if value is not a finite int or float.
    Requires (pre): value is numeric and finite.
    Ensures (post): The node is immutable and satisfies its RI.
    """

    value: int | float

    def __post_init__(self) -> None:
        """Validate the numeric literal.

        Args: None.
        Returns: None.
        Raises: ValueError if value is not a finite number.
        Requires (pre): value is provided.
        Ensures (post): self._check_rep() holds.
        """
        if not _is_finite_number(self.value):
            raise ValueError("Number.value must be a finite int or float")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether value is a finite number."""
        return _is_finite_number(self.value)


@dataclass(frozen=True)
class Name:
    """Bare identifier expression in the DSL.

    AF: Represents an identifier such as a lane id, road id, or phase name.
    RI: value is a non-empty string.
    Args: value: Identifier text.
    Returns: A frozen Name node.
    Raises: ValueError if value is not a non-empty string.
    Requires (pre): value is a non-empty string.
    Ensures (post): The node is immutable and satisfies its RI.
    """

    value: str

    def __post_init__(self) -> None:
        """Validate the identifier text.

        Args: None.
        Returns: None.
        Raises: ValueError if value is empty or not a string.
        Requires (pre): value is provided.
        Ensures (post): self._check_rep() holds.
        """
        if not isinstance(self.value, str) or not self.value:
            raise ValueError("Name.value must be a non-empty string")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether value is a non-empty string."""
        return isinstance(self.value, str) and bool(self.value)


@dataclass(frozen=True)
class Call:
    """Function call expression or boolean condition in the DSL.

    AF: Represents calling function name with positional argument expressions args.
    RI: name is a non-empty string; args is a tuple of Expr nodes.
    Args: name: Function name.
    args: Iterable of argument expressions.
    Returns: A frozen Call node.
    Raises: ValueError if name is invalid or args is not iterable of Expr nodes.
    Requires (pre): args contains Expr nodes.
    Ensures (post): args is defensively copied to an immutable tuple.
    """

    name: str
    args: tuple[Expr, ...]

    def __post_init__(self) -> None:
        """Validate the function name and freeze args into a tuple.

        Args: None.
        Returns: None.
        Raises: ValueError if name is empty or args contains a non-Expr.
        Requires (pre): name and args are provided.
        Ensures (post): args is stored as a tuple and self._check_rep() holds.
        """
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Call.name must be a non-empty string")
        try:
            copied = tuple(self.args)
        except TypeError as error:
            raise ValueError("Call.args must be iterable") from error
        if any(not isinstance(arg, _EXPR_TYPES) for arg in copied):
            raise ValueError("Call.args must contain only Expr nodes")
        object.__setattr__(self, "args", copied)
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether name is non-empty and args is a tuple of Expr nodes."""
        return (
            isinstance(self.name, str)
            and bool(self.name)
            and isinstance(self.args, tuple)
            and all(isinstance(arg, _EXPR_TYPES) for arg in self.args)
        )


@dataclass(frozen=True)
class Compare:
    """Binary comparison condition in the DSL.

    AF: Represents the comparison (left op right).
    RI: left and right are Expr nodes; op is one of >, <, >=, <=, ==, !=.
    Args: left: Left-hand expression.
    op: Comparison operator symbol.
    right: Right-hand expression.
    Returns: A frozen Compare node.
    Raises: ValueError if operands or operator are invalid.
    Requires (pre): op is a valid grammar comparison token.
    Ensures (post): The node is immutable and satisfies its RI.
    """

    left: Expr
    op: str
    right: Expr

    def __post_init__(self) -> None:
        """Validate comparison operands and operator.

        Args: None.
        Returns: None.
        Raises: ValueError if left/right is not an Expr or op is unsupported.
        Requires (pre): left, op, and right are provided.
        Ensures (post): self._check_rep() holds.
        """
        if not isinstance(self.left, _EXPR_TYPES) or not isinstance(
            self.right, _EXPR_TYPES
        ):
            raise ValueError("Compare operands must be Expr nodes")
        if self.op not in _VALID_COMPARATORS:
            raise ValueError(f"Unsupported comparison operator: {self.op!r}")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether operands and operator satisfy the RI."""
        return (
            isinstance(self.left, _EXPR_TYPES)
            and isinstance(self.right, _EXPR_TYPES)
            and self.op in _VALID_COMPARATORS
        )


@dataclass(frozen=True)
class InRange:
    """Inclusive numeric range condition in the DSL.

    AF: Represents whether expr falls within [low, high].
    RI: expr is an Expr node; low and high are finite numbers.
    Args: expr: Expression whose value is tested.
    low: Lower bound literal.
    high: Upper bound literal.
    Returns: A frozen InRange node.
    Raises: ValueError if expr or bounds are invalid.
    Requires (pre): low and high are finite numeric values.
    Ensures (post): The node is immutable and satisfies its RI.
    """

    expr: Expr
    low: int | float
    high: int | float

    def __post_init__(self) -> None:
        """Validate range expression and numeric bounds.

        Args: None.
        Returns: None.
        Raises: ValueError if expr is not an Expr or bounds are not finite numbers.
        Requires (pre): expr, low, and high are provided.
        Ensures (post): self._check_rep() holds.
        """
        if not isinstance(self.expr, _EXPR_TYPES):
            raise ValueError("InRange.expr must be an Expr node")
        if not _is_finite_number(self.low) or not _is_finite_number(self.high):
            raise ValueError("InRange bounds must be finite numbers")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether expr and bounds satisfy the RI."""
        return (
            isinstance(self.expr, _EXPR_TYPES)
            and _is_finite_number(self.low)
            and _is_finite_number(self.high)
        )


@dataclass(frozen=True)
class Not:
    """Logical negation condition in the DSL.

    AF: Represents (NOT operand).
    RI: operand is a Cond node.
    Args: operand: Negated condition.
    Returns: A frozen Not node.
    Raises: ValueError if operand is not a Cond node.
    Requires (pre): operand is a valid condition node.
    Ensures (post): The node is immutable and satisfies its RI.
    """

    operand: Cond

    def __post_init__(self) -> None:
        """Validate the negated condition operand.

        Args: None.
        Returns: None.
        Raises: ValueError if operand is not a Cond node.
        Requires (pre): operand is provided.
        Ensures (post): self._check_rep() holds.
        """
        if not isinstance(self.operand, _COND_TYPES):
            raise ValueError("Not.operand must be a Cond node")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether operand is a Cond node."""
        return isinstance(self.operand, _COND_TYPES)


@dataclass(frozen=True)
class And:
    """Logical conjunction condition in the DSL.

    AF: Represents (left AND right).
    RI: left and right are Cond nodes.
    Args: left: Left operand condition.
    right: Right operand condition.
    Returns: A frozen And node.
    Raises: ValueError if either operand is not a Cond node.
    Requires (pre): left and right are valid condition nodes.
    Ensures (post): The node is immutable and satisfies its RI.
    """

    left: Cond
    right: Cond

    def __post_init__(self) -> None:
        """Validate conjunction operands.

        Args: None.
        Returns: None.
        Raises: ValueError if left or right is not a Cond node.
        Requires (pre): left and right are provided.
        Ensures (post): self._check_rep() holds.
        """
        if not isinstance(self.left, _COND_TYPES) or not isinstance(
            self.right, _COND_TYPES
        ):
            raise ValueError("And operands must be Cond nodes")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether both operands are Cond nodes."""
        return isinstance(self.left, _COND_TYPES) and isinstance(
            self.right, _COND_TYPES
        )


@dataclass(frozen=True)
class Or:
    """Logical disjunction condition in the DSL.

    AF: Represents (left OR right).
    RI: left and right are Cond nodes.
    Args: left: Left operand condition.
    right: Right operand condition.
    Returns: A frozen Or node.
    Raises: ValueError if either operand is not a Cond node.
    Requires (pre): left and right are valid condition nodes.
    Ensures (post): The node is immutable and satisfies its RI.
    """

    left: Cond
    right: Cond

    def __post_init__(self) -> None:
        """Validate disjunction operands.

        Args: None.
        Returns: None.
        Raises: ValueError if left or right is not a Cond node.
        Requires (pre): left and right are provided.
        Ensures (post): self._check_rep() holds.
        """
        if not isinstance(self.left, _COND_TYPES) or not isinstance(
            self.right, _COND_TYPES
        ):
            raise ValueError("Or operands must be Cond nodes")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether both operands are Cond nodes."""
        return isinstance(self.left, _COND_TYPES) and isinstance(
            self.right, _COND_TYPES
        )


@dataclass(frozen=True)
class Action:
    """Action call produced when a rule's condition holds.

    AF: Represents invoking action name with positional arguments args.
    RI: name is a non-empty string; args is a tuple.
    Args: name: Action name.
    args: Iterable of argument expressions (or evaluated values in interpreter).
    Returns: A frozen Action node.
    Raises: ValueError if name is invalid or args is not iterable.
    Requires (pre): args is iterable.
    Ensures (post): args is defensively copied to an immutable tuple.
    """

    name: str
    args: tuple

    def __post_init__(self) -> None:
        """Validate the action name and freeze args into a tuple.

        Args: None.
        Returns: None.
        Raises: ValueError if name is empty or args is not iterable.
        Requires (pre): name and args are provided.
        Ensures (post): args is stored as a tuple and self._check_rep() holds.
        """
        if not isinstance(self.name, str) or not self.name:
            raise ValueError("Action.name must be a non-empty string")
        try:
            copied = tuple(self.args)
        except TypeError as error:
            raise ValueError("Action.args must be iterable") from error
        object.__setattr__(self, "args", copied)
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether name is non-empty and args is a tuple."""
        return (
            isinstance(self.name, str)
            and bool(self.name)
            and isinstance(self.args, tuple)
        )


@dataclass(frozen=True)
class Rule:
    """Top-level DSL rule with its identifier and file order index.

    AF: Represents RULE id (at position index in the policy file): IF condition THEN action.
    RI: id is a non-empty string; index >= 0; condition is a Cond; action is an Action.
    Args: id: Rule identifier from the policy file.
    index: Zero-based file order index used for deterministic conflict resolution.
    condition: Root condition AST node.
    action: Action AST node.
    Returns: A frozen Rule node.
    Raises: ValueError if any field violates the rule invariants.
    Requires (pre): index is a non-negative integer.
    Ensures (post): The rule is immutable and satisfies its RI.
    """

    id: str
    index: int
    condition: Cond
    action: Action

    def __post_init__(self) -> None:
        """Validate rule metadata and child AST nodes.

        Args: None.
        Returns: None.
        Raises: ValueError if any field has an invalid type or value.
        Requires (pre): id, index, condition, and action are provided.
        Ensures (post): self._check_rep() holds.
        """
        if not isinstance(self.id, str) or not self.id:
            raise ValueError("Rule.id must be a non-empty string")
        if not _is_nonnegative_int(self.index):
            raise ValueError("Rule.index must be a non-negative integer")
        if not isinstance(self.condition, _COND_TYPES):
            raise ValueError("Rule.condition must be a Cond node")
        if not isinstance(self.action, Action):
            raise ValueError("Rule.action must be an Action node")
        assert self._check_rep()

    def _check_rep(self) -> bool:
        """Return whether all rule fields satisfy the RI."""
        return (
            isinstance(self.id, str)
            and bool(self.id)
            and _is_nonnegative_int(self.index)
            and isinstance(self.condition, _COND_TYPES)
            and isinstance(self.action, Action)
        )


Expr = Union[Call, Number, Name]
Cond = Union[Not, And, Or, Compare, InRange, Call]

_EXPR_TYPES = (Call, Number, Name)
_COND_TYPES = (Not, And, Or, Compare, InRange, Call)
