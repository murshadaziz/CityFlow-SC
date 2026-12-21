# CityFlow-Lite

A deterministic Python microscopic traffic simulator controlled by an external **Domain-Specific Language (DSL)** rule engine and concurrent per-intersection worker threads — built for **SE-314 Software Construction** (NUST SEECS, BESE-15B).

Inspired by [CityFlow](https://github.com/cityflow-project/CityFlow), CityFlow-Lite keeps simplified road networks, vehicle flows, and car-following kinematics while separating traffic-light control policy into a human-readable `.tl` rule file parsed with **ANTLR 4.13.2**.

## Team
- **Murshad Aziz** (`508792`)
- **Manahil Faran** (`511190`)
- **Danyal Aqeel** (`503823`)

---

## Setup

Requires **Python 3.11+**.

```bash
python -m venv .venv
# Windows (PowerShell):
.\.venv\Scripts\Activate.ps1
# Linux / macOS:
# source .venv/bin/activate

pip install -r requirements.txt
```

*(Java is only needed if regenerating ANTLR parser files from `grammar/Traffic.g4`; generated Python files are already committed in `src/cityflow_lite/dsl/generated/`.)*

---

## Running Tests

```bash
pytest -q
```

All **182 tests** cover immutable DTOs, road-network ADTs and clockwise loop JSON validation, recursive DFS routing (integrated directly into `Simulator`), car-following physics, simulator spawning/signals/conflict resolution/approach-wide emergency override, ANTLR grammar & precedence, AST builder error recovery, rule interpreter, 10-rule baseline & 14-rule arterial policy validation, lockstep multi-threaded workers, the CLI demo (arterial, baseline, and multi-corridor rush), and the live web server (including `fixed_view` split comparison, effective-vs-NOOP diffing, and topology-aware on-demand emergency preemption).

---

## Running the Interactive Web UI

Launch the golden-ratio **60:30:10** live simulation instrument (backed by the real lockstep workers and ANTLR validator):

```bash
# Windows PowerShell (default: Twin 4-Way Bidirectional Arterial):
$env:PYTHONPATH = "src"
python -m cityflow_lite.web_server --host 127.0.0.1 --port 8765 --preset arterial
```

Then open `http://127.0.0.1:8765` (`Space` run/pause, `S` step +1, `E` spawn emergency vehicle approaching `int_1`, `V` cycle `POLICY / FIXED / SPLIT` view, `I` isometric view, `R` reset).

- **Topology presets:** `ARTERIAL` (default) loads the CityFlow-style twin 4-way bidirectional corridor (`examples/arterial_roadnet.json`, `examples/arterial_flow.json`, `policies/arterial_rules.tl` with 14 rules across 2 signalized junctions and 6 virtual boundary portals); `RUSH LOOP` and `BASELINE` render the 2x2 clockwise loop (`examples/roadnet.json`, `policies/rules.tl`).
- **Live `POLICY | FIXED | SPLIT` comparison (`V`):** Renders the DSL-controlled network and same-seed fixed-time baseline side by side in lockstep (stacked top/bottom in `SPLIT` mode) from a single snapshot.
- **Coordinate-driven bidirectional renderer:** Right-hand dual carriageways with center medians, dashed lane dividers, zebra crosswalks, per-arm signal stop bars, smooth straight/turn vectors, and uncluttered hover tooltips.
- **Honest rule telemetry (`E / F`):** Signal Veridian **`APPLIED`** highlights only state-changing actions (`effective_now`); idempotent repeats show quiet slate **`NOOP`**, and blocked/losing requests show amber **`HOLD`**.
- **On-demand preemption (`+ EMG`):** Injects an emergency vehicle on the active entry corridor (`road_w_in -> road_mid_e -> road_e_out` on `ARTERIAL`, or `road_B -> road_A` on the 2x2 loop) in both simulators so real emergency preemption triggers live at `int_1` (and sweeps into `int_2`).

Design philosophy: [docs/design_philosophy.md](docs/design_philosophy.md)

---

## Running the CLI Demo

Compare **fixed-time** traffic lights against **DSL policy** control using the same seed:

```bash
# Windows PowerShell (Baseline):
$env:PYTHONPATH = "src"
python -m cityflow_lite.main --config examples/config.json --policy policies/rules.tl --steps 3600

# Extended multi-corridor Rush (uses startRoad/endRoad recursive routing + emergency r6):
python -O -m cityflow_lite.main --config examples/rush_config.json --flow examples/rush_flow.json --policy policies/rules.tl --steps 3600
```

*(On Linux/macOS, prefix with `PYTHONPATH=src` instead of `$env:PYTHONPATH = "src"`. Omit `-O` to keep all internal `_check_rep()` assertions active.)*

### Verified Benchmark Results (`seed = 0`)

#### Twin 4-Way Bidirectional Arterial (`examples/arterial_config.json`, `examples/arterial_roadnet.json`, `examples/arterial_flow.json`, `policies/arterial_rules.tl`)

| Horizon | Mode | Avg Travel Time (s) | Unfinished | Distinct Rules Applied | Rules Fired | Actions Applied | Runtime Errors | Wall Time |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **200 steps (`-O`)** | Fixed-time | 97.38 | 185 | 0 | 0 | 0 | 0 | 0.19 s |
| **200 steps (`-O`)** | Policy (`arterial_rules.tl`) | **64.96** (-33.3%) | **110** (-40.5%) | **11 / 14** | 291 | 250 | 0 | 0.54 s |
| **3600 steps (`-O`)** | Fixed-time | 95.76 | 101 | 0 | 0 | 0 | 0 | 3.43 s |
| **3600 steps (`-O`)** | Policy (`arterial_rules.tl`) | **73.62** (-23.1%) | **78** (-22.8%) | **11 / 14** | 4,670 | 4,420 | 0 | 9.73 s |

#### Baseline 2x2 Loop (`examples/config.json`, `examples/flow.json`, `policies/rules.tl`)

| Horizon | Mode | Avg Travel Time (s) | Unfinished | Rules Fired | Actions Applied | Runtime Errors | Wall Time |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **200 steps** | Fixed-time | 72.79 | 35 | 0 | 0 | 0 | 0.17 s (asserts on) |
| **200 steps** | Policy (`rules.tl`) | **54.58** (-25.0%) | **18** | 8 | 6 | 0 | 0.69 s (asserts on) |
| **3600 steps (`-O`)** | Fixed-time | 156.42 | 32 | 0 | 0 | 0 | 1.87 s |
| **3600 steps (`-O`)** | Policy (`rules.tl`) | **53.97** (-65.5%) | **17** | 89 | 87 | 0 | 2.99 s |

#### Extended Multi-Corridor Rush (`examples/rush_config.json`, `examples/rush_flow.json`)

| Horizon | Mode | Avg Travel Time (s) | Unfinished | Rules Fired | Actions Applied | Runtime Errors | Wall Time |
| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |
| **200 steps** | Fixed-time | 124.17 | 111 | 0 | 0 | 0 | 0.49 s (asserts on) |
| **200 steps** | Policy (`rules.tl`) | 129.75 | **89** | 369 | 260 | 0 | 1.27 s (asserts on) |
| **3600 steps (`-O`)** | Fixed-time | 190.73 | 120 | 0 | 0 | 0 | 4.62 s |
| **3600 steps (`-O`)** | Policy (`rules.tl`) | **182.48** (-4.3%) | **113** | 17,162 | 8,167 | 0 | 6.71 s |

> **Why policy results improved honestly:** Earlier results suffered from two real baseline defects documented in [docs/bug_log.md](docs/bug_log.md): inverted `road_B`/`road_D` endpoints (turning the 2x2 loop into a dead-end DAG where `road_B` stayed empty) and an untuned `RULE r4` that fired on an empty road every `min_green`. Restoring the clockwise loop and requiring `waiting(lane_E1) > 3` in `r4` makes `policies/rules.tl` outperform fixed-time in both baseline (-65.5% avg travel time over 3,600 steps) and sustained multi-corridor rush (-4.3% avg travel time, 7 fewer unfinished vehicles at 3,600 steps; 22 fewer unfinished vehicles at 200 steps while initially draining longer-queued trips). All figures are measured directly on this branch with zero synthetic adjustments.

---

## Documentation

- **UML Class Diagrams:** [docs/uml/class_diagram.md](docs/uml/class_diagram.md)
- **Architecture & Lockstep Sequence:** [docs/uml/architecture.md](docs/uml/architecture.md)
- **Thread Safety & Deadlock Proof:** [docs/thread_safety.md](docs/thread_safety.md)
- **SE-314 Concept Mapping:** [docs/concept_mapping.md](docs/concept_mapping.md)
- **Real Bug Fix Log:** [docs/bug_log.md](docs/bug_log.md)
- **Task Checklist:** [PROGRESS.md](PROGRESS.md)
