# CityFlow-Lite Architecture Overview

**CityFlow-Lite** is a deterministic microscopic traffic simulator controlled by an external Domain-Specific Language (DSL) rule engine and concurrent per-intersection worker threads. The system strictly separates **simulation physics/state** from **decision policy** ("code as data").

---

## 1. High-Level System Architecture

```mermaid
flowchart LR
    subgraph Inputs["Configuration & Policy Inputs"]
        CFG["examples/config.json"]
        NET["examples/roadnet.json"]
        FLW["examples/flow.json"]
        POL["policies/rules.tl"]
    end

    subgraph DSL["DSL Front-End & Validator"]
        ANTLR["TrafficLexer & TrafficParser (ANTLR 4.13.2)"]
        ERR["CollectingErrorListener -> SyntaxIssue"]
        AST["_ASTBuilder -> Immutable Rule AST"]
        VAL["validate_policy & rule_owner"]
    end

    subgraph Runtime["Lockstep Multi-Threaded Runtime"]
        MAIN["main.py Orchestrator (Main Thread)"]
        SIM["Simulator (Single Writer)"]
        STATE["SharedState Monitor (1 Lock + 1 Condition)"]
        W1["IntersectionAgentWorker (int_1)"]
        W2["IntersectionAgentWorker (int_2)"]
        WN["IntersectionAgentWorker (int_N)"]
        EVAL["Pure Interpreter: evaluate(rule, telemetry)"]
    end

    subgraph Output["Auditable Output"]
        LOG["EventLog (Immutable Events)"]
        RPT["CLI Fixed-time vs Policy Report"]
    end

    CFG --> MAIN
    FLW --> MAIN
    NET --> SIM
    NET --> W1
    NET --> W2
    NET --> WN
    POL --> ANTLR
    ANTLR --> ERR
    ANTLR --> AST
    AST --> VAL
    VAL --> MAIN
    MAIN -- "owned rules (rule_owner)" --> W1
    MAIN -- "owned rules (rule_owner)" --> W2
    MAIN -- "owned rules (rule_owner)" --> WN

    MAIN --> SIM
    SIM -- "TelemetryRecord (frozen)" --> STATE
    STATE -- "wait_for_telemetry()" --> W1
    STATE -- "wait_for_telemetry()" --> W2
    STATE -- "wait_for_telemetry()" --> WN
    W1 -.-> EVAL
    W2 -.-> EVAL
    WN -.-> EVAL
    W1 -- "ActionRequest (frozen)" --> STATE
    W2 -- "ActionRequest (frozen)" --> STATE
    WN -- "ActionRequest (frozen)" --> STATE
    STATE -- "take_requests() sorted" --> MAIN
    MAIN -- "apply(requests)" --> SIM
    SIM -- "Event list" --> LOG
    LOG --> RPT
```

---

## 2. Lockstep Execution Sequence

Each simulation step `k` runs in **strict lockstep**. Workers evaluate rules concurrently against immutable telemetry snapshots, while **only the main simulator thread** mutates `Simulator`. This eliminates data races and guarantees deterministic execution for any fixed seed regardless of OS thread scheduling.

```mermaid
sequenceDiagram
    autonumber
    participant Main as Main Thread (main.py)
    participant Sim as Simulator (Single Writer)
    participant State as SharedState (Monitor)
    participant W1 as Worker int_1 (Thread)
    participant W2 as Worker int_2..N (Threads)

    Note over Main,W2: Startup: parse & validate policy, spawn 1 worker per intersection

    loop For each step k = 0 .. steps - 1
        Main->>Sim: telemetry(iid) for each intersection
        Sim-->>Main: dict[iid, TelemetryRecord] (frozen, read-only maps)

        Main->>State: publish_telemetry(k, records)
        activate State
        Note right of State: Acquire _lock, set _current_step=k, notify_all()
        State-->>W1: wake from wait_for_telemetry(last_step < k)
        State-->>W2: wake from wait_for_telemetry(last_step < k)
        deactivate State

        par Concurrent Rule Evaluation (No Simulator Access)
            W1->>W1: evaluate(rule, telemetry) for owned rules
            Note right of W1: DSLRuntimeError caught, logged & skipped
            opt Any rule condition is true
                W1->>State: push_requests(k, requests)
            end
            W1->>State: mark_done(k, "int_1") [in finally]
        and
            W2->>W2: evaluate(rule, telemetry) for owned rules
            opt Any rule condition is true
                W2->>State: push_requests(k, requests)
            end
            W2->>State: mark_done(k, iid) [in finally]
        end

        Main->>State: wait_for_step(k, timeout)
        Note right of State: Wait on _condition until all workers report step k
        alt All workers report before timeout
            State-->>Main: True (all workers done)

            Main->>State: take_requests(k)
            Note right of State: Pop and sort by (intersection_id, rule_index, rule_id, name, args)
            State-->>Main: tuple[ActionRequest, ...] (deterministic order)

            Main->>Sim: apply(list(requests))
            Note left of Sim: Resolve conflicts: EMERGENCY_GREEN, lowest rule_index, min_green, non-phase actions
            Sim-->>Main: list[Event] (applied=True/False)

            Main->>Sim: next_step()
            Note left of Sim: Advance vehicles via next_speed, cross open links, advance signals, spawn flows
        else Barrier timeout or state closed
            State-->>Main: False
            Main->>Main: raise RuntimeError (triggers finally cleanup)
        end
    end

    Note over Main,W2: Clean Shutdown (finally block)
    Main->>Main: stop_event.set()
    Main->>State: close() -> _condition.notify_all()
    W1-->>Main: exits loop, join() completes
    W2-->>Main: exits loop, join() completes
```

---

## 3. Core Architectural Principles

1. **Single-Writer Concurrency Model:**
   `IntersectionAgentWorker` threads never hold a reference to `Simulator`. They only read frozen `TelemetryRecord` DTOs and emit frozen `ActionRequest` DTOs through `SharedState`. Only the main thread invokes `Simulator.apply()` and `Simulator.next_step()`.
2. **Deterministic Multi-Threading:**
   Even though workers finish step `k` in arbitrary OS thread order, `SharedState.take_requests(k)` sorts all collected `ActionRequest`s by `(intersection_id, rule_index, rule_id, name, args)` before passing them to `Simulator.apply()`. Given the same seed, two runs always produce identical events and travel times.
3. **Rule Ownership Partitioning:**
   Each parsed rule belongs to exactly one intersection (`dsl/policy.py:rule_owner`): the first argument of its action if it is an intersection id, or the end intersection of its first road argument (e.g., `reroute(road_C, road_D)` belongs to `int_4`). Every worker filters rules at construction time and evaluates only its own partition.
4. **Conflict Resolution Policy (`Simulator.apply`):**
   At most one phase transition applies per intersection per step:
   - `set_phase(int, EMERGENCY_GREEN)` overrides all other phase actions and bypasses `min_green`.
   - Otherwise, the earliest rule in the policy file (lowest `rule_index`) wins.
   - Non-emergency phase changes are ignored if `phase_time < min_green`.
   - Non-phase actions (`extend_green`, `set_cycle`, `reroute`) may combine with a phase change (first rule per action type wins).
   - Every evaluated request produces an immutable `Event(applied=True | False)` for full auditability.
5. **Defensive Contracts & Representation Invariants:**
   Every ADT documents its Abstraction Function (`AF`) and Representation Invariant (`RI`), verified by `assert self._check_rep()` on entry and exit of public methods. All DTOs are `@dataclass(frozen=True)` and defensively copy collections into `tuple` and `MappingProxyType`.

---

## 4. Module Directory Map

| Module | Responsibility |
| :--- | :--- |
| `src/cityflow_lite/dto.py` | Frozen DTOs (`TelemetryRecord`, `ActionRequest`, `Event`, `EventLog`) with `MappingProxyType` and `tuple` defensive copying. |
| `src/cityflow_lite/roadnet.py` | Immutable road network ADTs (`Lane`, `Road`, `RoadLink`, `TrafficLight`, `Intersection`, `RoadNet`) and strict `load_roadnet()` JSON loader. |
| `src/cityflow_lite/routing.py` | Recursive DFS road-to-road pathfinder (`route()`) with explicit base cases, visited-set termination guarantee, and `NoRouteError`. |
| `src/cityflow_lite/vehicle.py` | Frozen `Vehicle` ADT and safe car-following kinematics (`next_speed()`). |
| `src/cityflow_lite/simulator.py` | Single-writer simulation engine: flow spawning, car-following movement, signal cycles, emergency override, conflict resolution, and travel-time metrics. |
| `grammar/Traffic.g4` & `dsl/generated/` | ANTLR 4.13.2 grammar (precedence `NOT` > `AND` > `OR`, `ruleDecl` to avoid `RuleContext` collision) and generated lexer/parser/visitor. |
| `src/cityflow_lite/dsl/ast_nodes.py` | Frozen recursive AST nodes (`Rule`, `Action`, `Not`, `And`, `Or`, `Compare`, `InRange`, `Call`, `Number`, `Name`). |
| `src/cityflow_lite/dsl/errors.py` | `SyntaxIssue` DTO and `CollectingErrorListener` replacing ANTLR's default console listener. |
| `src/cityflow_lite/dsl/builder.py` | `_ASTBuilder(TrafficVisitor)` and `build_policy()` with per-rule syntax error recovery. |
| `src/cityflow_lite/dsl/interpreter.py` | Pure recursive evaluator `evaluate(rule, telemetry)` and `DSLRuntimeError`. |
| `src/cityflow_lite/dsl/policy.py` | `rule_owner()` partitioning and `validate_policy()` semantic validation against `RoadNet`. |
| `src/cityflow_lite/state.py` | Thread-safe `SharedState` monitor (`1 Lock + 1 Condition`) coordinating lockstep barriers. |
| `src/cityflow_lite/agent.py` | `IntersectionAgentWorker(threading.Thread)` sense-evaluate-propose loop with fault isolation (`DSLRuntimeError` and unexpected exceptions never deadlock lockstep). |
| `src/cityflow_lite/main.py` | CLI demo runner (`run_fixed_time`, `run_policy`, `run_demo`, `format_report`) comparing policy control vs. fixed-time lights. |
