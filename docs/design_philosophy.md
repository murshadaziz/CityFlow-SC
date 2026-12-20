# Chronometric Cartography

*Design Philosophy for the CityFlow-Lite Interactive Control Instrument*

## Movement & Thesis

**Chronometric Cartography** treats a live urban traffic simulation not as a dashboard cluttered with explanatory prose, but as a precision Swiss horological map rendered in dark anodized metal and etched glass. Every line weight, luminous impulse, and negative-space interval serves a single mandate: an observer stepping up to the screen must know **where to look within one second** without reading a single paragraph. Meaning is encoded spatially, chromatically, and kinetically—the result of painstaking typographic and geometric calibration rather than decorative ornamentation.

## Space & Form

Spatial architecture obeys the **golden ratio ($\varphi = 1.6180339887$)** at every recursive scale. The viewport splits horizontally into a dominant **61.8% kinetic network stage** and a restrained **38.2% instrument rail**. That rail partitions vertically by the same proportion—**61.8% declarative DSL rule matrix** over **38.2% telemetry delta**. Internal margins, gutters, and bar heights lock to the Fibonacci sequence (`5, 8, 13, 21, 34, 55px`). No boxes compete for attention inside dense data panes; structure emerges solely from razor-thin `1px` hairlines, quiet elevation shifts, and deliberate negative space.

## Color & Material

Color follows a strict **60:30:10** calibration where restraint creates authority. **Sixty percent** is Obsidian Slate void (`#0F1114` and `#13161A`), receding completely behind the kinetic signal plane—never raw `#000000`, never tinted with cliché violet or neon blue. **Thirty percent** forms Graphite structural architecture (`#1A1E24`, `#22272F`, recessed roadbeds `#1C2128`, alabaster ink `#E8ECF2`, muted labels `#8A93A2`), finished with subtle top-edge refraction hairlines (`rgba(232, 236, 242, 0.08)`). **Ten percent** is singular focal **Signal Veridian** (`#2EBD85`, calibrated below 80% saturation), strictly rationed to elements demanding immediate visual lock: open green movement vectors, the active winning rule indicator, the primary `RUN` control, the selected intersection reticle, and live policy-lead sparklines. Secondary state distinction uses desaturated amber (`#D99B26`) solely for stopped queues, yellow clearance phases, and held rules—and muted crimson (`#D45D5D`) exclusively for active emergency preemption beacons and hard syntax errors.

## Scale & Rhythm

Typography pairs geometric clarity with tabular instrumentation. Display headers and micro-labels use **Outfit** (`letter-spacing` tightened on titles, tracked wide on uppercase 1-to-3-word micro-labels); all numerical telemetry, rule signatures, step counters, and event streams lock to **JetBrains Mono** with `tabular-nums` so values never jitter horizontally while streaming at 60fps. Sizing progresses along a modular $\sqrt{\varphi}$ (`1.272`) and $\varphi$ (`1.618`) scale so the primary average-travel-time readout commands instant hierarchy over compact structural labels.

## Motion & Restraint

Every motion carries physical, informational intent. Vehicles glide continuously along their mathematically solved lane trajectories between simulation ticks; phase changes trigger a crisp expanding $\varphi$-proportioned impulse ring from the controlled intersection; hovering a declarative rule dims unrelated corridors and illuminates its exact target lane, road, or node directly on the canvas. Controls respond with subtle spring-curve deceleration (`cubic-bezier(0.16, 1, 0.3, 1)`), and all continuous motion honors `prefers-reduced-motion: reduce`. Nothing spins, glows, or animates merely to entertain—every pixel is crafted with master-level precision so the software itself becomes the visual argument.
