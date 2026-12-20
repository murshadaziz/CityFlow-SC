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

All **169 tests** cover immutable DTOs, road-network ADTs and JSON validation, recursive DFS routing, car-following physics, simulator spawning/signals/conflict resolution/emergency override, ANTLR grammar & precedence, AST builder error recovery, rule interpreter, 10-rule policy validation, lockstep multi-threaded workers, and the CLI demo.

---

## Running the Interactive Web UI

Launch the golden-ratio **60:30:10** live simulation instrument (backed by the real lockstep workers and ANTLR validator):

```bash
# Windows PowerShell:
$env:PYTHONPATH = "src"
python -m cityflow_lite.web_server --host 127.0.0.1 --port 8765 --preset rush
```

Then open `http://127.0.0.1:8765` (`Space` run/pause, `S` step +1, `I` isometric view, `R` reset).

Design philosophy: [docs/design_philosophy.md](docs/design_philosophy.md)

---

## Running the CLI Demo

Compare **fixed-time** traffic lights against **DSL policy** control using the same seed:

```bash
# Windows PowerShell:
$env:PYTHONPATH = "src"
python -m cityflow_lite.main --config examples/config.json --policy policies/rules.tl --steps 3600

# Faster 3600-step run (skips internal _check_rep assertions via -O):
python -O -m cityflow_lite.main --config examples/config.json --policy policies/rules.tl --steps 3600
```

*(On Linux/macOS, prefix with `PYTHONPATH=src` instead of `$env:PYTHONPATH = "src"`.)*

### Sample Demo Results (`seed = 0`, `examples/roadnet.json`, `examples/flow.json`, `policies/rules.tl`)

| Horizon | Mode | Avg Travel Time (s) | Unfinished Vehicles | Rules Fired | Actions Applied |
| :--- | :--- | :---: | :---: | :---: | :---: |
| **200 steps** | Fixed-time | 72.79 | 35 | 0 | 0 |
| **200 steps** | Policy (`rules.tl`) | **54.58** (`-18.21 s`) | **18** | 8 | 6 |
| **3600 steps (`-O`)** | Fixed-time | 156.42 | 32 | 0 | 0 |
| **3600 steps (`-O`)** | Policy (`rules.tl`) | **53.97** (`-102.45 s`) | **17** | 89 | 87 |

> **Why the tuned DSL outperforms fixed-time:** Previously, an unguarded `RULE r4` (`IF vehicle_count(road_B) == 0 THEN skip_phase(int_2)`) fired every `min_green` (5 s) whenever `road_B` was empty and repeatedly cut off `int_2`'s own green phase (`80.39 s` over 200 steps / `169.46 s` over 3600 steps). Updating **only that single line in `policies/rules.tl`**—with zero Python code changes—to grant `EW_GREEN` at `int_2` when `road_B` is empty and vehicles queue on `lane_E1` cuts average travel time by **25%** over 200 steps and **65.5%** over 3600 steps while nearly halving unfinished vehicles.

---

## Documentation

- **UML Class Diagrams:** [docs/uml/class_diagram.md](docs/uml/class_diagram.md)
- **Architecture & Lockstep Sequence:** [docs/uml/architecture.md](docs/uml/architecture.md)
- **Thread Safety & Deadlock Proof:** [docs/thread_safety.md](docs/thread_safety.md)
- **SE-314 Concept Mapping:** [docs/concept_mapping.md](docs/concept_mapping.md)
- **Real Bug Fix Log:** [docs/bug_log.md](docs/bug_log.md)
- **Task Checklist:** [PROGRESS.md](PROGRESS.md)
