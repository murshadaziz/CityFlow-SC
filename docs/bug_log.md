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

## Bug 3: Unbounded Growth of `SharedState._reported` Across Lockstep Steps

- **Component:** `src/cityflow_lite/state.py` (`SharedState.publish_telemetry`)
- **Fix Commit:** `19da246` — `fix(state): prune completed prior steps from SharedState._reported`
- **Guarding Test:** `tests/test_agent_concurrency.py::test_shared_state_prunes_completed_reported_steps`

### Symptom & Reproduction
Running lockstep simulations over `N` steps (`publish_telemetry -> mark_done -> wait_for_step -> take_requests`) cleaned up `self._requests` via `pop(step, [])`, but left every historical step key `0 .. N - 1` inside `self._reported`. At 1,200 steps, `len(state._reported)` reached 1,200 entries, and `SharedState._check_rep()` scanned every historical entry on every lock acquisition (~9% of runtime overhead at 1,200 steps and unbounded memory growth on long runs).

### Localization via Runtime Assertion
Adding the bounded-history assertion `assert len(state._reported) == 1` after each completed lockstep iteration immediately failed on step 1 with:
```text
AssertionError: assert 2 == 1
 + where 2 = len({0: {'int_1', 'int_2'}, 1: {'int_1', 'int_2'}})
```

### Root Cause
`SharedState.take_requests(step)` popped `self._requests[step]`, while `self._reported` had no pruning path anywhere in `SharedState`.

### Resolution
- Inside `SharedState.publish_telemetry(step, records)` (under `self._condition`), deleted all `prior_step < step` entries in `self._reported` for which `self._intersection_ids.issubset(reporters)`.
- Added a postcondition assertion verifying no completed prior step remains in `self._reported`, keeping `_reported` size `O(1)` during normal lockstep execution without disturbing any incomplete step.

---

## Bug 4: Barrier Timeout Exception Masking and Incomplete Worker Join in `run_policy()`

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
