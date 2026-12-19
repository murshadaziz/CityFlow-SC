"""Pure interpreter evaluating DSL Rule ASTs against immutable telemetry."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Any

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
from cityflow_lite.dto import TelemetryRecord


class DSLRuntimeError(Exception):
    """Raised when a DSL rule cannot be evaluated against a telemetry record."""


_ACTION_ARITIES: Mapping[str, int] = {
    "set_phase": 2,
    "extend_green": 2,
    "next_phase": 1,
    "skip_phase": 1,
    "set_cycle": 2,
    "reroute": 2,
}


def _is_number(value: object) -> bool:
    """Return whether value is an int or float and not a bool."""
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _require_one_id(name: str, args: tuple[Expr, ...], telemetry: TelemetryRecord) -> str:
    """Evaluate a single string identifier argument for a telemetry builtin."""
    if len(args) != 1:
        raise DSLRuntimeError(f"function '{name}' expects 1 argument, got {len(args)}")
    value = _eval_expr(args[0], telemetry)
    if not isinstance(value, str):
        raise DSLRuntimeError(f"function '{name}' expects an identifier argument")
    return value


def _lookup(mapping: Mapping[str, Any], key: str, kind: str) -> Any:
    """Look up key in a telemetry mapping or raise DSLRuntimeError."""
    if key not in mapping:
        raise DSLRuntimeError(f"unknown {kind} id: '{key}'")
    return mapping[key]


def _eval_call(node: Call, telemetry: TelemetryRecord) -> Any:
    """Evaluate a telemetry builtin function call."""
    name = node.name
    if name == "waiting":
        lane_id = _require_one_id(name, node.args, telemetry)
        return _lookup(telemetry.lane_waiting, lane_id, "lane")
    if name == "avg_speed":
        road_id = _require_one_id(name, node.args, telemetry)
        return _lookup(telemetry.road_avg_speed, road_id, "road")
    if name == "vehicle_count":
        road_id = _require_one_id(name, node.args, telemetry)
        return _lookup(telemetry.road_vehicle_count, road_id, "road")
    if name == "density":
        road_id = _require_one_id(name, node.args, telemetry)
        return _lookup(telemetry.road_density, road_id, "road")
    if name == "phase_time":
        intersection_id = _require_one_id(name, node.args, telemetry)
        if intersection_id != telemetry.intersection_id:
            raise DSLRuntimeError(
                f"phase_time only supports record intersection "
                f"'{telemetry.intersection_id}', got '{intersection_id}'"
            )
        return telemetry.phase_time
    if name == "emergency_vehicle_near":
        intersection_id = _require_one_id(name, node.args, telemetry)
        if intersection_id != telemetry.intersection_id:
            raise DSLRuntimeError(
                f"emergency_vehicle_near only supports record intersection "
                f"'{telemetry.intersection_id}', got '{intersection_id}'"
            )
        return telemetry.emergency_near
    raise DSLRuntimeError(f"unknown function: '{name}'")


def _eval_expr(node: Expr, telemetry: TelemetryRecord) -> Any:
    """Evaluate a DSL expression node to a plain Python value."""
    if isinstance(node, Number):
        return node.value
    if isinstance(node, Name):
        if node.value == "time_of_day":
            return telemetry.time_of_day
        return node.value
    if isinstance(node, Call):
        return _eval_call(node, telemetry)
    raise DSLRuntimeError(f"unsupported expression node: {type(node).__name__}")


def _eval_compare(node: Compare, telemetry: TelemetryRecord) -> bool:
    """Evaluate a binary comparison condition."""
    left = _eval_expr(node.left, telemetry)
    right = _eval_expr(node.right, telemetry)
    if node.op in {">", "<", ">=", "<="}:
        if not (_is_number(left) and _is_number(right)):
            raise DSLRuntimeError(
                f"operator '{node.op}' requires numeric operands, "
                f"got {type(left).__name__} and {type(right).__name__}"
            )
    elif isinstance(left, bool) != isinstance(right, bool):
        raise DSLRuntimeError(
            f"operator '{node.op}' cannot compare bool with {type(right if isinstance(left, bool) else left).__name__}"
        )

    if node.op == ">":
        return left > right
    if node.op == "<":
        return left < right
    if node.op == ">=":
        return left >= right
    if node.op == "<=":
        return left <= right
    if node.op == "==":
        return left == right
    if node.op == "!=":
        return left != right
    raise DSLRuntimeError(f"unknown comparison operator: '{node.op}'")


def _eval_cond(node: Cond, telemetry: TelemetryRecord) -> bool:
    """Evaluate a DSL condition node to a boolean."""
    if isinstance(node, Not):
        return not _eval_cond(node.operand, telemetry)
    if isinstance(node, And):
        return _eval_cond(node.left, telemetry) and _eval_cond(node.right, telemetry)
    if isinstance(node, Or):
        return _eval_cond(node.left, telemetry) or _eval_cond(node.right, telemetry)
    if isinstance(node, Compare):
        return _eval_compare(node, telemetry)
    if isinstance(node, InRange):
        value = _eval_expr(node.expr, telemetry)
        if not _is_number(value):
            raise DSLRuntimeError(
                f"IN_RANGE requires a numeric expression, got {type(value).__name__}"
            )
        return node.low <= value <= node.high
    if isinstance(node, Call):
        result = _eval_call(node, telemetry)
        if not isinstance(result, bool):
            raise DSLRuntimeError(
                f"function '{node.name}' does not return a boolean"
            )
        return result
    raise DSLRuntimeError(f"unsupported condition node: {type(node).__name__}")


def _eval_action(node: Action, telemetry: TelemetryRecord) -> Action:
    """Validate an action call and evaluate its argument expressions."""
    expected_arity = _ACTION_ARITIES.get(node.name)
    if expected_arity is None:
        raise DSLRuntimeError(f"unknown action: '{node.name}'")
    if len(node.args) != expected_arity:
        raise DSLRuntimeError(
            f"action '{node.name}' expects {expected_arity} argument(s), "
            f"got {len(node.args)}"
        )
    evaluated_args = tuple(_eval_expr(arg, telemetry) for arg in node.args)
    return Action(name=node.name, args=evaluated_args)


def evaluate(rule: Rule, telemetry: TelemetryRecord) -> Action | None:
    """Evaluate a DSL rule against one immutable telemetry record.

    Args: rule: Parsed Rule AST node to evaluate.
    telemetry: Immutable network-wide telemetry snapshot for one intersection.
    Returns: An Action with evaluated plain arguments if the rule condition is
        true, otherwise None. Never mutates telemetry or simulator state.
    Raises: AssertionError if rule or telemetry is invalid; DSLRuntimeError for
        unknown functions/actions, unknown lane/road ids, wrong-scope intersection
        queries, wrong argument counts, or incompatible operand types.
    Requires (pre): rule is a valid Rule and telemetry is a valid TelemetryRecord.
    Ensures (post): Returns None or an Action whose name is a supported action.
    """
    assert isinstance(rule, Rule) and rule._check_rep()
    assert isinstance(telemetry, TelemetryRecord) and telemetry._check_rep()
    if not _eval_cond(rule.condition, telemetry):
        return None
    action = _eval_action(rule.action, telemetry)
    assert isinstance(action, Action) and action._check_rep()
    return action
