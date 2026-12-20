# CityFlow-Lite Thread Safety & Concurrency Proof

This document explains how **CityFlow-Lite** executes per-intersection DSL agent workers concurrently while guaranteeing **zero data races**, **zero deadlocks**, and **deterministic outcomes** for any fixed random seed.

---

## 1. Execution Model & Threads

During a policy-controlled run (`src/cityflow_lite/main.py:run_policy`), two categories of threads exist:

| Thread | Count | Entrypoint | Role |
| :--- | :---: | :--- | :--- |
| **Main / Simulator Thread** | 1 | `run_policy()` | Sole owner of `Simulator`. Collects telemetry, publishes step `k`, waits at the lockstep barrier, collects sorted requests, calls `Simulator.apply()` and `Simulator.next_step()`, and orchestrates shutdown. |
| **Intersection Agent Workers** | `N` (1 per intersection) | `IntersectionAgentWorker.run()` | Daemon worker threads (`daemon=True`) that wait for telemetry at step `k`, evaluate only their owned DSL rules via `evaluate()`, push `ActionRequest`s, and report step completion. |

---

## 2. Shared Data Structures Inventory

Every object touched by more than one thread is accounted for below:

| Shared Structure | Module | Readers | Writers | Synchronization / Protection | Why No Race Condition |
| :--- | :--- | :--- | :--- | :--- | :--- |
| `SharedState._current_step` | `state.py` | Main, Workers | Main (`publish_telemetry`) | `SharedState._lock` (via `_condition`) | All reads/writes occur inside `with self._condition:` / `with self._lock:`. |
| `SharedState._telemetry` | `state.py` | Main (`get_telemetry`), Workers (`wait_for_telemetry`) | Main (`publish_telemetry`) | `SharedState._lock` (via `_condition`) | Replaced atomically with a freshly copied dict of frozen `TelemetryRecord` values under `_lock`. |
| `SharedState._requests` | `state.py` | Main (`take_requests`) | Main (`publish_telemetry`), Workers (`push_requests`), Main (`take_requests` pops step) | `SharedState._lock` | Workers append validated lists under `_lock`; `take_requests(step)` atomically pops and sorts under `_lock`. |
| `SharedState._reported`, `_contiguous_completed` | `state.py` | Main (`wait_for_step`), Workers (`mark_done`) | Main (`publish_telemetry`), Workers (`mark_done`) | `SharedState._lock` (via `_condition`) | All reads/updates occur inside `with self._condition:`; completed contiguous steps `< _current_step` advance `_contiguous_completed` and are pruned cleanly while `wait_for_step` still returns `True` for pruned steps. |
| `SharedState._closed` | `state.py` | Main (`wait_for_step`), Workers (`wait_for_telemetry`) | Main (`close`) | `SharedState._lock` (via `_condition`) | Mutated and read exclusively under `_condition`, followed by `notify_all()`. |
| `SharedState._intersection_ids` | `state.py` | Main, Workers | Main (`__init__` only, before thread start) | **Immutability** (`frozenset[str]`) | Read-only after construction; safe publication before `worker.start()`. |
| `IntersectionAgentWorker._errors` | `agent.py` | Main (`get_errors`) | Worker (`_record_error`) | Per-worker `self._error_lock` (`threading.Lock`) | Every append and snapshot read holds `_error_lock`; `get_errors()` returns a defensive `tuple` copy (no rep exposure). |
| `IntersectionAgentWorker._owned_rules`, `_intersection_id`, `_evaluator` | `agent.py` | Main (`owned_rules`, `intersection_id`), Worker (`run`) | Main (`__init__` only, before `start()`) | **Immutability** (`tuple[Rule, ...]`, `str`) | Assigned before `Thread.start()` (happens-before barrier) and never mutated afterward. |
| `stop_event` | `main.py`, `agent.py`, `state.py` | Workers (`run`, `wait_for_telemetry`) | Main (`run_policy` `finally`) | **Thread-safe stdlib type** (`threading.Event`) | `threading.Event` uses internal synchronization for `set()` and `is_set()`. |
| `TelemetryRecord`, `ActionRequest`, `Event`, `EventLog` | `dto.py` | Main, Workers | Constructed once (never mutated) | **Immutability** (`@dataclass(frozen=True)`) | Constructors defensively copy mappings to `MappingProxyType` and sequences to `tuple`. Zero mutable state is shared. |
| `Rule`, `Action`, `Cond`, `Expr` AST nodes | `dsl/ast_nodes.py` | Workers (`evaluate`), Main (`validate_policy`) | Main (`build_policy` before `start()`) | **Immutability** (`@dataclass(frozen=True)`) | Frozen recursive dataclasses with tuple argument lists; pure `evaluate()` never mutates ASTs. |
| `RoadNet` (and `Road`, `Lane`, `Intersection`, `RoadLink`, `TrafficLight`) | `roadnet.py` | Main (`Simulator`, `validate_policy`), Workers (`__init__` via `rule_owner`) | Main (`load_roadnet` before `start()`) | **Immutability** (`@dataclass(frozen=True, slots=True)`) | Frozen ADTs with `tuple` fields and `MappingProxyType` getters. |
| `Simulator` (and internal `_signals`, `_lane_vehicles`, `_active_vehicles`, `_pending_spawns`, `_flows`) | `simulator.py` | **Main thread only** | **Main thread only** | **Thread Confinement (Single Writer)** | Workers never hold a reference to `Simulator`. Only the main thread reads or mutates simulator state. |
| `config` and `flows` inputs | `main.py`, `simulator.py` | **Main thread only** | **Main thread only** | **Thread Confinement** | Loaded on the main thread and passed exclusively to `Simulator`; never shared with worker threads. |
| `_LOGGER` | `agent.py`, `main.py` | — | Main, Workers | **Thread-safe stdlib module** (`logging`) | Python's `logging` module serializes handler emission with internal module/handler locks. |

---

## 3. Why Data Races Cannot Occur

CityFlow-Lite enforces race-freedom through four thread-safety strategies plus canonical request ordering:

1. **Thread Confinement (Single-Writer Simulator):**
   All mutable traffic simulation state lives inside `Simulator`, which is created, queried (`telemetry`), updated (`apply`, `next_step`), and read for metrics exclusively on the main thread. `IntersectionAgentWorker.__init__` never receives a `Simulator` reference. Similarly, `config`/`flows` inputs and worker loop state (`last_step`, local `requests` list) are confined to their owning threads.
2. **Strict Immutability Across Thread Boundaries:**
   Every object crossing between the main thread and worker threads—`TelemetryRecord`, `ActionRequest`, `Rule` AST nodes, and `RoadNet`—is a frozen dataclass whose collections are copied into `MappingProxyType` or `tuple` in `__post_init__`. Even if a caller attempts to mutate a telemetry map or AST node, Python raises `TypeError` / `FrozenInstanceError`.
3. **Thread-Safe Standard Library Types:**
   `threading.Event` (`stop_event`) and `logging.Logger` (`_LOGGER`) provide internally synchronized operations for cross-thread shutdown signaling and diagnostics.
4. **Monitor Pattern on `SharedState` & Dedicated Error Lock:**
   `SharedState` encapsulates one `threading.Lock` (`self._lock`) and one `threading.Condition` (`self._condition = threading.Condition(self._lock)`) sharing that exact same underlying lock. Every public method validates arguments first and then acquires `self._lock` or `self._condition` before reading or modifying any shared mutable field, asserting `self._check_rep()` on entry and exit while holding the lock. Each worker guards its `_errors` list with its own `_error_lock` and exposes only an immutable tuple copy.
5. **Deterministic Ordering Independent of Thread Scheduling:**
   Although worker threads evaluate step `k` concurrently and may call `push_requests(k, ...)` in arbitrary OS-scheduled order, `wait_for_step(k)` blocks until every registered intersection has called `mark_done(k, iid)`. Only after all workers finish does the main thread call `take_requests(k)`, which atomically removes step `k`'s list under `_lock` and returns a tuple sorted by:
   ```python
   (req.intersection_id, req.rule_index, req.rule_id, req.name, tuple(str(arg) for arg in req.args))
   ```
   Consequently, on normal runs `Simulator.apply()` always receives requests in identical canonical order for a fixed seed, independent of thread interleaving. The only non-deterministic inputs are the wall-clock safety timeouts (`step_timeout` and the `2.0 s` join timeout), which affect failure/abort paths only.

---

## 4. Why Deadlocks and Hanging Barriers Cannot Occur

### 4.1 Lock Hierarchy & Absence of Nested Locks
Only two application-level locks exist anywhere in the codebase:
1. `SharedState._lock` (shared with `SharedState._condition`)
2. `IntersectionAgentWorker._error_lock` (one independent lock per worker)

**Invariant (Zero Lock Nesting):**
- No `SharedState` method calls into any `IntersectionAgentWorker` method, evaluator callback, or external lock while holding `SharedState._lock`.
- `IntersectionAgentWorker._record_error()` and `get_errors()` acquire `_error_lock` solely to append/copy a tuple of `(step, rule_id, message)` strings and release it immediately without calling any `SharedState` method.
- `IntersectionAgentWorker.run()` calls `self._evaluator(rule, telemetry)` **outside** all locks.

Because no thread ever holds one lock while attempting to acquire another, Coffman's **Hold-and-Wait** and **Circular Wait** conditions are impossible. Therefore, lock-cycle deadlock cannot happen.

### 4.2 Condition Variable Discipline (No Missed or Spurious Wakeups)
- **Predicates checked in `while` loops:** Both `wait_for_telemetry` (`state.py:184`) and `wait_for_step` (`state.py:302`) evaluate their wait conditions inside `while` loops under `with self._condition:`, making spurious wakeups harmless.
- **Broadcast wakeups under lock:** `publish_telemetry`, `mark_done`, and `close` all mutate state and call `self._condition.notify_all()` while holding `self._condition`. A worker cannot miss a wakeup between checking the predicate and entering `wait()`.
- **Bounded polling on `stop_event`:** `wait_for_telemetry` passes `timeout=poll_interval` (default `0.05 s`) to `_condition.wait(...)` and checks `stop_event.is_set() or self._closed` on every iteration, preventing a hang even if `stop_event` is set before `close()` is called.

### 4.3 Fault Isolation at the Lockstep Barrier
If a worker thread exited early during rule evaluation without reporting completion, the main thread would stall in `wait_for_step(k)`. `IntersectionAgentWorker.run()` mitigates this in two ways:
1. Every call to `self._evaluator(rule, telemetry)` is wrapped in `try / except DSLRuntimeError` and `except Exception`, logging the error into `_errors` and continuing with the remaining rules.
2. `self._shared_state.mark_done(step, self._intersection_id)` is placed inside a `finally:` block (`agent.py:192-193`), guaranteeing every worker that begins step `k` reports step `k` done.
3. **Theoretical boundary:** `ActionRequest(...)` construction and `push_requests(...)` sit outside the inner evaluator `try`. If either were ever to raise unexpectedly, `finally` would still complete the current step `k` via `mark_done`, the worker would exit, and the bounded `step_timeout` on step `k + 1` would raise `RuntimeError` cleanly instead of deadlocking forever.

### 4.4 Timeout Semantics & Clean Shutdown Protocol
- **Bounded barrier wait:** `run_policy()` calls `state.wait_for_step(step, timeout=step_timeout)`. Note that `wait_for_step()` returns `False` on **both** a timeout and `state.close()`; callers treat `False` as an aborted barrier and raise `RuntimeError`.
- **Ordered teardown in `finally` (`main.py:251-263`):**
  1. `stop_event.set()` — signals every worker loop to terminate.
  2. `state.close()` — sets `_closed = True` and calls `_condition.notify_all()`, immediately unblocking all threads waiting inside `wait_for_telemetry` or `wait_for_step`.
  3. `worker.join(timeout=2.0)` — iterates over **all** started workers without aborting on the first slow thread.
  4. If any worker remains alive after joining, its name is logged; if no primary exception is active, `run_policy()` raises `RuntimeError("workers failed to shut down cleanly: ...")`, whereas an active primary exception (such as a barrier timeout) is preserved without masking.
  5. Workers are marked `daemon = True` before `start()`, so even an externally hung evaluator cannot keep the Python process alive after `run_policy()` raises.

---

## 5. Verification Mapping & Caveats

### Automated Concurrency Tests
| Safety Property | Verified By |
| :--- | :--- |
| SharedState preconditions, timeout, and `close()` wakeup | `tests/test_agent_concurrency.py::test_shared_state_validation_and_timeout` |
| 4 workers × 60 lockstep steps: zero lost/duplicated requests | `tests/test_agent_concurrency.py::test_four_workers_lockstep_many_iterations_no_lost_or_duplicated_requests` |
| Disjoint rule ownership partitioning across workers | `tests/test_agent_concurrency.py::test_workers_only_own_and_emit_owned_rules` |
| Determinism across repeated runs with identical seed | `tests/test_agent_concurrency.py::test_deterministic_lockstep_simulation_for_same_seed`, `tests/test_main.py::test_policy_and_fixed_time_are_deterministic_and_clean_up_threads` |
| `DSLRuntimeError` logged/skipped without killing worker and surfaced in report | `tests/test_agent_concurrency.py::test_dsl_runtime_error_is_logged_and_worker_stays_alive`, `tests/test_main.py::test_worker_runtime_errors_are_counted_and_reported` |
| Unexpected worker exception does not deadlock lockstep barrier | `tests/test_agent_concurrency.py::test_unexpected_exception_in_worker_does_not_deadlock_step` |
| Clean shutdown before first telemetry step | `tests/test_agent_concurrency.py::test_clean_shutdown_before_any_telemetry` |
| Barrier timeout raises `RuntimeError` without masking, joins peers, and uses daemon workers | `tests/test_main.py::test_barrier_timeout_is_not_masked_and_joins_other_workers` |

### Engineering Note on Runtime Overhead
`SharedState.publish_telemetry(step, ...)` advances `_contiguous_completed` and prunes completed prior entries from `self._reported` under `_lock`, keeping `self._reported` bounded at `O(1)` size during contiguous lockstep execution while preserving `wait_for_step(old_step) == True` and ignoring stale `mark_done(old_step)` calls (verified by `test_shared_state_prunes_completed_reported_steps`). Profiling shows the primary runtime cost in long policy runs is on the main thread inside `Simulator.telemetry(iid)` (called once per intersection per step, recomputing network-wide maps and running `Simulator._check_rep()`); this is single-threaded and does not affect thread safety or determinism.
