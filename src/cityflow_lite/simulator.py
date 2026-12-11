"""Deterministic traffic simulation with scheduled flows and road movement."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
import json
from math import isfinite
from pathlib import Path
import random
from types import MappingProxyType

from .dto import TelemetryRecord
from .roadnet import Lane, RoadNet
from .vehicle import Vehicle, next_speed


_TIME_EPSILON = 1e-9


@dataclass(slots=True)
class _Flow:
    """Mutable schedule state for one validated vehicle flow."""

    route: tuple[str, ...]
    template: Vehicle
    interval: float
    start_time: float
    end_time: float
    compatible_lanes: tuple[int, ...]
    next_sequence: int = 0


@dataclass(frozen=True, slots=True)
class _PendingSpawn:
    """One scheduled vehicle waiting for entry capacity."""

    flow_index: int
    sequence: int
    scheduled_time: float
    lane_index: int

    @property
    def vehicle_id(self) -> str:
        """Return the deterministic identifier for this scheduled vehicle."""
        return f"flow_{self.flow_index}_{self.sequence}"


@dataclass(slots=True)
class _VehicleState:
    """One active vehicle's immutable state and route progress."""

    vehicle: Vehicle
    route: tuple[str, ...]
    route_index: int
    lane_key: tuple[str, int]


@dataclass(slots=True)
class _SignalState:
    """Current fixed-time phase and elapsed phase time for one intersection."""

    phase_index: int = 0
    phase_elapsed: float = 0.0


class Simulator:
    """Simulate scheduled vehicles, fixed-time signals, and road movement.

    AF: Represents simulation time, signal phases, flow schedules, pending
    vehicles, active vehicles positioned on lanes, and completed vehicles.
    RI: Every active vehicle occurs in exactly one lane; lane capacities and
    bumper separation hold; each vehicle follows a valid route; signal phases
    and flow schedules are valid; simulation time is finite and non-negative.
    Vehicle.position is its front-bumper distance from the road start.

    Args: roadnet: Valid immutable road network.
    flows: CityFlow-style flow objects or a path to a JSON array of flows.
    config: Simulation settings or a path to a JSON object; interval, start_hour,
        and seed default to 1.0 seconds, 6.0 hours, and zero.
    Returns: An initialized simulator with time zero.
    Raises: ValueError for invalid configuration, flows, or unsupported initial
        lane occupancy; OSError if a JSON input file cannot be read.
    Requires (pre): roadnet satisfies its representation invariant.
    Ensures (post): The simulator's state satisfies its RI; vehicles scheduled
        at time zero are spawned or held pending.
    """

    def __init__(
        self,
        roadnet: RoadNet,
        flows: Sequence[Mapping[str, object]] | str | Path,
        config: Mapping[str, object] | str | Path,
    ) -> None:
        assert isinstance(roadnet, RoadNet) and roadnet._check_rep()
        self._roadnet = roadnet
        config_data = self._read_source(config, "config")
        if not isinstance(config_data, Mapping):
            raise ValueError("config must be a JSON object or mapping")
        self._dt = self._number(config_data.get("interval", 1.0), "config.interval")
        if self._dt <= 0:
            raise ValueError("config.interval must be positive")
        self._start_hour = self._number(
            config_data.get("start_hour", 6.0), "config.start_hour"
        )
        seed = config_data.get("seed", 0)
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValueError("config.seed must be an integer")
        self._random = random.Random(seed)
        self._time = 0.0
        self._step = 0
        self._roads = roadnet.get_roads()
        self._intersections = roadnet.get_intersections()
        self._signals = {
            intersection_id: _SignalState()
            for intersection_id in self._intersections
        }
        movement_indices: dict[tuple[str, str, str], list[int]] = {}
        for intersection_id, intersection in self._intersections.items():
            for link_index, link in enumerate(intersection.get_road_links()):
                key = (intersection_id, link.start_road, link.end_road)
                movement_indices.setdefault(key, []).append(link_index)
        self._movement_indices = {
            key: tuple(indices) for key, indices in movement_indices.items()
        }
        self._lane_definitions: dict[tuple[str, int], Lane] = {}
        self._lane_keys_by_road: dict[str, tuple[tuple[str, int], ...]] = {}
        self._lane_id_to_key: dict[str, tuple[str, int]] = {}
        self._lane_vehicles: dict[tuple[str, int], list[_VehicleState]] = {}
        for road_id, road in self._roads.items():
            lane_keys: list[tuple[str, int]] = []
            for lane_index, lane in enumerate(road.get_lanes()):
                if lane.get_vehicles():
                    raise ValueError(
                        "simulator initialization requires empty roadnet lanes"
                    )
                if lane.get_lane_id() in self._lane_id_to_key:
                    raise ValueError(
                        f"duplicate lane id in road network: {lane.get_lane_id()}"
                    )
                lane_key = (road_id, lane_index)
                self._lane_definitions[lane_key] = lane
                self._lane_id_to_key[lane.get_lane_id()] = lane_key
                self._lane_vehicles[lane_key] = []
                lane_keys.append(lane_key)
            self._lane_keys_by_road[road_id] = tuple(lane_keys)

        flow_data = self._read_source(flows, "flows")
        if not isinstance(flow_data, Sequence) or isinstance(
            flow_data, (str, bytes, bytearray)
        ):
            raise ValueError("flows must be an array or a path to a JSON array")
        self._flows = self._parse_flows(flow_data)
        self._pending_spawns: list[_PendingSpawn] = []
        self._active_vehicles: dict[str, _VehicleState] = {}
        self._finished_vehicles: dict[str, Vehicle] = {}
        self._step = 0
        self._schedule_due_spawns(self._time)
        self._release_pending_spawns()
        assert self._check_rep()

    @staticmethod
    def _read_source(
        source: Mapping[str, object] | Sequence[object] | str | Path,
        label: str,
    ) -> object:
        """Return a supplied data structure or parse it from a JSON path.

        Args: source: JSON-compatible mapping/sequence or file path.
        label: Name used in malformed-JSON errors.
        Returns: The supplied object or parsed JSON value.
        Raises: ValueError for malformed JSON; OSError if the path cannot be read.
        Requires (pre): source is an accepted source type.
        Ensures (post): File-backed sources are returned as parsed JSON.
        """
        if isinstance(source, (str, Path)):
            try:
                return json.loads(Path(source).read_text(encoding="utf-8"))
            except json.JSONDecodeError as error:
                raise ValueError(f"{label} file contains malformed JSON") from error
        return source

    @staticmethod
    def _number(value: object, field: str) -> float:
        """Convert a finite JSON numeric value to float.

        Args: value: Candidate numeric input.
        field: Field name used in validation errors.
        Returns: The finite float value.
        Raises: ValueError if value is not a finite number.
        Requires (pre): value is an external configuration value.
        Ensures (post): The returned value is finite.
        """
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ValueError(f"{field} must be a number")
        try:
            result = float(value)
        except OverflowError as error:
            raise ValueError(f"{field} must be finite") from error
        if not isfinite(result):
            raise ValueError(f"{field} must be finite")
        return result

    @staticmethod
    def _object(value: object, field: str) -> Mapping[str, object]:
        """Require a mapping value.

        Args: value: Candidate object.
        field: Field name used in validation errors.
        Returns: The mapping value.
        Raises: ValueError if value is not a mapping.
        Requires (pre): value is an external flow or config value.
        Ensures (post): The result supports string-key lookup.
        """
        if not isinstance(value, Mapping):
            raise ValueError(f"{field} must be an object")
        return value

    @staticmethod
    def _required(
        data: Mapping[str, object], name: str, field: str
    ) -> object:
        """Return a required mapping field.

        Args: data: Mapping to inspect.
        name: Required field name.
        field: Parent field path used in the error.
        Returns: The requested value.
        Raises: ValueError if the field is missing.
        Requires (pre): data is a mapping.
        Ensures (post): The result is the value for name.
        """
        if name not in data:
            raise ValueError(f"{field} is missing required field {name!r}")
        return data[name]

    def _parse_flows(
        self, flow_data: Sequence[object]
    ) -> list[_Flow]:
        """Validate flow definitions and make internal schedule state.

        Args: flow_data: Sequence of external flow objects.
        Returns: Parsed flow schedules.
        Raises: ValueError for missing fields, invalid values, unknown roads,
            or disconnected route entries.
        Requires (pre): The road network and lane indexes are initialized.
        Ensures (post): Every flow route follows existing road links.
        """
        parsed: list[_Flow] = []
        for flow_index, raw_flow in enumerate(flow_data):
            field = f"flows[{flow_index}]"
            flow = self._object(raw_flow, field)
            raw_route = self._required(flow, "route", field)
            if not isinstance(raw_route, Sequence) or isinstance(
                raw_route, (str, bytes, bytearray)
            ):
                raise ValueError(f"{field}.route must be an array of road ids")
            route_ids = tuple(raw_route)
            if not route_ids or any(not isinstance(road_id, str) for road_id in route_ids):
                raise ValueError(f"{field}.route must contain road ids")
            for road_id in route_ids:
                if road_id not in self._roads:
                    raise ValueError(f"{field}.route references unknown road {road_id!r}")
                if not self._lane_keys_by_road[road_id]:
                    raise ValueError(f"{field}.route road {road_id!r} has no lanes")
            for start, end in zip(route_ids, route_ids[1:]):
                intersection_id = self._roads[start].end_intersection
                if (
                    self._roads[end].start_intersection != intersection_id
                    or (intersection_id, start, end) not in self._movement_indices
                ):
                    raise ValueError(
                        f"{field}.route has no road link from {start!r} to {end!r}"
                    )

            vehicle_data = self._object(
                self._required(flow, "vehicle", field), f"{field}.vehicle"
            )

            def vehicle_number(
                camel_name: str,
                snake_name: str,
                default: object | None = None,
            ) -> float:
                value = vehicle_data.get(camel_name, vehicle_data.get(snake_name, default))
                if value is None:
                    raise ValueError(f"{field}.vehicle is missing {camel_name!r}")
                result = self._number(value, f"{field}.vehicle.{camel_name}")
                if result < 0:
                    raise ValueError(f"{field}.vehicle.{camel_name} must be non-negative")
                return result

            length = vehicle_number("length", "length")
            max_speed = vehicle_number("maxSpeed", "max_speed")
            min_gap = vehicle_number("minGap", "min_gap")
            headway = vehicle_number("headway", "headway", 1.0)
            max_pos_acc = vehicle_number("maxPosAcc", "max_pos_acc")
            max_neg_acc = vehicle_number("maxNegAcc", "max_neg_acc")
            initial_speed = vehicle_number("speed", "speed", 0.0)
            emergency = flow.get("emergency", vehicle_data.get("emergency", False))
            if not isinstance(emergency, bool):
                raise ValueError(f"{field}.emergency must be a boolean")

            interval = self._number(
                self._required(flow, "interval", field), f"{field}.interval"
            )
            start_time = self._number(
                self._required(flow, "startTime", field), f"{field}.startTime"
            )
            end_time = self._number(
                self._required(flow, "endTime", field), f"{field}.endTime"
            )
            if interval <= 0:
                raise ValueError(f"{field}.interval must be positive")
            if start_time < 0:
                raise ValueError(f"{field}.startTime must be non-negative")
            if end_time < 0 and end_time != -1:
                raise ValueError(f"{field}.endTime must be -1 or non-negative")
            if end_time != -1 and end_time < start_time:
                raise ValueError(f"{field}.endTime must not precede startTime")
            if initial_speed > max_speed:
                raise ValueError(f"{field}.vehicle.speed exceeds maxSpeed")
            if length <= 0:
                raise ValueError(f"{field}.vehicle.length must be positive")

            try:
                template = Vehicle(
                    id=f"flow_{flow_index}_template",
                    position=length,
                    speed=initial_speed,
                    max_speed=max_speed,
                    length=length,
                    min_gap=min_gap,
                    headway=headway,
                    max_pos_acc=max_pos_acc,
                    max_neg_acc=max_neg_acc,
                    emergency=emergency,
                    spawn_time=start_time,
                )
            except AssertionError as error:
                raise ValueError(f"{field}.vehicle parameters are invalid") from error
            compatible_lanes = self._compatible_start_lanes(route_ids, length, field)
            parsed.append(
                _Flow(
                    route=route_ids,
                    template=template,
                    interval=interval,
                    start_time=start_time,
                    end_time=end_time,
                    compatible_lanes=compatible_lanes,
                )
            )
        return parsed

    def _compatible_start_lanes(
        self, route_ids: tuple[str, ...], vehicle_length: float, field: str
    ) -> tuple[int, ...]:
        """Find first-road lanes whose mapped route lanes fit the vehicle.

        Args: route_ids: Validated ordered road route.
        vehicle_length: Vehicle length to fit on each mapped lane.
        field: Flow field prefix for errors.
        Returns: Compatible lane indexes on the first road.
        Raises: ValueError if no initial lane can fit the full route.
        Requires (pre): Route roads have lanes and links are valid.
        Ensures (post): Each returned index maps to fitting lanes along route.
        """
        first_lanes = self._lane_keys_by_road[route_ids[0]]
        candidates: list[int] = []
        for start_index in range(len(first_lanes)):
            lane_index = start_index
            fits = True
            for road_id in route_ids:
                road_lanes = self._lane_keys_by_road[road_id]
                lane_index %= len(road_lanes)
                lane = self._lane_definitions[road_lanes[lane_index]]
                if lane.get_length() < vehicle_length:
                    fits = False
                    break
            if fits:
                candidates.append(start_index)
        if not candidates:
            raise ValueError(
                f"{field}.route has no lane sequence that fits its vehicle"
            )
        return tuple(candidates)

    def _schedule_due_spawns(self, through_time: float) -> None:
        """Queue all scheduled flow vehicles due through a simulation time.

        Args: through_time: Inclusive simulation-time boundary.
        Returns: None.
        Raises: None.
        Requires (pre): Flow definitions and pending queue are initialized.
        Ensures (post): Every eligible due vehicle is queued exactly once.
        """
        for flow_index, flow in enumerate(self._flows):
            while True:
                scheduled_time = flow.start_time + flow.next_sequence * flow.interval
                if scheduled_time > through_time + _TIME_EPSILON:
                    break
                if flow.end_time != -1 and scheduled_time > flow.end_time + _TIME_EPSILON:
                    break
                lane_index = self._random.choice(flow.compatible_lanes)
                self._pending_spawns.append(
                    _PendingSpawn(
                        flow_index,
                        flow.next_sequence,
                        scheduled_time,
                        lane_index,
                    )
                )
                flow.next_sequence += 1

    def _can_insert(
        self,
        lane_key: tuple[str, int],
        vehicle: Vehicle,
        position: float,
        moving_state: _VehicleState | None = None,
    ) -> bool:
        """Check lane capacity and bumper separation for an insertion.

        Args: lane_key: Destination road and lane index.
        vehicle: Vehicle entering the lane.
        position: Front-bumper position at insertion.
        Returns: Whether insertion preserves lane capacity and non-overlap.
        Raises: None.
        Requires (pre): lane_key identifies an initialized lane.
        Ensures (post): Simulator state is unchanged.
        """
        lane = self._lane_definitions[lane_key]
        occupants = [
            occupant
            for occupant in self._lane_vehicles[lane_key]
            if occupant is not moving_state
        ]
        if len(occupants) >= lane.get_capacity():
            return False
        if position < vehicle.length or position > lane.get_length():
            return False
        rear = position - vehicle.length
        for occupant in occupants:
            occupant_front = occupant.vehicle.position
            occupant_rear = occupant_front - occupant.vehicle.length
            if rear < occupant_front and occupant_rear < position:
                return False
        return True

    def _link_is_open(self, start_road: str, end_road: str) -> bool:
        """Return whether the current phase permits a road-link crossing.

        Args: start_road: Road the vehicle is leaving.
        end_road: Next road in its route.
        Returns: Whether at least one matching link is open at this time.
        Raises: None.
        Requires (pre): The road pair is a validated route movement.
        Ensures (post): Signal state is unchanged.
        """
        intersection_id = self._roads[start_road].end_intersection
        indices = self._movement_indices.get(
            (intersection_id, start_road, end_road), ()
        )
        if not indices:
            return False
        phases = self._intersections[intersection_id].traffic_light.lightphases
        if not phases:
            return True
        phase = phases[self._signals[intersection_id].phase_index]
        available = phase["availableRoadLinks"]
        return any(index in available for index in indices)

    def _advance_signals(self) -> None:
        """Advance each signal by one step, carrying time across phase changes.

        Args: None.
        Returns: None.
        Raises: None.
        Requires (pre): Every signal state references an intersection phase.
        Ensures (post): Phase elapsed time is less than the active phase duration.
        """
        for intersection_id, state in self._signals.items():
            phases = self._intersections[intersection_id].traffic_light.lightphases
            if not phases:
                continue
            state.phase_elapsed += self._dt
            while True:
                duration = float(phases[state.phase_index]["time"])
                if state.phase_elapsed + _TIME_EPSILON < duration:
                    break
                state.phase_elapsed = max(0.0, state.phase_elapsed - duration)
                state.phase_index = (state.phase_index + 1) % len(phases)

    def _phase_name(self, intersection_id: str) -> str:
        """Return the active phase's configured name or a stable fallback.

        Args: intersection_id: Identifier of the signal's intersection.
        Returns: Phase name, or UNSIGNALIZED / PHASE_<index>.
        Raises: None.
        Requires (pre): intersection_id is a known intersection id.
        Ensures (post): Signal state is unchanged.
        """
        phases = self._intersections[intersection_id].traffic_light.lightphases
        if not phases:
            return "UNSIGNALIZED"
        phase = phases[self._signals[intersection_id].phase_index]
        name = phase.get("name")
        if isinstance(name, str):
            return name
        return f"PHASE_{self._signals[intersection_id].phase_index}"

    def _release_pending_spawns(self) -> None:
        """Insert due vehicles wherever their chosen start lane has room.

        Args: None.
        Returns: None.
        Raises: None.
        Requires (pre): Pending spawns and flow schedules are initialized.
        Ensures (post): Successful spawns leave the pending queue and occupy one lane.
        """
        remaining: list[_PendingSpawn] = []
        for pending in self._pending_spawns:
            flow = self._flows[pending.flow_index]
            lane_key = self._lane_keys_by_road[flow.route[0]][pending.lane_index]
            vehicle = replace(
                flow.template,
                id=pending.vehicle_id,
                position=flow.template.length,
                spawn_time=pending.scheduled_time,
                finish_time=None,
            )
            if not self._can_insert(lane_key, vehicle, vehicle.length):
                remaining.append(pending)
                continue
            state = _VehicleState(vehicle, flow.route, 0, lane_key)
            self._lane_vehicles[lane_key].append(state)
            self._active_vehicles[vehicle.id] = state
        self._pending_spawns = remaining

    def _advance_vehicle(self, state: _VehicleState, finish_time: float) -> None:
        """Move a boundary vehicle to its next route road or finish it.

        Args: state: Vehicle positioned at the end of its current road.
        finish_time: Time at the end of this simulation step.
        Returns: None.
        Raises: None.
        Requires (pre): state is active and at or beyond its lane endpoint.
        Ensures (post): The vehicle remains on one valid lane or is completed.
        """
        road_id, lane_index = state.lane_key
        lane_length = self._lane_definitions[state.lane_key].get_length()
        assert state.vehicle.position >= lane_length
        if state.route_index == len(state.route) - 1:
            self._lane_vehicles[state.lane_key].remove(state)
            del self._active_vehicles[state.vehicle.id]
            self._finished_vehicles[state.vehicle.id] = replace(
                state.vehicle,
                position=lane_length,
                finish_time=finish_time,
            )
            return

        next_road_id = state.route[state.route_index + 1]
        if not self._link_is_open(road_id, next_road_id):
            state.vehicle = replace(state.vehicle, position=lane_length, speed=0.0)
            return
        next_lanes = self._lane_keys_by_road[next_road_id]
        next_lane_index = lane_index % len(next_lanes)
        next_lane_key = next_lanes[next_lane_index]
        next_position = state.vehicle.length
        if not self._can_insert(
            next_lane_key,
            state.vehicle,
            next_position,
            moving_state=state,
        ):
            state.vehicle = replace(
                state.vehicle,
                position=lane_length,
                speed=0.0,
            )
            return

        self._lane_vehicles[state.lane_key].remove(state)
        state.route_index += 1
        state.lane_key = next_lane_key
        state.vehicle = replace(state.vehicle, position=next_position)
        self._lane_vehicles[next_lane_key].append(state)

    def _check_rep(self) -> bool:
        """Return whether the complete mutable simulator representation is valid."""
        if (
            not self._roadnet._check_rep()
            or not isfinite(self._dt)
            or self._dt <= 0
            or not isfinite(self._start_hour)
            or not isfinite(self._time)
            or self._time < 0
            or not isinstance(self._step, int)
            or self._step < 0
        ):
            return False
        expected_lane_keys = {
            (road_id, lane_index)
            for road_id, lane_keys in self._lane_keys_by_road.items()
            for lane_index, _ in enumerate(lane_keys)
        }
        if set(self._lane_vehicles) != expected_lane_keys:
            return False
        if set(self._signals) != set(self._intersections):
            return False
        for intersection_id, signal in self._signals.items():
            phases = self._intersections[intersection_id].traffic_light.lightphases
            if not phases:
                if signal.phase_index != 0 or signal.phase_elapsed != 0:
                    return False
            elif (
                signal.phase_index < 0
                or signal.phase_index >= len(phases)
                or not isfinite(signal.phase_elapsed)
                or signal.phase_elapsed < 0
                or signal.phase_elapsed >= float(phases[signal.phase_index]["time"])
            ):
                return False

        active_ids: set[str] = set()
        for lane_key, vehicles in self._lane_vehicles.items():
            lane = self._lane_definitions[lane_key]
            if len(vehicles) > lane.get_capacity():
                return False
            ordered = sorted(vehicles, key=lambda state: state.vehicle.position)
            for index, state in enumerate(ordered):
                vehicle = state.vehicle
                if (
                    not vehicle._check_rep()
                    or vehicle.finish_time is not None
                    or state.lane_key != lane_key
                    or state.route_index < 0
                    or state.route_index >= len(state.route)
                    or state.route[state.route_index] != lane_key[0]
                    or vehicle.position < vehicle.length
                    or vehicle.position > lane.get_length()
                    or vehicle.id in active_ids
                    or self._active_vehicles.get(vehicle.id) is not state
                ):
                    return False
                active_ids.add(vehicle.id)
                if index + 1 < len(ordered):
                    leader = ordered[index + 1].vehicle
                    if vehicle.position > leader.position - leader.length:
                        return False
        if active_ids != set(self._active_vehicles):
            return False
        if active_ids.intersection(self._finished_vehicles):
            return False
        if any(
            not vehicle._check_rep() or vehicle.finish_time is None
            for vehicle in self._finished_vehicles.values()
        ):
            return False

        pending_ids: set[str] = set()
        for pending in self._pending_spawns:
            if (
                pending.flow_index < 0
                or pending.flow_index >= len(self._flows)
                or pending.sequence < 0
                or not isfinite(pending.scheduled_time)
                or pending.scheduled_time < 0
                or pending.vehicle_id in active_ids
                or pending.vehicle_id in self._finished_vehicles
                or pending.vehicle_id in pending_ids
            ):
                return False
            flow = self._flows[pending.flow_index]
            if (
                pending.lane_index not in flow.compatible_lanes
                or pending.sequence >= flow.next_sequence
            ):
                return False
            pending_ids.add(pending.vehicle_id)
        return all(
            flow.interval > 0
            and flow.start_time >= 0
            and (flow.end_time == -1 or flow.end_time >= flow.start_time)
            and flow.next_sequence >= 0
            and flow.template._check_rep()
            for flow in self._flows
        )

    def next_step(self) -> None:
        """Advance the simulation by one configured time interval.

        Args: None.
        Returns: None.
        Raises: AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): Vehicles move without overlap, route completions are
            recorded, and due spawns are inserted or held pending.
        """
        assert self._check_rep()
        end_time = self._time + self._dt
        for lane_key, vehicles in tuple(self._lane_vehicles.items()):
            ordered = sorted(vehicles, key=lambda state: state.vehicle.position)
            for index, state in enumerate(ordered):
                if index + 1 < len(ordered):
                    leader = ordered[index + 1].vehicle
                    gap = leader.position - leader.length - state.vehicle.position
                else:
                    gap = float("inf")
                speed = next_speed(state.vehicle, gap, self._dt)
                lane_length = self._lane_definitions[lane_key].get_length()
                position = min(
                    lane_length,
                    state.vehicle.position + speed * self._dt,
                )
                state.vehicle = replace(
                    state.vehicle,
                    position=position,
                    speed=speed,
                )

        boundary_states = [
            state
            for vehicles in self._lane_vehicles.values()
            for state in vehicles
            if state.vehicle.position >= self._lane_definitions[
                state.lane_key
            ].get_length()
        ]
        boundary_states.sort(
            key=lambda state: (
                state.lane_key[0],
                state.lane_key[1],
                -state.vehicle.position,
                state.vehicle.id,
            )
        )
        for state in boundary_states:
            if self._active_vehicles.get(state.vehicle.id) is state:
                self._advance_vehicle(state, end_time)

        self._step += 1
        self._time = end_time
        self._advance_signals()
        self._schedule_due_spawns(self._time)
        self._release_pending_spawns()
        assert self._check_rep()

    def get_current_time(self) -> float:
        """Return elapsed simulation time in seconds.

        Args: None.
        Returns: Elapsed time since simulation start.
        Raises: AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): Simulation state is unchanged.
        """
        assert self._check_rep()
        result = self._time
        assert self._check_rep()
        return result

    def set_tl_phase(self, intersection_id: str, phase_id: int) -> None:
        """Set an intersection's current signal phase by zero-based index.

        Args: intersection_id: Signal intersection to update.
        phase_id: Zero-based index of the selected phase.
        Returns: None.
        Raises: ValueError for an unknown intersection or invalid phase index;
            AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): The selected phase is active with elapsed time zero.
        """
        assert self._check_rep()
        if not isinstance(intersection_id, str) or intersection_id not in self._signals:
            raise ValueError(f"unknown intersection id: {intersection_id}")
        phases = self._intersections[intersection_id].traffic_light.lightphases
        if (
            isinstance(phase_id, bool)
            or not isinstance(phase_id, int)
            or phase_id < 0
            or phase_id >= len(phases)
        ):
            raise ValueError(f"invalid phase id for intersection {intersection_id!r}")
        signal = self._signals[intersection_id]
        signal.phase_index = phase_id
        signal.phase_elapsed = 0.0
        assert self._check_rep()

    def set_phase(self, intersection_id: str, phase_name: str) -> None:
        """Set an intersection's phase by configured name.

        Args: intersection_id: Signal intersection to update.
        phase_name: Configured phase name or PHASE_<index> fallback.
        Returns: None.
        Raises: ValueError for an unknown intersection or phase name;
            AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): The selected phase is active with elapsed time zero.
        """
        assert self._check_rep()
        if not isinstance(intersection_id, str) or intersection_id not in self._signals:
            raise ValueError(f"unknown intersection id: {intersection_id}")
        if not isinstance(phase_name, str):
            raise ValueError("phase_name must be a string")
        phases = self._intersections[intersection_id].traffic_light.lightphases
        phase_index = next(
            (
                index
                for index, phase in enumerate(phases)
                if phase.get("name", f"PHASE_{index}") == phase_name
            ),
            None,
        )
        if phase_index is None:
            raise ValueError(
                f"unknown phase {phase_name!r} for intersection {intersection_id!r}"
            )
        signal = self._signals[intersection_id]
        signal.phase_index = phase_index
        signal.phase_elapsed = 0.0
        assert self._check_rep()

    def telemetry(self, intersection_id: str) -> TelemetryRecord:
        """Return this intersection's state with network-wide traffic metrics.

        Args: intersection_id: Intersection whose current signal state is reported.
        Returns: Immutable telemetry with all lane and road metrics.
        Raises: ValueError if intersection_id is unknown; AssertionError if the
            simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): Telemetry maps are read-only and simulation is unchanged.
        """
        assert self._check_rep()
        if not isinstance(intersection_id, str) or intersection_id not in self._signals:
            raise ValueError(f"unknown intersection id: {intersection_id}")

        lane_waiting = dict(self.get_lane_waiting_vehicle_count())
        road_vehicle_count: dict[str, int] = {}
        road_avg_speed: dict[str, float] = {}
        road_density: dict[str, float] = {}
        for road_id, lane_keys in self._lane_keys_by_road.items():
            road_vehicles = [
                state
                for lane_key in lane_keys
                for state in self._lane_vehicles[lane_key]
            ]
            road_vehicle_count[road_id] = len(road_vehicles)
            road_avg_speed[road_id] = (
                sum(state.vehicle.speed for state in road_vehicles)
                / len(road_vehicles)
                if road_vehicles
                else 0.0
            )
            road_length = sum(
                self._lane_definitions[lane_key].get_length()
                for lane_key in lane_keys
            )
            road_density[road_id] = (
                sum(state.vehicle.length for state in road_vehicles) / road_length
                if road_length > 0
                else 0.0
            )

        signal = self._signals[intersection_id]
        record = TelemetryRecord(
            step=self._step,
            time_of_day=(self._start_hour + self._time / 3600.0) % 24.0,
            intersection_id=intersection_id,
            phase_id=signal.phase_index,
            phase_name=self._phase_name(intersection_id),
            phase_time=signal.phase_elapsed,
            lane_waiting=lane_waiting,
            road_vehicle_count=road_vehicle_count,
            road_avg_speed=road_avg_speed,
            road_density=road_density,
            emergency_near=False,
        )
        assert self._check_rep()
        return record

    def get_lane_vehicle_count(self) -> Mapping[str, int]:
        """Return the number of active vehicles on each lane.

        Args: None.
        Returns: A read-only mapping from lane ids to vehicle counts.
        Raises: AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): The returned mapping cannot mutate simulator state.
        """
        assert self._check_rep()
        result = MappingProxyType(
            {
                lane_id: len(self._lane_vehicles[lane_key])
                for lane_id, lane_key in self._lane_id_to_key.items()
            }
        )
        assert self._check_rep()
        return result

    def get_lane_waiting_vehicle_count(self) -> Mapping[str, int]:
        """Return per-lane counts of vehicles moving below 0.1 m/s.

        Args: None.
        Returns: A read-only mapping from lane ids to waiting vehicle counts.
        Raises: AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): The returned mapping cannot mutate simulator state.
        """
        assert self._check_rep()
        result = MappingProxyType(
            {
                lane_id: sum(
                    state.vehicle.speed < 0.1
                    for state in self._lane_vehicles[lane_key]
                )
                for lane_id, lane_key in self._lane_id_to_key.items()
            }
        )
        assert self._check_rep()
        return result
