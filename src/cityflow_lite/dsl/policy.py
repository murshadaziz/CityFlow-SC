"""Rule ownership resolution and semantic policy validation helpers."""

from __future__ import annotations

from collections.abc import Iterable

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
from cityflow_lite.dsl.interpreter import _ACTION_ARITIES
from cityflow_lite.roadnet import RoadNet


_LANE_FUNCTIONS = frozenset({"waiting"})
_ROAD_FUNCTIONS = frozenset({"avg_speed", "vehicle_count", "density"})
_INTERSECTION_FUNCTIONS = frozenset({"phase_time", "emergency_vehicle_near"})


def rule_owner(rule: Rule, roadnet: RoadNet) -> str:
    """Resolve the single intersection that owns a DSL rule (decision 4).

    A rule is owned by the first argument of its action if that argument is an
    intersection id, otherwise by the end intersection of its first road argument.

    Args: rule: Parsed Rule AST node.
    roadnet: Road network containing known intersections and roads.
    Returns: The owning intersection identifier.
    Raises: ValueError if no owning intersection can be resolved;
        AssertionError if rule or roadnet violates its invariant.
    Requires (pre): rule is a valid Rule and roadnet is a valid RoadNet.
    Ensures (post): The returned id exists in roadnet.get_intersections().
    """
    assert isinstance(rule, Rule) and rule._check_rep()
    assert isinstance(roadnet, RoadNet) and roadnet._check_rep()

    intersections = roadnet.get_intersections()
    roads = roadnet.get_roads()
    if rule.action.args and isinstance(rule.action.args[0], Name):
        first = rule.action.args[0].value
        if first in intersections:
            owner = first
            assert owner in intersections
            return owner
        if first in roads:
            owner = roads[first].get_endpoints()[1]
            assert owner in intersections
            return owner

    for arg in rule.action.args:
        if isinstance(arg, Name) and arg.value in roads:
            owner = roads[arg.value].get_endpoints()[1]
            assert owner in intersections
            return owner

    raise ValueError(f"cannot determine owner intersection for rule '{rule.id}'")


def _phase_names_for_intersection(roadnet: RoadNet, intersection_id: str) -> set[str]:
    """Return valid phase names (configured or PHASE_<i> fallback) plus EMERGENCY_GREEN."""
    intersection = roadnet.get_intersection(intersection_id)
    phases = intersection.get_traffic_light().get_lightphases()
    names = {
        str(phase.get("name", f"PHASE_{idx}"))
        for idx, phase in enumerate(phases)
    }
    names.add("EMERGENCY_GREEN")
    return names


def _validate_call(
    rule_id: str,
    owner: str | None,
    call: Call,
    lane_ids: set[str],
    road_ids: set[str],
    intersection_ids: set[str],
    problems: list[str],
) -> None:
    """Validate a telemetry builtin call node against known network ids."""
    name = call.name
    if name in _LANE_FUNCTIONS:
        if len(call.args) != 1 or not isinstance(call.args[0], Name):
            problems.append(f"rule '{rule_id}': '{name}' expects 1 lane identifier argument")
        elif call.args[0].value not in lane_ids:
            problems.append(f"rule '{rule_id}': unknown lane id '{call.args[0].value}'")
        return
    if name in _ROAD_FUNCTIONS:
        if len(call.args) != 1 or not isinstance(call.args[0], Name):
            problems.append(f"rule '{rule_id}': '{name}' expects 1 road identifier argument")
        elif call.args[0].value not in road_ids:
            problems.append(f"rule '{rule_id}': unknown road id '{call.args[0].value}'")
        return
    if name in _INTERSECTION_FUNCTIONS:
        if len(call.args) != 1 or not isinstance(call.args[0], Name):
            problems.append(
                f"rule '{rule_id}': '{name}' expects 1 intersection identifier argument"
            )
            return
        target = call.args[0].value
        if target not in intersection_ids:
            problems.append(f"rule '{rule_id}': unknown intersection id '{target}'")
        elif owner is not None and target != owner:
            problems.append(
                f"rule '{rule_id}': '{name}({target})' does not match owner intersection '{owner}'"
            )
        return
    problems.append(f"rule '{rule_id}': unknown function '{name}'")


def _validate_expr(
    rule_id: str,
    owner: str | None,
    expr: Expr,
    lane_ids: set[str],
    road_ids: set[str],
    intersection_ids: set[str],
    problems: list[str],
) -> None:
    """Recursively validate expressions nested inside a rule condition."""
    if isinstance(expr, Call):
        _validate_call(rule_id, owner, expr, lane_ids, road_ids, intersection_ids, problems)


def _validate_cond(
    rule_id: str,
    owner: str | None,
    cond: Cond,
    lane_ids: set[str],
    road_ids: set[str],
    intersection_ids: set[str],
    problems: list[str],
) -> None:
    """Recursively validate a rule condition tree against known network ids."""
    if isinstance(cond, Not):
        _validate_cond(rule_id, owner, cond.operand, lane_ids, road_ids, intersection_ids, problems)
    elif isinstance(cond, (And, Or)):
        _validate_cond(rule_id, owner, cond.left, lane_ids, road_ids, intersection_ids, problems)
        _validate_cond(rule_id, owner, cond.right, lane_ids, road_ids, intersection_ids, problems)
    elif isinstance(cond, Compare):
        _validate_expr(rule_id, owner, cond.left, lane_ids, road_ids, intersection_ids, problems)
        _validate_expr(rule_id, owner, cond.right, lane_ids, road_ids, intersection_ids, problems)
    elif isinstance(cond, InRange):
        _validate_expr(rule_id, owner, cond.expr, lane_ids, road_ids, intersection_ids, problems)
    elif isinstance(cond, Call):
        _validate_call(rule_id, owner, cond, lane_ids, road_ids, intersection_ids, problems)


def _validate_action(
    rule_id: str,
    action: Action,
    roadnet: RoadNet,
    road_ids: set[str],
    intersection_ids: set[str],
    problems: list[str],
) -> None:
    """Validate an action's name, arity, target ids, and phase names."""
    expected_arity = _ACTION_ARITIES.get(action.name)
    if expected_arity is None:
        problems.append(f"rule '{rule_id}': unknown action '{action.name}'")
        return
    if len(action.args) != expected_arity:
        problems.append(
            f"rule '{rule_id}': action '{action.name}' expects {expected_arity} "
            f"argument(s), got {len(action.args)}"
        )
        return

    if action.name == "reroute":
        for arg in action.args:
            if not isinstance(arg, Name):
                problems.append(f"rule '{rule_id}': reroute arguments must be road ids")
            elif arg.value not in road_ids:
                problems.append(f"rule '{rule_id}': unknown road id '{arg.value}'")
        return

    target = action.args[0]
    if not isinstance(target, Name):
        problems.append(
            f"rule '{rule_id}': action '{action.name}' first argument must be an intersection id"
        )
        return
    if target.value not in intersection_ids:
        problems.append(f"rule '{rule_id}': unknown intersection id '{target.value}'")
        return

    if action.name == "set_phase":
        phase_arg = action.args[1]
        if not isinstance(phase_arg, Name):
            problems.append(f"rule '{rule_id}': set_phase expects a phase name")
        elif phase_arg.value not in _phase_names_for_intersection(roadnet, target.value):
            problems.append(
                f"rule '{rule_id}': unknown phase '{phase_arg.value}' "
                f"for intersection '{target.value}'"
            )
    elif action.name in {"extend_green", "set_cycle"} and not isinstance(action.args[1], Number):
        problems.append(
            f"rule '{rule_id}': action '{action.name}' second argument must be a number"
        )


def validate_policy(rules: Iterable[Rule], roadnet: RoadNet) -> list[str]:
    """Validate parsed DSL rules against a road network.

    Checks that each rule's owner intersection resolves, every referenced lane,
    road, intersection, and phase exists, builtin/action names and arities are
    supported, and intersection-scoped queries match the rule's owner.

    Args: rules: Iterable of parsed Rule AST nodes.
    roadnet: Road network to validate against.
    Returns: A list of human-readable problem strings (empty when all rules are valid).
    Raises: AssertionError if roadnet or any item in rules violates its invariant.
    Requires (pre): roadnet is a valid RoadNet and rules contains valid Rule objects.
    Ensures (post): Returns a list of strings without mutating rules or roadnet.
    """
    assert isinstance(roadnet, RoadNet) and roadnet._check_rep()
    rule_tuple = tuple(rules)
    assert all(isinstance(rule, Rule) and rule._check_rep() for rule in rule_tuple)

    roads = roadnet.get_roads()
    road_ids = set(roads)
    lane_ids = {
        lane.get_lane_id()
        for road in roads.values()
        for lane in road.get_lanes()
    }
    intersection_ids = set(roadnet.get_intersections())

    problems: list[str] = []
    for rule in rule_tuple:
        owner: str | None
        try:
            owner = rule_owner(rule, roadnet)
        except ValueError as error:
            owner = None
            problems.append(str(error))

        _validate_cond(
            rule.id, owner, rule.condition, lane_ids, road_ids, intersection_ids, problems
        )
        _validate_action(
            rule.id, rule.action, roadnet, road_ids, intersection_ids, problems
        )

    assert isinstance(problems, list) and all(isinstance(item, str) for item in problems)
    return problems
