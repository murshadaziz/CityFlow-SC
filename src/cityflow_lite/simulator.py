"""Deterministic traffic simulation with scheduled flows and road movement."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
import json
from math import isfinite
from pathlib import Path
import random
from types import MappingProxyType

from .dto import ActionRequest, Event, TelemetryRecord
from .roadnet import Lane, RoadNet
from .routing import NoRouteError, route as find_route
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
        """Return the deterministic identifier for this scheduled vehicle.

        Args: None.
        Returns: Deterministic string id formatted as flow_<flow>_<seq>.
        Raises: None.
        Requires (pre): flow_index and sequence are non-negative integers.
        Ensures (post): Result uniquely identifies this pending spawn.
        """
        assert self.flow_index >= 0 and self.sequence >= 0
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
    """Fixed-time signal clock and optional emergency movement override."""

    phase_index: int = 0
    phase_elapsed: float = 0.0
    phase_durations: tuple[float, ...] = ()
    emergency_active: bool = False
    emergency_link_indices: tuple[int, ...] = ()


class Simulator:
    """Simulate scheduled vehicles, fixed-time signals, and road movement.

    AF: Represents simulation time, fixed-time signal cycles with temporary
    emergency overrides, flow schedules, pending and active vehicles, and trips.
    RI: Every active vehicle occurs in exactly one lane; lane capacities and
    bumper separation hold; routes and signal states are valid; lifecycle steps
    are consistent; simulation time is finite and non-negative.
    Vehicle.position is its front-bumper distance from the road start.

    Args: roadnet: Valid immutable road network.
    flows: CityFlow-style flow objects or a path to a JSON array of flows.
    config: Simulation settings or a path to a JSON object; interval, start_hour,
        min_green, emergency_radius, and seed default to 1.0 seconds, 6.0 hours,
        5.0 seconds, 50.0 meters, and zero.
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
        self._min_green = self._number(
            config_data.get("min_green", 5.0), "config.min_green"
        )
        if self._min_green < 0:
            raise ValueError("config.min_green must be non-negative")
        self._emergency_radius = self._number(
            config_data.get("emergency_radius", 50.0), "config.emergency_radius"
        )
        if self._emergency_radius < 0:
            raise ValueError("config.emergency_radius must be non-negative")
        seed = config_data.get("seed", 0)
        if isinstance(seed, bool) or not isinstance(seed, int):
            raise ValueError("config.seed must be an integer")
        self._random = random.Random(seed)
        self._time = 0.0
        self._step = 0
        self._roads = roadnet.get_roads()
        self._intersections = roadnet.get_intersections()
        self._signals = {
            intersection_id: _SignalState(
                phase_durations=tuple(
                    float(phase["time"])
                    for phase in intersection.traffic_light.lightphases
                )
            )
            for intersection_id, intersection in self._intersections.items()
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
        self._verified_finished_ids: set[str] = set()
        self._spawn_steps: dict[str, int] = {}
        self._finish_steps: dict[str, int] = {}
        self._phase_change_steps: dict[str, int] = {}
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
            if "route" in flow:
                raw_route = flow["route"]
                if not isinstance(raw_route, Sequence) or isinstance(
                    raw_route, (str, bytes, bytearray)
                ):
                    raise ValueError(f"{field}.route must be an array of road ids")
                route_ids = tuple(raw_route)
            elif "startRoad" in flow and "endRoad" in flow:
                start_road = flow["startRoad"]
                end_road = flow["endRoad"]
                if not isinstance(start_road, str) or not isinstance(end_road, str):
                    raise ValueError(f"{field}.startRoad and endRoad must be road id strings")
                try:
                    route_ids = find_route(self._roadnet, start_road, end_road)
                except (NoRouteError, ValueError) as error:
                    raise ValueError(f"{field} route resolution failed: {error}") from error
            else:
                raise ValueError(
                    f"{field} is missing required field 'route' (or 'startRoad'/'endRoad')"
                )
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
                """Read and validate a non-negative finite vehicle parameter.

                Args: camel_name: CityFlow camelCase key name.
                snake_name: Python snake_case fallback key name.
                default: Optional default value if neither key is present.
                Returns: Validated non-negative finite float parameter value.
                Raises: ValueError if the parameter is missing, non-numeric, or negative.
                Requires (pre): vehicle_data is a mapping.
                Ensures (post): Returned value is finite and >= 0.
                """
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
        signal = self._signals[intersection_id]
        if signal.emergency_active:
            return any(index in signal.emergency_link_indices for index in indices)
        phases = self._intersections[intersection_id].traffic_light.lightphases
        if not phases:
            return True
        phase = phases[signal.phase_index]
        available = phase["availableRoadLinks"]
        return any(index in available for index in indices)

    def _nearest_emergency_movement(
        self, intersection_id: str
    ) -> tuple[int, ...] | None:
        """Find the nearest emergency vehicle's approach road-link indices.

        Opens all links originating from the emergency vehicle's approach road so
        queued vehicles ahead of it targeting different exits clear without deadlock.

        Args: intersection_id: Intersection at the stop line.
        Returns: Matching approach road-link indexes, or None if no emergency is near.
        Raises: None.
        Requires (pre): intersection_id is a known intersection id.
        Ensures (post): Simulator state is unchanged; returned indices only belong
            to the nearest emergency vehicle's approach road.
        """
        candidates: list[tuple[float, str, tuple[int, ...]]] = []
        for state in self._active_vehicles.values():
            if (
                not state.vehicle.emergency
                or state.route_index + 1 >= len(state.route)
            ):
                continue
            start_road = state.route[state.route_index]
            if self._roads[start_road].end_intersection != intersection_id:
                continue
            lane_length = self._lane_definitions[state.lane_key].get_length()
            distance = max(0.0, lane_length - state.vehicle.position)
            if distance > self._emergency_radius:
                continue
            end_road = state.route[state.route_index + 1]
            movement_indices = self._movement_indices.get(
                (intersection_id, start_road, end_road), ()
            )
            if movement_indices:
                approach_indices = tuple(
                    link_index
                    for link_index, link in enumerate(
                        self._intersections[intersection_id].get_road_links()
                    )
                    if link.start_road == start_road
                )
                candidates.append(
                    (distance, state.vehicle.id, approach_indices)
                )
        if not candidates:
            return None
        return min(candidates, key=lambda candidate: (candidate[0], candidate[1]))[2]

    def _refresh_emergency_signals(self) -> None:
        """Update active emergency movements and restore cleared signals.

        Args: None.
        Returns: None.
        Raises: None.
        Requires (pre): Every active signal has a valid emergency movement.
        Ensures (post): Active emergency signals serve only the nearest vehicle.
        """
        for intersection_id, signal in self._signals.items():
            if not signal.emergency_active:
                continue
            movement_indices = self._nearest_emergency_movement(intersection_id)
            if movement_indices is None:
                signal.emergency_active = False
                signal.emergency_link_indices = ()
            else:
                signal.emergency_link_indices = movement_indices

    def _advance_signals(self) -> None:
        """Advance each signal by one step, carrying time across phase changes.

        Args: None.
        Returns: None.
        Raises: None.
        Requires (pre): Every signal state references an intersection phase.
        Ensures (post): Normal phase clocks advance; emergency clocks remain frozen.
        """
        for intersection_id, state in self._signals.items():
            phases = self._intersections[intersection_id].traffic_light.lightphases
            if not phases or state.emergency_active:
                continue
            state.phase_elapsed += self._dt
            while True:
                duration = state.phase_durations[state.phase_index]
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
        if self._signals[intersection_id].emergency_active:
            return "EMERGENCY_GREEN"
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
        blocked_lane_lengths: set[tuple[tuple[str, int], float]] = set()
        for pending in self._pending_spawns:
            flow = self._flows[pending.flow_index]
            lane_key = self._lane_keys_by_road[flow.route[0]][pending.lane_index]
            block_key = (lane_key, flow.template.length)
            if block_key in blocked_lane_lengths:
                remaining.append(pending)
                continue
            vehicle = replace(
                flow.template,
                id=pending.vehicle_id,
                position=flow.template.length,
                spawn_time=pending.scheduled_time,
                finish_time=None,
            )
            if not self._can_insert(lane_key, vehicle, vehicle.length):
                blocked_lane_lengths.add(block_key)
                remaining.append(pending)
                continue
            state = _VehicleState(vehicle, flow.route, 0, lane_key)
            self._lane_vehicles[lane_key].append(state)
            self._active_vehicles[vehicle.id] = state
            self._spawn_steps[vehicle.id] = self._step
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
            completed_vehicle = replace(
                state.vehicle,
                position=lane_length,
                finish_time=finish_time,
            )
            assert completed_vehicle._check_rep() and completed_vehicle.finish_time is not None
            self._finished_vehicles[state.vehicle.id] = completed_vehicle
            self._verified_finished_ids.add(state.vehicle.id)
            self._finish_steps[state.vehicle.id] = self._step + 1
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
            not isinstance(self._roadnet, RoadNet)
            or not isfinite(self._dt)
            or self._dt <= 0
            or not isfinite(self._start_hour)
            or not isfinite(self._min_green)
            or self._min_green < 0
            or not isfinite(self._emergency_radius)
            or self._emergency_radius < 0
            or not isfinite(self._time)
            or self._time < 0
            or not isinstance(self._step, int)
            or self._step < 0
        ):
            return False
        if len(self._lane_vehicles) != len(self._lane_definitions):
            return False
        if set(self._signals) != set(self._intersections):
            return False
        for intersection_id, signal in self._signals.items():
            intersection = self._intersections[intersection_id]
            phases = intersection.traffic_light.lightphases
            if (
                not isinstance(signal.phase_index, int)
                or isinstance(signal.phase_index, bool)
                or not isinstance(signal.phase_elapsed, (int, float))
                or not isfinite(signal.phase_elapsed)
                or signal.phase_elapsed < 0
                or not isinstance(signal.phase_durations, tuple)
                or len(signal.phase_durations) != len(phases)
                or any(
                    not isfinite(duration) or duration <= 0
                    for duration in signal.phase_durations
                )
                or not isinstance(signal.emergency_active, bool)
                or not isinstance(signal.emergency_link_indices, tuple)
            ):
                return False
            if not phases:
                if signal.phase_index != 0 or signal.phase_elapsed != 0:
                    return False
            elif signal.phase_index < 0 or signal.phase_index >= len(phases):
                return False
            elif signal.phase_elapsed >= signal.phase_durations[signal.phase_index]:
                return False
            num_links = len(intersection.road_links)
            if (
                len(set(signal.emergency_link_indices))
                != len(signal.emergency_link_indices)
                or any(
                    isinstance(index, bool)
                    or not isinstance(index, int)
                    or index < 0
                    or index >= num_links
                    for index in signal.emergency_link_indices
                )
                or (not signal.emergency_active and signal.emergency_link_indices)
                or (signal.emergency_active and not signal.emergency_link_indices)
                or (
                    signal.emergency_active
                    and self._nearest_emergency_movement(intersection_id)
                    != signal.emergency_link_indices
                )
            ):
                return False

        active_ids: set[str] = set()
        for lane_key, vehicles in self._lane_vehicles.items():
            lane = self._lane_definitions[lane_key]
            if len(vehicles) > lane.capacity:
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
                    or vehicle.position > lane.length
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
        finished_ids = set(self._finished_vehicles)
        if active_ids.intersection(finished_ids):
            return False
        # Newly inserted finished vehicles are checked once and cached because Vehicle is frozen.
        if self._verified_finished_ids != finished_ids:
            for vehicle_id in finished_ids - self._verified_finished_ids:
                vehicle = self._finished_vehicles[vehicle_id]
                if not vehicle._check_rep() or vehicle.finish_time is None:
                    return False
                self._verified_finished_ids.add(vehicle_id)
            self._verified_finished_ids.intersection_update(finished_ids)
        if (
            len(self._spawn_steps) != len(active_ids) + len(finished_ids)
            or len(self._finish_steps) != len(finished_ids)
            or set(self._finish_steps) != finished_ids
            or set(self._spawn_steps) != active_ids.union(finished_ids)
        ):
            return False
        if any(
            not isinstance(intersection_id, str)
            or intersection_id not in self._signals
            or not isinstance(step, int)
            or isinstance(step, bool)
            or step < 0
            or step > self._step
            for intersection_id, step in self._phase_change_steps.items()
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
            and isinstance(flow.route, tuple)
            and self._route_is_valid(flow.route)
            and isinstance(flow.compatible_lanes, tuple)
            and flow.compatible_lanes
            and len(set(flow.compatible_lanes)) == len(flow.compatible_lanes)
            and all(
                isinstance(lane_index, int)
                and not isinstance(lane_index, bool)
                and 0 <= lane_index < len(self._lane_keys_by_road[flow.route[0]])
                for lane_index in flow.compatible_lanes
            )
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
        self._refresh_emergency_signals()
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
        self._refresh_emergency_signals()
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

    def get_average_travel_time(self) -> float:
        """Return the mean travel time of completed vehicles in seconds.

        Args: None.
        Returns: Mean completed-trip time, or zero when no trip is complete.
        Raises: AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): The returned value uses completed trips only.
        """
        assert self._check_rep()
        if not self._finish_steps:
            result = 0.0
        else:
            result = (
                sum(
                    (finish_step - self._spawn_steps[vehicle_id]) * self._dt
                    for vehicle_id, finish_step in self._finish_steps.items()
                )
                / len(self._finish_steps)
            )
        assert self._check_rep()
        return result

    def get_unfinished_vehicle_count(self) -> int:
        """Return the number of spawned vehicles that have not completed.

        Args: None.
        Returns: Number of active vehicles, excluding unspawned pending flows.
        Raises: AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): The returned count does not change simulator state.
        """
        assert self._check_rep()
        result = len(self._active_vehicles)
        assert self._check_rep()
        return result

    def _route_is_valid(self, route: tuple[str, ...]) -> bool:
        """Return whether a flow route is connected and has usable lanes.

        Args: route: Candidate sequence of road identifiers.
        Returns: Whether each road and consecutive road link is valid.
        Raises: None.
        Requires (pre): Road and movement indexes are initialized.
        Ensures (post): Simulator state is unchanged.
        """
        if not route or any(
            road_id not in self._roads or not self._lane_keys_by_road[road_id]
            for road_id in route
        ):
            return False
        return all(
            self._roads[start].end_intersection
            == self._roads[end].start_intersection
            and (
                self._roads[start].end_intersection,
                start,
                end,
            )
            in self._movement_indices
            for start, end in zip(route, route[1:])
        )

    @staticmethod
    def _phase_request_kind(request: ActionRequest) -> str | None:
        """Classify a structurally valid phase-changing request.

        Args: request: Request to classify.
        Returns: emergency, normal, or None for a non-phase request.
        Raises: None.
        Requires (pre): request is an ActionRequest.
        Ensures (post): Request and simulator state are unchanged.
        """
        if (
            request.name == "set_phase"
            and len(request.args) == 2
            and request.args[0] == request.intersection_id
            and isinstance(request.args[1], str)
        ):
            return (
                "emergency"
                if request.args[1] == "EMERGENCY_GREEN"
                else "normal"
            )
        if (
            request.name in {"next_phase", "skip_phase"}
            and len(request.args) == 1
            and request.args[0] == request.intersection_id
        ):
            return "normal"
        return None

    @staticmethod
    def _positive_action_number(value: object) -> float | None:
        """Return a finite positive action number, or None for invalid input.

        Args: value: Candidate seconds value.
        Returns: A finite positive float, or None.
        Raises: None.
        Requires (pre): None.
        Ensures (post): The result is finite and positive when present.
        """
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            return None
        try:
            result = float(value)
        except OverflowError:
            return None
        if not isfinite(result) or result <= 0:
            return None
        return result

    def _apply_phase_request(self, request: ActionRequest) -> bool:
        """Apply one winning phase request if all phase rules permit it.

        Args: request: The selected request for its intersection.
        Returns: Whether the requested phase transition was applied.
        Raises: None.
        Requires (pre): request has a valid target intersection.
        Ensures (post): At most one phase change is recorded for this step.
        """
        intersection_id = request.intersection_id
        signal = self._signals[intersection_id]
        if self._phase_change_steps.get(intersection_id) == self._step:
            return False

        kind = self._phase_request_kind(request)
        if kind == "emergency":
            movement_indices = self._nearest_emergency_movement(intersection_id)
            if movement_indices is None:
                return False
            signal.emergency_active = True
            signal.emergency_link_indices = movement_indices
            self._phase_change_steps[intersection_id] = self._step
            return True

        if (
            kind != "normal"
            or signal.emergency_active
            or signal.phase_elapsed < self._min_green
        ):
            return False
        phases = self._intersections[intersection_id].traffic_light.lightphases
        if not phases:
            return False

        if request.name == "set_phase":
            phase_name = request.args[1]
            phase_index = next(
                (
                    index
                    for index, phase in enumerate(phases)
                    if phase.get("name", f"PHASE_{index}") == phase_name
                ),
                None,
            )
            if phase_index is None:
                return False
        elif request.name == "next_phase":
            phase_index = (signal.phase_index + 1) % len(phases)
        else:
            phase_index = (signal.phase_index + 2) % len(phases)

        signal.phase_index = phase_index
        signal.phase_elapsed = 0.0
        self._phase_change_steps[intersection_id] = self._step
        return True

    def _apply_non_phase_request(self, request: ActionRequest) -> bool:
        """Apply one extend, cycle, or reroute action when its input is valid.

        Args: request: Non-phase request to apply.
        Returns: Whether the requested state change was applied.
        Raises: None.
        Requires (pre): Request identifiers were validated by apply().
        Ensures (post): Invalid actions leave simulator state unchanged.
        """
        intersection_id = request.intersection_id
        signal = self._signals[intersection_id]
        if request.name == "extend_green":
            if len(request.args) != 2 or request.args[0] != intersection_id:
                return False
            seconds = self._positive_action_number(request.args[1])
            if seconds is None or not signal.phase_durations:
                return False
            durations = list(signal.phase_durations)
            durations[signal.phase_index] += seconds
            if not isfinite(durations[signal.phase_index]):
                return False
            signal.phase_durations = tuple(durations)
            return True

        if request.name == "set_cycle":
            if len(request.args) != 2 or request.args[0] != intersection_id:
                return False
            total_seconds = self._positive_action_number(request.args[1])
            if total_seconds is None or not signal.phase_durations:
                return False
            cycle_length = sum(signal.phase_durations)
            if not isfinite(cycle_length) or cycle_length <= 0:
                return False
            scale = total_seconds / cycle_length
            durations = tuple(
                duration * scale for duration in signal.phase_durations
            )
            if any(not isfinite(duration) or duration <= 0 for duration in durations):
                return False
            phase_elapsed = signal.phase_elapsed * scale
            if not isfinite(phase_elapsed):
                return False
            signal.phase_durations = durations
            signal.phase_elapsed = phase_elapsed
            return True

        if request.name == "reroute":
            if (
                len(request.args) != 2
                or not isinstance(request.args[0], str)
                or not isinstance(request.args[1], str)
                or request.args[0] == request.args[1]
                or not self._lane_keys_by_road[request.args[1]]
            ):
                return False
            road_from, road_to = request.args
            updated_routes = [
                (
                    flow,
                    tuple(road_to if road_id == road_from else road_id for road_id in flow.route),
                )
                for flow in self._flows
                if road_from in flow.route
            ]
            if not updated_routes or any(
                not self._route_is_valid(route) for _, route in updated_routes
            ):
                return False
            updates: list[tuple[_Flow, tuple[str, ...], tuple[int, ...]]] = []
            for flow, route in updated_routes:
                try:
                    compatible_lanes = self._compatible_start_lanes(
                        route, flow.template.length, "reroute"
                    )
                except ValueError:
                    return False
                updates.append((flow, route, compatible_lanes))

            pending_updates: dict[int, _PendingSpawn] = {}
            for pending in self._pending_spawns:
                compatible_lanes = next(
                    (
                        lanes
                        for flow, _, lanes in updates
                        if self._flows[pending.flow_index] is flow
                    ),
                    None,
                )
                if (
                    compatible_lanes is not None
                    and pending.lane_index not in compatible_lanes
                ):
                    pending_updates[id(pending)] = replace(
                        pending,
                        lane_index=min(
                            compatible_lanes,
                            key=lambda lane_index: (
                                abs(lane_index - pending.lane_index),
                                lane_index,
                            ),
                        ),
                    )
            for flow, route, compatible_lanes in updates:
                flow.route = route
                flow.compatible_lanes = compatible_lanes
            if pending_updates:
                self._pending_spawns = [
                    pending_updates.get(id(pending), pending)
                    for pending in self._pending_spawns
                ]
            return True

        return False

    def apply(self, requests: list[ActionRequest]) -> list[Event]:
        """Resolve and apply action requests for the current simulation step.

        Emergency phase requests have priority. Otherwise the lowest rule index
        wins among phase requests; supported non-phase actions can also apply.

        Args: requests: Action requests produced for the current step.
        Returns: One event per request in the original order.
        Raises: ValueError for invalid requests, stale steps, or unknown ids;
            AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): At most one phase change applies per intersection/step;
            losing and ignored requests have applied=False.
        """
        assert self._check_rep()
        if not isinstance(requests, Sequence) or isinstance(
            requests, (str, bytes, bytearray)
        ):
            raise ValueError("requests must be a sequence of ActionRequest values")
        request_list = list(requests)
        for request in request_list:
            if not isinstance(request, ActionRequest) or not request._check_rep():
                raise ValueError("requests must contain valid ActionRequest values")
            if (
                not isinstance(request.intersection_id, str)
                or request.intersection_id not in self._signals
            ):
                raise ValueError(
                    f"unknown intersection id: {request.intersection_id}"
                )
            if request.step != self._step:
                raise ValueError(
                    f"request step {request.step} does not match simulator step "
                    f"{self._step}"
                )
            if not isinstance(request.name, str):
                raise ValueError("request action name must be a string")
            if request.name in {
                "set_phase",
                "next_phase",
                "skip_phase",
                "extend_green",
                "set_cycle",
            } and request.args:
                target = request.args[0]
                if isinstance(target, str) and target not in self._signals:
                    raise ValueError(f"unknown intersection id: {target}")
            if request.name == "reroute" and len(request.args) == 2:
                for road_id in request.args:
                    if isinstance(road_id, str) and road_id not in self._roads:
                        raise ValueError(f"unknown road id: {road_id}")

        grouped: dict[str, list[tuple[int, ActionRequest]]] = {}
        for index, request in enumerate(request_list):
            grouped.setdefault(request.intersection_id, []).append((index, request))
        applied = [False] * len(request_list)

        for intersection_id, entries in grouped.items():
            ordered = sorted(
                entries, key=lambda entry: (entry[1].rule_index, entry[0])
            )
            emergency_entries = [
                entry
                for entry in ordered
                if self._phase_request_kind(entry[1]) == "emergency"
            ]
            phase_entries = [
                entry
                for entry in ordered
                if self._phase_request_kind(entry[1]) is not None
            ]
            if emergency_entries:
                winner = emergency_entries[0]
                applied[winner[0]] = self._apply_phase_request(winner[1])
            elif phase_entries:
                winner = phase_entries[0]
                applied[winner[0]] = self._apply_phase_request(winner[1])

            seen_non_phase: set[str] = set()
            for index, request in ordered:
                if request.name not in {"extend_green", "set_cycle", "reroute"}:
                    continue
                if request.name in seen_non_phase:
                    continue
                seen_non_phase.add(request.name)
                applied[index] = self._apply_non_phase_request(request)

        events = [
            Event(
                step=request.step,
                intersection_id=request.intersection_id,
                rule_id=request.rule_id,
                action_name=request.name,
                args=request.args,
                applied=applied[index],
            )
            for index, request in enumerate(request_list)
        ]
        assert self._check_rep()
        return events

    def set_tl_phase(self, intersection_id: str, phase_id: int) -> None:
        """Set an intersection's current signal phase by zero-based index.

        Args: intersection_id: Signal intersection to update.
        phase_id: Zero-based index of the selected phase.
        Returns: None.
        Raises: ValueError for an unknown intersection or invalid phase index;
            AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): The selected phase is active with elapsed time zero,
            and any active emergency override is cleared.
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
        signal.emergency_active = False
        signal.emergency_link_indices = ()
        signal.phase_index = phase_id
        signal.phase_elapsed = 0.0
        assert (
            not signal.emergency_active
            and signal.phase_index == phase_id
            and signal.phase_elapsed == 0.0
        )
        assert self._check_rep()

    def set_phase(self, intersection_id: str, phase_name: str) -> None:
        """Set an intersection's phase by configured name.

        Args: intersection_id: Signal intersection to update.
        phase_name: Configured phase name or PHASE_<index> fallback.
        Returns: None.
        Raises: ValueError for an unknown intersection or phase name;
            AssertionError if the simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): The selected phase is active with elapsed time zero,
            and any active emergency override is cleared.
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
        signal.emergency_active = False
        signal.emergency_link_indices = ()
        signal.phase_index = phase_index
        signal.phase_elapsed = 0.0
        assert (
            not signal.emergency_active
            and self._phase_name(intersection_id) == phase_name
            and signal.phase_elapsed == 0.0
        )
        assert self._check_rep()

    def _lane_waiting_counts_unchecked(self) -> dict[str, int]:
        """Compute per-lane waiting vehicle counts without redundant _check_rep calls."""
        return {
            lane_id: sum(
                state.vehicle.speed < 0.1
                for state in self._lane_vehicles[lane_key]
            )
            for lane_id, lane_key in self._lane_id_to_key.items()
        }

    def telemetry(self, intersection_id: str) -> TelemetryRecord:
        """Return this intersection's state with network-wide traffic metrics.

        Args: intersection_id: Intersection whose current signal state is reported.
        Returns: Immutable telemetry with all lane and road metrics.
        Raises: ValueError if intersection_id is unknown; AssertionError if the
            simulator representation invariant fails.
        Requires (pre): The simulator representation invariant holds.
        Ensures (post): Telemetry maps are read-only; active emergency signals
            report phase_id -1 and simulation is unchanged.
        """
        assert self._check_rep()
        if not isinstance(intersection_id, str) or intersection_id not in self._signals:
            raise ValueError(f"unknown intersection id: {intersection_id}")

        lane_waiting = self._lane_waiting_counts_unchecked()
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
            phase_id=-1 if signal.emergency_active else signal.phase_index,
            phase_name=self._phase_name(intersection_id),
            phase_time=0.0 if signal.emergency_active else signal.phase_elapsed,
            lane_waiting=lane_waiting,
            road_vehicle_count=road_vehicle_count,
            road_avg_speed=road_avg_speed,
            road_density=road_density,
            emergency_near=(
                self._nearest_emergency_movement(intersection_id) is not None
            ),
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
        result = MappingProxyType(self._lane_waiting_counts_unchecked())
        assert self._check_rep()
        return result
