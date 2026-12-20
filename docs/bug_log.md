# CityFlow-Lite Bug Fix Log

This log documents **real, non-trivial defects** uncovered during codebase auditing, testing, and peer review of **CityFlow-Lite**. Every entry records the exact reproduction, runtime-assertion localization, root cause, fix commit, and permanent guarding test.

---

## Bug 1: Lexer Token-Recognition Errors Silently Loaded Corrupted DSL Rules

- **Component:** `src/cityflow_lite/dsl/builder.py` (`build_policy`, `_ASTBuilder.visitPolicy`)
- **Fix Commit:** `a08452a` — `fix(dsl): skip rules containing lexer token-recognition errors`
- **Guarding Test:** `tests/test_dsl_builder.py::test_lexer_error_inside_rule_skips_corrupted_rule_and_keeps_valid_neighbors`

### Symptom & Reproduction
Passing a policy containing an unrecognized character inside a rule (e.g., `@` between valid tokens):
```text
RULE r1: IF waiting(lane_N1) > 10 @ THEN set_phase(int_1, NS_GREEN)
RULE r2: IF waiting(lane_E1) > 10 THEN set_phase(int_1, EW_GREEN)
```
caused `build_policy()` to record `SyntaxIssue(line=1, column=34, message="token recognition error at: '@'")`, **yet still return `Rule(id='r1', ...)` as a valid rule** (`[r.id for r in rules] == ['r1', 'r2']`) instead of skipping `r1`.

### Localization via Runtime Assertion
Running the regression assertion `assert [rule.id for rule in rules] == ["r2"]` immediately failed with `AssertionError: assert ['r1', 'r2'] == ['r2']`. Inspecting `_ASTBuilder.visitPolicy()` showed `_has_error(rule_ctx)` returned `False` for `r1` even though `listener.issues` contained an error at `(line=1, column=34)` inside `r1`'s token span `[(1, 0) .. (1, 67)]`.

### Root Cause
In ANTLR 4, lexer token-recognition errors notify `ErrorListener.syntaxError(...)` and drop the offending character inside `TrafficLexer` before tokens reach `TrafficParser`. Because the remaining tokens still formed a grammatically valid `ruleDecl`, `TrafficParser` attached neither an `ErrorNode` nor a `ctx.exception` to `RuleDeclContext`, bypassing `_has_error(rule_ctx)`.

*(Additional subtlety verified during testing: filtering against **parser** error coordinates would falsely skip a valid subsequent rule when ANTLR parser error recovery reports an offending token at the start of the next line. Therefore, span filtering must inspect **lexer** errors specifically.)*

### Resolution
- Attached a dedicated `lexer_listener = CollectingErrorListener()` on `TrafficLexer` inside `build_policy()` while keeping the shared combined `listener` for returned `issues`.
- Added `_rule_overlaps_issue(rule_ctx, lexer_issues)` to check whether any lexer `SyntaxIssue` `(line, column)` lies inside `[rule_ctx.start, rule_ctx.stop]` and skipped matching rules in `_ASTBuilder.visitPolicy()`.

---

## Bug 2: `Simulator.set_phase()` and `set_tl_phase()` Violated Their Postcondition During Active `EMERGENCY_GREEN`

- **Component:** `src/cityflow_lite/simulator.py` (`Simulator.set_phase`, `Simulator.set_tl_phase`)
- **Fix Commit:** `b8f032c` — `fix(sim): clear active emergency override in set_phase and set_tl_phase`
- **Guarding Test:** `tests/test_simulator_actions.py::test_set_phase_and_set_tl_phase_clear_active_emergency_override`

### Symptom & Reproduction
When an intersection (`int_2`) had an active `EMERGENCY_GREEN` override (via `apply([ActionRequest(..., "set_phase", ("int_2", "EMERGENCY_GREEN"))])`), calling `simulator.set_phase("int_2", "NS_GREEN")` or `simulator.set_tl_phase("int_2", 1)` completed without error, yet `simulator.telemetry("int_2")` **still reported `phase_name == "EMERGENCY_GREEN"` and `phase_id == -1`** instead of the newly selected phase.

### Localization via Runtime Assertion
Enforcing the documented postcondition (*"Ensures (post): The selected phase is active with elapsed time zero"*) via runtime assertion:
```python
assert not signal.emergency_active and self._phase_name(intersection_id) == phase_name
```
immediately localized the failure inside `set_phase()` and `set_tl_phase()`: `signal.phase_index` and `signal.phase_elapsed` were updated, but `signal.emergency_active` remained `True`, causing `_phase_name()` and `telemetry()` to ignore `signal.phase_index`.

### Root Cause
`set_tl_phase()` and `set_phase()` were implemented in Task 6b before `emergency_active` and `emergency_link_indices` were added to `_SignalState` in Task 6c. Neither setter cleared the emergency override flags when switching to a normal phase.

### Resolution
- Cleared `signal.emergency_active = False` and `signal.emergency_link_indices = ()` in both `set_tl_phase()` and `set_phase()`.
- Added explicit runtime postcondition `assert` statements verifying `not signal.emergency_active`, expected phase index/name, and `signal.phase_elapsed == 0.0` before `assert self._check_rep()`.

---

## Bug 3: Unbounded Memory/Scan Growth in `SharedState._reported` Across Lockstep Steps (Memory & Performance Defect)

- **Origin:** Baseline code (Task 11, `state.py`)
- **Component:** `src/cityflow_lite/state.py` (`SharedState.publish_telemetry`, `wait_for_step`, `mark_done`)
- **Fix Commits:** `19da246` — `fix(state): prune completed prior steps from SharedState._reported` (plus follow-up preserving `wait_for_step` semantics on pruned steps via `_contiguous_completed`)
- **Guarding Test:** `tests/test_agent_concurrency.py::test_shared_state_prunes_completed_reported_steps`

### Symptom & Reproduction
This was a memory and performance defect rather than a thread-safety or correctness error: running lockstep simulations over `N` steps cleaned up `self._requests` via `pop(step, [])`, but left every historical step key `0 .. N - 1` inside `self._reported`. At 1,200 steps, `len(state._reported)` reached 1,200 entries, and `SharedState._check_rep()` scanned every historical entry on every lock acquisition (~9% of runtime at 1,200 steps and unbounded memory growth on long runs).

### Localization via Runtime Assertion
Adding the bounded-history assertion `assert len(state._reported) == 1` after each completed lockstep iteration immediately failed on step 1 with:
```text
AssertionError: assert 2 == 1
 + where 2 = len({0: {'int_1', 'int_2'}, 1: {'int_1', 'int_2'}})
```

### Root Cause
`SharedState.take_requests(step)` popped `self._requests[step]`, while `self._reported` had no pruning path anywhere in `SharedState`. In addition, naively deleting pruned keys from `_reported` caused `wait_for_step(0)` to time out and return `False` once step `1` was published.

### Resolution
- Added a contiguous completion watermark `self._contiguous_completed = -1` inside `SharedState` (checked in `_check_rep()`).
- Inside `publish_telemetry(step, records)` (under `self._condition`), advanced `_contiguous_completed` across contiguous completed prior steps and popped them from `self._reported`, keeping `_reported` size `O(1)`.
- Updated `wait_for_step(step)` to treat `step <= self._contiguous_completed` as already complete (returning `True`), and `mark_done(step, iid)` to ignore stale `step <= self._contiguous_completed` calls so pruned entries are never recreated.

---

## Bug 4: Barrier Timeout Exception Masking and Incomplete Worker Join in `run_policy()` (Task 12 Review Defect)

- **Origin:** Introduced during initial Task 12 implementation (`34606e2`) and caught during peer review before Task 13b
- **Component:** `src/cityflow_lite/main.py` (`run_policy`)
- **Fix Commits:** `d450d70` — `fix(cli): harden shutdown, CLI error exit, and UML accuracy`; `efe6c5a` — `docs: refine thread safety reasoning and test stuck-worker/runtime errors`
- **Guarding Test:** `tests/test_main.py::test_barrier_timeout_is_not_masked_and_joins_other_workers`

### Symptom & Reproduction
When one intersection worker (`agent-int_1`) blocked inside its evaluator longer than `step_timeout`, `run_policy()` raised `RuntimeError("lockstep barrier timed out ...")`, entered `finally:`, and executed:
```python
for worker in workers:
    worker.join(timeout=2.0)
    assert not worker.is_alive(), f"worker {worker.name} failed to shut down"
```
This failed in three ways: (1) `AssertionError` inside `finally` masked the original `RuntimeError`, (2) raising on the first stuck worker skipped calling `join()` on the remaining peer workers, and (3) non-daemon stuck workers kept the Python process alive after `run_policy()` exited.

### Localization via Runtime Assertion
Forcing a slow evaluator on `int_1` with `step_timeout=0.05` caused `pytest.raises(RuntimeError)` to fail because `AssertionError: worker agent-int_1 failed to shut down` replaced the timeout `RuntimeError`, and peer workers remained unjoined.

### Root Cause
Using `assert not worker.is_alive()` inside the `finally` join loop both aborted cleanup early and overwrote any active exception (and disappeared silently under `python -O`).

### Resolution
- Marked workers `worker.daemon = True` before `start()` and moved `worker.start()` inside `try`.
- Recorded any `primary_error` in `except BaseException`, joined **every** started worker in `finally`, logged stuck worker names, and only raised a shutdown `RuntimeError` when `primary_error is None`.

---

## Bug 5: Inverted `road_B` / `road_D` Endpoints and Contradictory `roadLinks` in `examples/roadnet.json`

- **Origin:** Baseline sample network (`examples/roadnet.json`)
- **Component:** `examples/roadnet.json` (plus downstream routing/preset alignment in `src/cityflow_lite/web_server.py`)
- **Fix Commit:** `364a415` — `fix(roadnet,policy): restore clockwise 2x2 loop endpoints and tune r4`
- **Guarding Test:** `tests/test_roadnet_json.py::test_sample_roadnet_forms_connected_loop_for_all_intersections`

### Symptom & Reproduction
Although the 2×2 sample network was intended to form a clockwise loop (`int_1 -> road_A -> int_2 -> road_C -> int_4 -> road_D -> int_3 -> road_B -> int_1`), `road_B` started at `int_1` (ending at `int_3`) and `road_D` started at `int_3` (ending at `int_4`). As a result, all traffic flowed down a dead-end DAG into `int_4`, `road_B` carried zero vehicles, `int_1` had zero incoming roads (making `RULE r6` on `road_B -> int_1` unreachable), and contradictory dummy `roadLinks` allowed impossible shortcuts such as `route(roadnet, "road_A", "road_B") == ("road_A", "road_B")`.

### Localization via Runtime Assertion
Running a connectivity assertion across the 4 intersections (`assert route(roadnet, start_road, end_road) == expected_clockwise_path`) immediately failed: `road_B` and `road_D` pointed into `int_3`/`int_4` with no exit back to `int_1`, and `int_1` listed dummy links referencing roads that did not terminate at `int_1`.

### Root Cause
Inconsistent `startIntersection`/`endIntersection` assignments on `road_B` and `road_D` combined with placeholder `roadLinks` copied across intersections in the initial sample JSON.

### Resolution
- Reversed `road_B` to `int_3 -> int_1` (`lane_N1`) and `road_D` to `int_4 -> int_3` (`lane_E2`).
- Removed contradictory dummy `roadLinks` and updated `availableRoadLinks` on `int_1..int_4` so each intersection exposes its true clockwise `turn_right` link matching its signal phase (`int_1`: `NS_GREEN`, `int_2`: `EW_GREEN`, `int_3`: `EW_GREEN`, `int_4`: `NS_GREEN`).
- Tuned `RULE r4` in `policies/rules.tl` to require `waiting(lane_E1) > 3` before setting `int_2` to `EW_GREEN`, preventing empty-road churn.
- Updated `rush_flows` in `src/cityflow_lite/web_server.py` to valid clockwise routes.

---

## Bug 6: O(N²) Pending-Spawn Scan and Redundant `_check_rep()` Overhead in `Simulator` (Performance Defect)

- **Origin:** Baseline `Simulator` (`src/cityflow_lite/simulator.py`)
- **Component:** `src/cityflow_lite/simulator.py` (`_release_pending_spawns`, `telemetry`, `get_lane_waiting_vehicle_count`, `_check_rep`)
- **Fix Commit:** `35e9c04` — `perf(sim): optimize pending spawns and checkRep; integrate recursive routing and complete contracts`
- **Guarding Test:** `tests/test_simulator.py::test_saturated_pending_spawn_queue_stays_fast_and_preserves_invariants`

### Symptom & Reproduction
Running a 300-step policy simulation with runtime assertions enabled took **15.76 seconds** (`cProfile` trace). When entry lanes saturated, `_release_pending_spawns()` repeatedly constructed temporary `Vehicle` objects and rescanned occupied lanes for every single queued spawn targeting the same full `(lane_key, length)` pair. Simultaneously, `telemetry()` called `get_lane_waiting_vehicle_count()`, triggering redundant full-network `_check_rep()` sweeps, and `_check_rep()` re-validated immutable already-finished vehicles on every call (5.59s in `Vehicle._check_rep()` across 392,274 calls).

### Localization via Profiling & Assertions
Profiling 300 steps with `cProfile` isolated `Simulator._check_rep()` at `12.65s / 15.76s` (6,005 calls), `telemetry()` at `10.36s`, `Vehicle._check_rep()` at `5.59s`, `Lane._check_rep()` at `2.22s`, and `_release_pending_spawns()` at `2.06s`.

### Root Cause
Lack of per-pass lane-block memoization inside `_release_pending_spawns()`, an internal call from `telemetry()` to a public contract-checked getter, and redundant re-verification of frozen completed `Vehicle` instances inside `_check_rep()`.

### Resolution
- Added a per-pass `blocked_lane_lengths` set inside `_release_pending_spawns()` to skip redundant `Vehicle` allocations and `_can_insert()` scans for already-blocked `(lane_key, length)` pairs.
- Extracted `_lane_waiting_counts_unchecked()` used by both `telemetry()` and `get_lane_waiting_vehicle_count()` to eliminate duplicate `_check_rep()` invocations.
- Cached verified frozen completed vehicle IDs in `_verified_finished_ids` and read frozen attributes directly (`lane.capacity`, `lane.length`, `intersection.road_links`) inside `_check_rep()` while keeping every invariant check active.
- Result: 300-step combined fixed + policy runtime with assertions ON dropped to **~1.61s** (~10× faster).

---

## Bug 7: Single-Link `EMERGENCY_GREEN` Deadlocked Ambulances Behind Queued Turning Cars on Shared Approach Roads

- **Origin:** `Simulator._nearest_emergency_movement()` (`src/cityflow_lite/simulator.py`)
- **Component:** `src/cityflow_lite/simulator.py` (`_nearest_emergency_movement`)
- **Fix Commit:** `92f5119` — `feat(examples): add twin 4-way bidirectional arterial scenario, 14-rule policy, and approach-wide emergency green`
- **Guarding Test:** `tests/test_simulator_actions.py::test_emergency_opens_full_approach_to_prevent_turning_car_deadlock`

### Symptom & Reproduction
On the twin 4-way bidirectional arterial (`examples/arterial_roadnet.json`), a straight-through emergency ambulance on `road_w_in` (or `road_mid_e`) approached `int_1` (or `int_2`) behind a queued left-turning car heading to `road_n1_out` (or `road_n2_out`). When `EMERGENCY_GREEN` triggered, the intersection froze in emergency mode for **3,558 of 3,600 steps**, trapping all NS cross-traffic (`unfinished_vehicles = 456` vs `101` fixed-time).

### Localization via Runtime Trace
Inspecting the head of `road_mid_e` at step 80 showed:
- Active emergency override: `emergency_link_indices = (6,)` (`road_mid_e -> road_e_out` straight only).
- Front vehicle at position `300.0m`: `flow_2_3` targeting `road_n2_out` (link `8`, left turn).
Because link `8` remained closed while link `6` stayed locked open for the blocked ambulance behind it, neither vehicle could ever move.

### Root Cause
`_nearest_emergency_movement()` returned only the single `(intersection_id, start_road, end_road)` movement tuple of the emergency vehicle, blocking queued vehicles ahead of it on the same approach road that needed to turn.

### Resolution
- Updated `_nearest_emergency_movement()` to return all link indices originating from the nearest emergency vehicle's approach road (`link.start_road == start_road`) while keeping all competing approaches closed.
- Result on the twin 4-way arterial (3,600 steps, `-O`): emergency preemption cleanly cleared every ambulance (~5.4s per ambulance at `int_1`, ~6.4s at `int_2`), cutting average travel time from `95.76s` to **`73.62s` (-23.1%)** and unfinished vehicles from `101` to **`78` (-22.8%)**.
