# CityFlow-Lite UML Class Diagrams

This document models the class structure of **CityFlow-Lite**, covering:
1. Core domain ADTs, immutable DTOs, and simulation engine
2. DSL grammar/parser pipeline, AST hierarchy, and rule evaluation commands
3. Concurrent agent workers and shared-memory monitor coordination

---

## 1. Core Domain ADTs, DTOs, and Simulation Engine

```mermaid
classDiagram
    direction TB

    class RoadNet {
        <<ADT, frozen>>
        +tuple~Road~ roads
        +tuple~Intersection~ intersections
        +get_roads() Mapping~str, Road~
        +get_intersections() Mapping~str, Intersection~
        +get_road(road_id: str) Road
        +get_intersection(intersection_id: str) Intersection
        -_check_rep() bool
    }

    class Road {
        <<ADT, frozen>>
        +str road_id
        +str start_intersection
        +str end_intersection
        +tuple~Lane~ lanes
        +get_road_id() str
        +get_endpoints() tuple~str, str~
        +get_lanes() tuple~Lane~
        -_check_rep() bool
    }

    class Lane {
        <<ADT, frozen>>
        +str lane_id
        +float length
        +int capacity
        +tuple~str~ vehicles
        +get_lane_id() str
        +get_length() float
        +get_capacity() int
        +get_vehicles() tuple~str~
        -_check_rep() bool
    }

    class Intersection {
        <<ADT, frozen>>
        +str intersection_id
        +tuple~RoadLink~ road_links
        +TrafficLight traffic_light
        +get_intersection_id() str
        +get_road_links() tuple~RoadLink~
        +get_traffic_light() TrafficLight
        -_check_rep() bool
    }

    class RoadLink {
        <<ADT, frozen>>
        +str start_road
        +str end_road
        +str direction
        +get_roads() tuple~str, str~
        +get_direction() str
        -_check_rep() bool
    }

    class TrafficLight {
        <<ADT, frozen>>
        +tuple~Mapping~ lightphases
        +get_lightphases() tuple~Mapping~
        -_check_rep() bool
    }

    class Vehicle {
        <<ADT, frozen>>
        +str id
        +float position
        +float speed
        +float max_speed
        +float length
        +float min_gap
        +float headway
        +float max_pos_acc
        +float max_neg_acc
        +bool emergency
        +float spawn_time
        +float? finish_time
        -_check_rep() bool
    }

    class Simulator {
        <<ADT, single-writer>>
        -RoadNet _roadnet
        -float _dt
        -float _start_hour
        -float _min_green
        -float _emergency_radius
        -int _step
        -float _time
        -dict _signals
        -dict _lane_vehicles
        -dict _active_vehicles
        +next_step() None
        +get_current_time() float
        +get_average_travel_time() float
        +get_unfinished_vehicle_count() int
        +get_lane_vehicle_count() Mapping~str, int~
        +get_lane_waiting_vehicle_count() Mapping~str, int~
        +set_tl_phase(intersection_id: str, phase_id: int) None
        +set_phase(intersection_id: str, phase_name: str) None
        +telemetry(intersection_id: str) TelemetryRecord
        +apply(requests: list~ActionRequest~) list~Event~
        -_check_rep() bool
    }

    class TelemetryRecord {
        <<DTO, frozen>>
        +int step
        +float time_of_day
        +str intersection_id
        +int phase_id
        +str phase_name
        +float phase_time
        +MappingProxyType lane_waiting
        +MappingProxyType road_vehicle_count
        +MappingProxyType road_avg_speed
        +MappingProxyType road_density
        +bool emergency_near
        -_check_rep() bool
    }

    class ActionRequest {
        <<DTO, frozen>>
        +int step
        +str intersection_id
        +str rule_id
        +int rule_index
        +str name
        +tuple args
        -_check_rep() bool
    }

    class Event {
        <<DTO, frozen>>
        +int step
        +str intersection_id
        +str rule_id
        +str action_name
        +tuple args
        +bool applied
        -_check_rep() bool
    }

    class EventLog {
        <<DTO, frozen>>
        +tuple~Event~ events
        -_check_rep() bool
    }

    class RunResult {
        <<DTO, frozen>>
        +str mode
        +int steps
        +float average_travel_time
        +int unfinished_vehicles
        +int rules_fired
        +int actions_applied
        +EventLog event_log
        -_check_rep() bool
    }

    RoadNet *-- "0..*" Road : contains
    RoadNet *-- "0..*" Intersection : contains
    Road *-- "0..*" Lane : contains
    Intersection *-- "0..*" RoadLink : permits
    Intersection *-- "1" TrafficLight : controls

    Simulator --> RoadNet : reads
    Simulator *-- "0..*" Vehicle : tracks active/finished
    Simulator ..> TelemetryRecord : publishes
    Simulator ..> ActionRequest : resolves
    Simulator ..> Event : emits
    EventLog *-- "0..*" Event : stores
    RunResult *-- "1" EventLog : summarizes
```

---

## 2. DSL Parser, AST Hierarchy, and Command/Action Evaluation

```mermaid
classDiagram
    direction TB

    class TrafficVisitor {
        <<ANTLR generated>>
        +visit(tree)
    }

    class _ASTBuilder {
        -int _current_index
        +visitPolicy(ctx) tuple~Rule~
        +visitRuleDecl(ctx) Rule?
        +visitNotCond(ctx) Not
        +visitAndCond(ctx) And
        +visitOrCond(ctx) Or
        +visitCompareCond(ctx) Compare
        +visitRangeCond(ctx) InRange
        +visitBoolCall(ctx) Call
        +visitCallExpr(ctx) Call
        +visitNumberExpr(ctx) Number
        +visitNameExpr(ctx) Name
        +visitAction(ctx) Action
    }

    class ErrorListener {
        <<ANTLR runtime>>
        +syntaxError(...)
    }

    class CollectingErrorListener {
        <<ADT>>
        -list~SyntaxIssue~ _issues
        +issues tuple~SyntaxIssue~
        +syntaxError(...) None
        -_check_rep() bool
    }

    class SyntaxIssue {
        <<DTO, frozen>>
        +int line
        +int column
        +str message
        -_check_rep() bool
    }

    class Rule {
        <<AST, frozen>>
        +str id
        +int index
        +Cond condition
        +Action action
        -_check_rep() bool
    }

    class Action {
        <<AST Command, frozen>>
        +str name
        +tuple args
        -_check_rep() bool
    }

    class Cond {
        <<Union Type>>
    }

    class Expr {
        <<Union Type>>
    }

    class Not {
        <<AST, frozen>>
        +Cond operand
        -_check_rep() bool
    }

    class And {
        <<AST, frozen>>
        +Cond left
        +Cond right
        -_check_rep() bool
    }

    class Or {
        <<AST, frozen>>
        +Cond left
        +Cond right
        -_check_rep() bool
    }

    class Compare {
        <<AST, frozen>>
        +Expr left
        +str op
        +Expr right
        -_check_rep() bool
    }

    class InRange {
        <<AST, frozen>>
        +Expr expr
        +float low
        +float high
        -_check_rep() bool
    }

    class Call {
        <<AST, frozen>>
        +str name
        +tuple~Expr~ args
        -_check_rep() bool
    }

    class Number {
        <<AST, frozen>>
        +float value
        -_check_rep() bool
    }

    class Name {
        <<AST, frozen>>
        +str value
        -_check_rep() bool
    }

    class DSLRuntimeError {
        <<Exception>>
    }

    TrafficVisitor <|-- _ASTBuilder
    ErrorListener <|-- CollectingErrorListener
    CollectingErrorListener *-- "0..*" SyntaxIssue : collects

    _ASTBuilder ..> Rule : builds
    Rule *-- "1" Cond : condition
    Rule *-- "1" Action : action

    Cond <|.. Not
    Cond <|.. And
    Cond <|.. Or
    Cond <|.. Compare
    Cond <|.. InRange
    Cond <|.. Call

    Expr <|.. Call
    Expr <|.. Number
    Expr <|.. Name

    Not o-- "1" Cond : operand
    And o-- "2" Cond : left/right
    Or o-- "2" Cond : left/right
    Compare o-- "2" Expr : left/right
    InRange o-- "1" Expr : expr
    Call o-- "0..*" Expr : args
    Action o-- "0..*" Expr : args
```

### Supported DSL Command Hierarchy (`Action.name`)
| Category | Command (`Action.name`) | Arguments | Conflict Resolution Behavior |
| :--- | :--- | :--- | :--- |
| **Emergency Override** | `set_phase` | `(intersection_id, EMERGENCY_GREEN)` | Always wins; bypasses `min_green`; reports `phase_id = -1`. |
| **Phase Change** | `set_phase` | `(intersection_id, phase_name)` | At most one phase change per intersection/step; lowest `rule_index` wins; requires `phase_time >= min_green`. |
| **Phase Change** | `next_phase` | `(intersection_id)` | Advances `(phase_index + 1) % n_phases`; respects `min_green`. |
| **Phase Change** | `skip_phase` | `(intersection_id)` | Advances `(phase_index + 2) % n_phases`; respects `min_green`. |
| **Non-Phase Control** | `extend_green` | `(intersection_id, seconds)` | Adds `seconds` to active phase duration; may combine with a phase change. |
| **Non-Phase Control** | `set_cycle` | `(intersection_id, total_seconds)` | Scales all phase durations proportionally; may combine with a phase change. |
| **Routing Control** | `reroute` | `(road_from, road_to)` | Redirects future flow spawns if consecutive links exist; otherwise logged `applied=False`. |

---

## 3. Agent Workers and Concurrent Shared State

```mermaid
classDiagram
    direction LR

    class Thread {
        <<threading.Thread>>
        +start()
        +join(timeout)
        +run()
    }

    class SharedState {
        <<Monitor ADT>>
        -frozenset~str~ _intersection_ids
        -Lock _lock
        -Condition _condition
        -int? _current_step
        -dict~str, TelemetryRecord~ _telemetry
        -dict~int, list~ _requests
        -dict~int, set~ _reported
        -bool _closed
        +publish_telemetry(step: int, records: Mapping) None
        +get_telemetry(intersection_id: str) TelemetryRecord?
        +wait_for_telemetry(intersection_id: str, last_step: int, stop_event: Event) tuple?
        +push_requests(step: int, requests: Iterable) None
        +take_requests(step: int) tuple~ActionRequest~
        +mark_done(step: int, intersection_id: str) None
        +wait_for_step(step: int, timeout: float?) bool
        +close() None
        -_check_rep() bool
    }

    class IntersectionAgentWorker {
        <<ADT, Thread>>
        -str _intersection_id
        -tuple~Rule~ _owned_rules
        -SharedState _shared_state
        -Event _stop_event
        -Callable _evaluator
        -Lock _error_lock
        -list _errors
        +intersection_id str
        +owned_rules tuple~Rule~
        +get_errors() tuple
        +run() None
        -_check_rep() bool
    }

    class Simulator {
        <<Single Writer>>
        +telemetry(iid) TelemetryRecord
        +apply(requests) list~Event~
        +next_step() None
    }

    class CLIOrchestrator {
        <<main.py>>
        +run_fixed_time(...) RunResult
        +run_policy(...) RunResult
        +run_demo(...) tuple~RunResult, RunResult~
        +format_report(...) str
    }

    Thread <|-- IntersectionAgentWorker
    CLIOrchestrator --> Simulator : owns and advances
    CLIOrchestrator --> SharedState : creates and closes
    CLIOrchestrator o-- "1..*" IntersectionAgentWorker : spawns and joins
    IntersectionAgentWorker --> SharedState : waits, reads DTOs, pushes requests
    IntersectionAgentWorker --> "0..*" Rule : evaluates owned rules only
```
