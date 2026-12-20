/* ==========================================================================
   CityFlow-Lite — Chronometric Cartography Client
   Coordinate-Driven Bidirectional 4-Way Renderer · Policy / Fixed / Split
   ========================================================================== */

(() => {
  "use strict";

  const PHI = 1.6180339887;
  const COLORS = {
    void: "#0F1114",
    stage: "#13161A",
    road: "#1F252E",
    roadEdge: "#343D4B",
    median: "rgba(217, 155, 38, 0.34)",
    laneDash: "rgba(138, 147, 162, 0.34)",
    crosswalk: "rgba(232, 236, 242, 0.24)",
    junctionFill: "#1A2029",
    junctionStroke: "#3B4452",
    ink: "#E8ECF2",
    vehicleMoving: "rgba(168, 179, 195, 0.88)",
    muted: "#8A93A2",
    dim: "#5E6877",
    accent: "#2EBD85",
    accentSoft: "rgba(46, 189, 133, 0.26)",
    amber: "#D99B26",
    crimson: "#D45D5D",
    divider: "#2B313B",
  };

  const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const dom = {
    canvas: document.getElementById("network-canvas"),
    stagePane: document.getElementById("stage-pane"),
    stageSkeleton: document.getElementById("stage-skeleton"),
    stageLoadPill: document.getElementById("stage-load-pill"),
    stageHint: document.getElementById("stage-hint"),
    stageTooltip: document.getElementById("stage-tooltip"),
    viewSwitcher: document.getElementById("view-switcher"),
    stepReadout: document.getElementById("step-readout"),
    clockReadout: document.getElementById("clock-readout"),
    liveDot: document.getElementById("live-dot"),
    presetSwitcher: document.getElementById("preset-switcher"),
    presetThumb: document.getElementById("preset-thumb"),
    btnRun: document.getElementById("btn-run"),
    runLabel: document.getElementById("run-label"),
    btnStep1: document.getElementById("btn-step1"),
    btnStep10: document.getElementById("btn-step10"),
    btnSpawnEmg: document.getElementById("btn-spawn-emg"),
    btnReset: document.getElementById("btn-reset"),
    btnIso: document.getElementById("btn-iso"),
    focusChip: document.getElementById("focus-chip"),
    focusChipLabel: document.getElementById("focus-chip-label"),
    btnClearFocus: document.getElementById("btn-clear-focus"),
    ruleCount: document.getElementById("rule-count"),
    rulesList: document.getElementById("rules-list"),
    btnEditDsl: document.getElementById("btn-edit-dsl"),
    editDslLabel: document.getElementById("edit-dsl-label"),
    dslEditorWrap: document.getElementById("dsl-editor-wrap"),
    dslTextarea: document.getElementById("dsl-textarea"),
    editorStatus: document.getElementById("editor-status"),
    btnValidateDsl: document.getElementById("btn-validate-dsl"),
    btnApplyDsl: document.getElementById("btn-apply-dsl"),
    kpiDelta: document.getElementById("kpi-delta"),
    kpiFixedRef: document.getElementById("kpi-fixed-ref"),
    deltaPill: document.getElementById("delta-pill"),
    kpiRatio: document.getElementById("kpi-ratio"),
    kpiQueue: document.getElementById("kpi-queue"),
    sparkPolicy: document.getElementById("spark-policy"),
    sparkFixed: document.getElementById("spark-fixed"),
    sparkArea: document.getElementById("spark-area"),
    sparkDot: document.getElementById("spark-dot"),
    eventStream: document.getElementById("event-stream"),
    errorBanner: document.getElementById("error-banner"),
    errorBannerText: document.getElementById("error-banner-text"),
    btnDismissError: document.getElementById("btn-dismiss-error"),
  };

  const ctx = dom.canvas.getContext("2d");

  const state = {
    snapshot: null,
    prevVehicles: new Map(),
    prevFixedVehicles: new Map(),
    lastUpdateAt: performance.now(),
    stepDurationMs: 250,
    running: false,
    inFlight: false,
    speed: 4,
    timerId: null,
    iso: false,
    isoBlend: 0,
    viewMode: "policy", // "policy" | "fixed" | "split"
    selectedIntersection: null,
    hoveredRuleTargets: new Set(),
    hoveredRuleActive: false,
    impulses: [], // { iid, bornAt, color }
    lastAppliedKeys: new Set(),
    editorOpen: false,
    renderedRulesKey: "",
    hitTargets: [], // populated per draw for crisp click & hover hit-testing
    canvasW: 0,
    canvasH: 0,
  };

  /* ------------------------------------------------------------------------
     API helpers & UI error banner
     ------------------------------------------------------------------------ */

  function showError(msg) {
    dom.errorBannerText.textContent = msg;
    dom.errorBanner.hidden = false;
  }

  function clearError() {
    dom.errorBanner.hidden = true;
    dom.errorBannerText.textContent = "";
  }

  async function apiGet(path) {
    const res = await fetch(path, { cache: "no-store" });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  async function apiPost(path, payload) {
    const res = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
    return data;
  }

  function formatTimeOfDay(hoursFloat) {
    const totalSec = Math.floor((((hoursFloat % 24) + 24) % 24) * 3600);
    const h = String(Math.floor(totalSec / 3600)).padStart(2, "0");
    const m = String(Math.floor((totalSec % 3600) / 60)).padStart(2, "0");
    const s = String(totalSec % 60).padStart(2, "0");
    return `${h}:${m}:${s}`;
  }

  /* ------------------------------------------------------------------------
     Preset & View Mode Switchers
     ------------------------------------------------------------------------ */

  function syncPresetThumb(activePreset) {
    const displayPreset = activePreset === "emergency" ? "rush" : activePreset;
    const buttons = Array.from(dom.presetSwitcher.querySelectorAll(".preset-btn"));
    let targetBtn = null;
    for (const btn of buttons) {
      const match = btn.dataset.preset === displayPreset;
      btn.classList.toggle("active", match);
      if (match) targetBtn = btn;
    }
    if (!targetBtn) return;
    dom.presetThumb.style.width = `${targetBtn.offsetWidth}px`;
    dom.presetThumb.style.transform = `translate3d(${targetBtn.offsetLeft - 3}px, 0, 0)`;
  }

  function setViewMode(mode) {
    state.viewMode = mode;
    dom.viewSwitcher.querySelectorAll(".view-btn").forEach((btn) => {
      btn.classList.toggle("active", btn.dataset.view === mode);
    });
    if (dom.stageLoadPill) {
      dom.stageLoadPill.hidden = mode === "split";
    }
  }

  /* ------------------------------------------------------------------------
     State Ingestion & DOM Updates
     ------------------------------------------------------------------------ */

  function ingestSnapshot(nextSnap) {
    const now = performance.now();
    const prevMap = new Map();
    const prevFixMap = new Map();
    if (state.snapshot && nextSnap.step > state.snapshot.step) {
      for (const v of state.snapshot.vehicles) prevMap.set(v.id, v);
      if (state.snapshot.fixed_view && state.snapshot.fixed_view.vehicles) {
        for (const v of state.snapshot.fixed_view.vehicles) prevFixMap.set(v.id, v);
      }
      state.stepDurationMs = Math.max(90, Math.min(900, 1000 / state.speed));
    }
    state.prevVehicles = prevMap;
    state.prevFixedVehicles = prevFixMap;
    state.lastUpdateAt = now;

    // Emit kinetic phi-impulse rings ONLY on effective state changes.
    const nextAppliedKeys = new Set();
    for (const ev of nextSnap.recent_events) {
      if (ev.effective && ev.step >= nextSnap.step - 1) {
        const key = `${ev.step}:${ev.intersection_id}:${ev.rule_id}`;
        nextAppliedKeys.add(key);
        if (!state.lastAppliedKeys.has(key) && state.snapshot && nextSnap.step > 0) {
          const isEmg = ev.args && ev.args.includes("EMERGENCY_GREEN");
          state.impulses.push({
            iid: ev.intersection_id,
            bornAt: now,
            color: isEmg ? COLORS.crimson : COLORS.accent,
          });
        }
      }
    }
    state.lastAppliedKeys = nextAppliedKeys;

    const firstLoad = state.snapshot === null;
    state.snapshot = nextSnap;

    if (firstLoad) {
      dom.stageSkeleton.classList.add("hidden");
      dom.dslTextarea.value = nextSnap.policy_text;
    }

    syncPresetThumb(nextSnap.preset);
    dom.stepReadout.textContent = `STEP ${String(nextSnap.step).padStart(4, "0")}`;
    dom.clockReadout.textContent = formatTimeOfDay(nextSnap.time_of_day);
    dom.ruleCount.textContent = String(nextSnap.rules.length);

    const activeCount = nextSnap.vehicles.length;
    const waitCount = nextSnap.vehicles.filter((v) => v.waiting).length;
    dom.stageLoadPill.textContent = `LOAD ${activeCount} · ${waitCount} WAIT`;

    if (dom.stageHint) {
      const hasVirtual = nextSnap.network.intersections.some((i) => i.virtual);
      dom.stageHint.textContent = hasVirtual
        ? "TWIN 4-WAY ARTERIAL · 300M / ARM"
        : "2x2 LOOP · 300M / ROAD";
    }

    renderRules(nextSnap.rules);
    renderTelemetry(nextSnap.metrics);
    renderEventStream(nextSnap.recent_events);
  }

  function escapeHtml(text) {
    return String(text)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function highlightCond(text) {
    return escapeHtml(text).replace(
      /\b(AND|OR|NOT|IN_RANGE)\b/g,
      '<span class="rule-kw">$1</span>'
    );
  }

  function highlightAction(text) {
    const idx = text.indexOf("(");
    if (idx === -1) return `<span class="rule-action-verb">${escapeHtml(text)}</span>`;
    const verb = text.slice(0, idx);
    const args = text.slice(idx);
    return `<span class="rule-action-verb">${escapeHtml(verb)}</span><span class="rule-action-args">${escapeHtml(args)}</span>`;
  }

  function renderRules(rules) {
    const sorted = [...rules].sort((a, b) => {
      const rank = (r) => {
        if (r.effective_now) return 0;
        if (r.applied_now) return 1;
        if (r.fired_now) return 2;
        if (r.fire_count > 0) return 3;
        return 4;
      };
      const ra = rank(a);
      const rb = rank(b);
      if (ra !== rb) return ra - rb;
      return a.index - b.index;
    });

    const key = sorted.map((r) => `${r.id}:${r.owner}:${r.condition_text}:${r.action_text}`).join("|");
    if (key !== state.renderedRulesKey) {
      dom.rulesList.innerHTML = "";
      sorted.forEach((rule, idx) => {
        const row = document.createElement("div");
        row.className = "rule-row";
        row.setAttribute("role", "listitem");
        row.dataset.ruleId = rule.id;
        row.dataset.owner = rule.owner;
        row.style.setProperty("--idx", String(idx));

        const idEl = document.createElement("span");
        idEl.className = "rule-id";
        idEl.textContent = rule.id;

        const ownerEl = document.createElement("span");
        ownerEl.className = "rule-owner";
        ownerEl.textContent = rule.owner;

        const exprEl = document.createElement("div");
        exprEl.className = "rule-expr";
        const condEl = document.createElement("span");
        condEl.className = "rule-cond";
        condEl.innerHTML = highlightCond(rule.condition_text);
        condEl.title = `${rule.condition_text} -> ${rule.action_text}`;
        const actEl = document.createElement("span");
        actEl.className = "rule-action";
        actEl.innerHTML = highlightAction(rule.action_text);
        exprEl.append(condEl, actEl);

        const statsEl = document.createElement("div");
        statsEl.className = "rule-stats";
        const effCount = rule.effective_count ?? rule.apply_count;
        const ratioSpan = document.createElement("span");
        ratioSpan.innerHTML = `<span class="stat-applied">${effCount}</span>/${rule.fire_count}`;
        ratioSpan.title = `Effective: ${effCount} | Applied: ${rule.apply_count} | Fired: ${rule.fire_count}`;
        const tagSpan = document.createElement("span");
        tagSpan.className = "rule-state-tag";
        statsEl.append(ratioSpan, tagSpan);

        row.append(idEl, ownerEl, exprEl, statsEl);

        row.addEventListener("mouseenter", () => {
          state.hoveredRuleActive = true;
          state.hoveredRuleTargets = new Set(rule.target_ids || []);
          state.hoveredRuleTargets.add(rule.owner);
        });
        row.addEventListener("mouseleave", () => {
          state.hoveredRuleActive = false;
          state.hoveredRuleTargets.clear();
        });
        row.addEventListener("click", () => {
          setSelectedIntersection(state.selectedIntersection === rule.owner ? null : rule.owner);
        });

        dom.rulesList.appendChild(row);
      });
      state.renderedRulesKey = key;
    }

    const rows = dom.rulesList.querySelectorAll(".rule-row");
    rows.forEach((row) => {
      const rule = sorted.find((r) => r.id === row.dataset.ruleId);
      if (!rule) return;
      const isEff = Boolean(rule.effective_now);
      const isNoop = Boolean(rule.applied_now && !isEff);
      const isHold = Boolean(rule.fired_now && !rule.applied_now);
      row.classList.toggle("is-applied", isEff);
      row.classList.toggle("is-noop", isNoop);
      row.classList.toggle("is-fired", isHold);
      row.classList.toggle("is-idle", rule.fire_count === 0 && !rule.fired_now && !rule.applied_now);
      row.classList.toggle(
        "is-dimmed",
        Boolean(state.selectedIntersection && rule.owner !== state.selectedIntersection)
      );

      const statsEl = row.querySelector(".rule-stats");
      const ratioEl = statsEl.children[0];
      const tagEl = statsEl.children[1];
      const effCount = rule.effective_count ?? rule.apply_count;
      ratioEl.innerHTML = `<span class="stat-applied">${effCount}</span>/${rule.fire_count}`;
      ratioEl.title = `Effective: ${effCount} | Applied: ${rule.apply_count} | Fired: ${rule.fire_count}`;
      if (isEff) {
        tagEl.textContent = "APPLIED";
        tagEl.className = "rule-state-tag tag-applied";
      } else if (isNoop) {
        tagEl.textContent = "NOOP";
        tagEl.className = "rule-state-tag tag-noop";
      } else if (isHold) {
        tagEl.textContent = "HOLD";
        tagEl.className = "rule-state-tag tag-hold";
      } else {
        tagEl.textContent = "";
        tagEl.className = "rule-state-tag";
      }
    });
  }

  function renderTelemetry(metrics) {
    const p = metrics.policy;
    const f = metrics.fixed;
    const delta = metrics.delta_travel_time;

    dom.kpiFixedRef.textContent = `POL ${p.avg_travel_time.toFixed(1)}s · FIX ${f.avg_travel_time.toFixed(1)}s`;

    let strokeColor = COLORS.ink;
    if (p.completed === 0 && f.completed === 0) {
      dom.kpiDelta.textContent = "0.0";
      dom.kpiDelta.className = "kpi-hero mono";
      dom.deltaPill.textContent = "WARMUP";
      dom.deltaPill.className = "delta-pill mono";
    } else {
      const sign = delta > 0 ? "+" : "";
      dom.kpiDelta.textContent = `${sign}${delta.toFixed(1)}`;
      if (delta < -0.5) {
        dom.kpiDelta.className = "kpi-hero mono is-better";
        dom.deltaPill.textContent = "FASTER";
        dom.deltaPill.className = "delta-pill mono is-better";
        strokeColor = COLORS.accent;
      } else if (delta > 0.5) {
        dom.kpiDelta.className = "kpi-hero mono is-worse";
        dom.deltaPill.textContent = "SLOWER";
        dom.deltaPill.className = "delta-pill mono is-worse";
        strokeColor = COLORS.amber;
      } else {
        dom.kpiDelta.className = "kpi-hero mono";
        dom.deltaPill.textContent = "PARITY";
        dom.deltaPill.className = "delta-pill mono";
      }
    }

    const effectiveTotal = p.actions_effective ?? p.actions_applied;
    dom.kpiRatio.innerHTML = `${effectiveTotal} <span class="metric-dim">/ ${p.rules_fired}</span>`;
    dom.kpiRatio.title = `Effective: ${effectiveTotal} | Applied: ${p.actions_applied} | Fired: ${p.rules_fired}`;
    dom.kpiQueue.innerHTML = `${p.unfinished} <span class="metric-dim">/ ${p.completed}</span>`;

    renderSparkline(metrics.history || [], strokeColor);
  }

  function renderSparkline(history, strokeColor = COLORS.ink) {
    if (!history.length) return;
    const w = 260;
    const h = 44;
    const padY = 5;
    let maxVal = 10;
    for (const pt of history) {
      if (pt.policy_att > maxVal) maxVal = pt.policy_att;
      if (pt.fixed_att > maxVal) maxVal = pt.fixed_att;
    }

    const stepX = history.length > 1 ? w / (history.length - 1) : 0;
    const toPt = (val, idx) => {
      const x = history.length > 1 ? idx * stepX : w;
      const y = h - padY - (val / maxVal) * (h - padY * 2);
      return [x, y];
    };

    const policyPts = history.map((pt, i) => toPt(pt.policy_att, i));
    const fixedPts = history.map((pt, i) => toPt(pt.fixed_att, i));

    const toLine = (pts) => pts.map(([x, y], i) => `${i === 0 ? "M" : "L"}${x.toFixed(1)},${y.toFixed(1)}`).join(" ");
    dom.sparkPolicy.setAttribute("d", toLine(policyPts));
    dom.sparkPolicy.setAttribute("stroke", strokeColor);
    dom.sparkFixed.setAttribute("d", toLine(fixedPts));

    const lastPt = policyPts[policyPts.length - 1];
    dom.sparkDot.setAttribute("cx", lastPt[0].toFixed(1));
    dom.sparkDot.setAttribute("cy", lastPt[1].toFixed(1));
    dom.sparkDot.setAttribute("fill", strokeColor);
    dom.sparkDot.setAttribute("opacity", "1");

    const area = `${toLine(policyPts)} L${lastPt[0].toFixed(1)},${h} L${policyPts[0][0].toFixed(1)},${h} Z`;
    dom.sparkArea.setAttribute("d", area);
  }

  function renderEventStream(events) {
    if (!events || !events.length) {
      dom.eventStream.innerHTML = '<div class="stream-empty mono">READY · PRESS RUN</div>';
      return;
    }
    const collapsed = [];
    for (const ev of events) {
      const sig = `${ev.intersection_id}|${ev.rule_id}|${ev.action_name}|${(ev.args || []).join(",")}|${ev.applied}|${Boolean(ev.effective)}`;
      const prev = collapsed[collapsed.length - 1];
      if (prev && prev.sig === sig) {
        prev.minStep = ev.step;
        prev.count += 1;
      } else {
        collapsed.push({ sig, ev, minStep: ev.step, maxStep: ev.step, count: 1 });
      }
      if (collapsed.length >= 3) break;
    }

    dom.eventStream.innerHTML = "";
    for (const item of collapsed) {
      const { ev, minStep, maxStep, count } = item;
      const stepLabel =
        count > 1
          ? `#${String(minStep).padStart(2, "0")}-${String(maxStep).padStart(2, "0")}`
          : `#${String(maxStep).padStart(3, "0")}`;
      const row = document.createElement("div");
      row.className = "stream-row";
      const label = ev.effective ? "APPLIED" : ev.applied ? "NOOP" : "HOLD";
      const badge = count > 1 ? `${label} x${count}` : label;
      const badgeClass = ev.effective
        ? "stream-badge-ok"
        : ev.applied
          ? "stream-badge-noop"
          : "stream-badge-skip";
      row.innerHTML = `
        <span class="stream-step">${stepLabel}</span>
        <span>${ev.intersection_id}</span>
        <span class="stream-rule">${ev.rule_id}</span>
        <span class="stream-act">${escapeHtml(ev.action_name)}(${escapeHtml((ev.args || []).join(", "))})</span>
        <span class="${badgeClass}">${badge}</span>
      `;
      dom.eventStream.appendChild(row);
    }
  }

  function setSelectedIntersection(iid) {
    state.selectedIntersection = iid;
    if (iid) {
      dom.focusChipLabel.textContent = iid;
      dom.focusChip.hidden = false;
    } else {
      dom.focusChip.hidden = true;
    }
    if (state.snapshot) renderRules(state.snapshot.rules);
  }

  /* ------------------------------------------------------------------------
     Simulation Playback Controls
     ------------------------------------------------------------------------ */

  async function doSpawnEmergency() {
    if (state.inFlight) return;
    state.inFlight = true;
    try {
      const snap = await apiPost("/api/spawn_emergency", {});
      clearError();
      ingestSnapshot(snap);
    } catch (error) {
      showError(error.message || "Emergency spawn failed");
    } finally {
      state.inFlight = false;
    }
  }

  async function doStep(count = 1) {
    if (state.inFlight) return;
    state.inFlight = true;
    try {
      const snap = await apiPost("/api/step", { count });
      clearError();
      ingestSnapshot(snap);
    } catch (error) {
      setRunning(false);
      showError(error.message || "Connection error");
    } finally {
      state.inFlight = false;
    }
  }

  function scheduleNextTick() {
    clearTimeout(state.timerId);
    if (!state.running) return;
    const delayMs = Math.max(90, Math.round(1000 / state.speed));
    state.timerId = setTimeout(async () => {
      if (!state.running) return;
      await doStep(state.speed >= 10 ? 2 : 1);
      scheduleNextTick();
    }, delayMs);
  }

  function setRunning(on) {
    state.running = Boolean(on);
    dom.btnRun.classList.toggle("is-running", state.running);
    dom.btnRun.setAttribute("aria-pressed", String(state.running));
    dom.runLabel.textContent = state.running ? "PAUSE" : "RUN";
    dom.liveDot.classList.toggle("running", state.running);
    if (state.running) {
      scheduleNextTick();
    } else {
      clearTimeout(state.timerId);
    }
  }

  async function doReset(preset, policyText = null) {
    setRunning(false);
    try {
      const payload = {};
      if (preset) payload.preset = preset;
      if (policyText !== null) payload.policy_text = policyText;
      const snap = await apiPost("/api/reset", payload);
      clearError();
      state.lastAppliedKeys.clear();
      state.impulses = [];
      state.renderedRulesKey = "";
      state.selectedIntersection = null;
      dom.focusChip.hidden = true;
      dom.dslTextarea.value = snap.policy_text;
      hideEditorStatus();
      ingestSnapshot(snap);
    } catch (error) {
      showError(error.message || "Reset failed");
    }
  }

  /* ------------------------------------------------------------------------
     Live ANTLR Editor
     ------------------------------------------------------------------------ */

  function setEditorOpen(open) {
    state.editorOpen = Boolean(open);
    dom.rulesList.hidden = state.editorOpen;
    dom.dslEditorWrap.hidden = !state.editorOpen;
    dom.btnEditDsl.setAttribute("aria-pressed", String(state.editorOpen));
    dom.editDslLabel.textContent = state.editorOpen ? "MATRIX" : "EDIT";
    if (state.editorOpen && state.snapshot) {
      dom.dslTextarea.value = state.snapshot.policy_text;
    }
  }

  function hideEditorStatus() {
    dom.editorStatus.hidden = true;
    dom.editorStatus.textContent = "";
    dom.editorStatus.className = "editor-status";
  }

  function showEditorStatus(valid, messages) {
    dom.editorStatus.hidden = false;
    dom.editorStatus.className = `editor-status ${valid ? "is-valid" : "is-invalid"}`;
    dom.editorStatus.textContent = messages.join(" | ");
  }

  async function handleValidateDsl() {
    try {
      const res = await apiPost("/api/validate", { policy_text: dom.dslTextarea.value });
      if (res.valid) {
        showEditorStatus(true, [`VALID · ${res.rule_count} RULES`]);
      } else {
        const msgs = [];
        for (const iss of res.syntax_issues || []) {
          msgs.push(`L${iss.line}:${iss.column} ${iss.message}`);
        }
        for (const prob of res.validation_problems || []) {
          msgs.push(prob);
        }
        showEditorStatus(false, msgs);
      }
      return res.valid;
    } catch (error) {
      showEditorStatus(false, [error.message]);
      return false;
    }
  }

  async function handleApplyDsl() {
    const ok = await handleValidateDsl();
    if (!ok) return;
    await doReset(state.snapshot ? state.snapshot.preset : "arterial", dom.dslTextarea.value);
    setEditorOpen(false);
  }

  /* ------------------------------------------------------------------------
     Coordinate-Driven Bidirectional 4-Way CityFlow Renderer
     ------------------------------------------------------------------------ */

  function resizeCanvas() {
    const rect = dom.stagePane.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    state.canvasW = rect.width;
    state.canvasH = rect.height;
    dom.canvas.width = Math.max(1, Math.round(rect.width * dpr));
    dom.canvas.height = Math.max(1, Math.round(rect.height * dpr));
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  }

  function computeWorldBounds(intersections) {
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    for (const inter of intersections) {
      const ix = typeof inter.x === "number" ? inter.x : 0;
      const iy = typeof inter.y === "number" ? inter.y : 0;
      if (ix < minX) minX = ix;
      if (ix > maxX) maxX = ix;
      if (iy < minY) minY = iy;
      if (iy > maxY) maxY = iy;
    }
    if (!isFinite(minX)) return { minX: 0, maxX: 300, minY: 0, maxY: 300, spanX: 300, spanY: 300 };
    return {
      minX,
      maxX,
      minY,
      maxY,
      spanX: Math.max(1, maxX - minX),
      spanY: Math.max(1, maxY - minY),
    };
  }

  function makeProjector(bounds, rect, isoT, padTop, padBottom, padX) {
    const availW = Math.max(60, rect.w - padX * 2);
    const availH = Math.max(60, rect.h - padTop - padBottom);
    const scale = Math.min(availW / bounds.spanX, availH / bounds.spanY);
    const midWX = (bounds.minX + bounds.maxX) * 0.5;
    const midWY = (bounds.minY + bounds.maxY) * 0.5;
    const cx = rect.x + rect.w * 0.5;
    const cy = rect.y + padTop + availH * 0.5;

    const rot = -0.22 * Math.PI * 0.5 * isoT;
    const cosR = Math.cos(rot);
    const sinR = Math.sin(rot);
    const squashY = 1 - 0.30 * isoT;

    const project = (wx, wy) => {
      const lx = (wx - midWX) * scale;
      const ly = (wy - midWY) * scale;
      const rx = lx * cosR - ly * sinR;
      const ry = lx * sinR + ly * cosR;
      return { x: cx + rx, y: cy + ry * squashY };
    };
    return { project, scale };
  }

  function pointToSegmentDist(px, py, x1, y1, x2, y2) {
    const dx = x2 - x1;
    const dy = y2 - y1;
    const lenSq = dx * dx + dy * dy;
    if (lenSq === 0) return Math.hypot(px - x1, py - y1);
    const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / lenSq));
    return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
  }

  function drawSceneIntoRect(rect, intersections, vehicles, prevVehMap, now, options) {
    const snap = state.snapshot;
    if (!snap) return;
    const roads = snap.network.roads;
    const { isSplit, label, isFixed, recordHits } = options;

    ctx.save();
    ctx.beginPath();
    ctx.rect(rect.x, rect.y, rect.w, rect.h);
    ctx.clip();

    const bounds = computeWorldBounds(intersections);
    const padTop = isSplit ? (isFixed ? 34 : 36) : 62;
    const padBottom = isSplit ? (isFixed ? 58 : 26) : 58;
    const padX = isSplit ? 48 : 66;
    const { project, scale } = makeProjector(bounds, rect, state.isoBlend, padTop, padBottom, padX);

    const nodePos = new Map();
    const interById = new Map();
    for (const inter of intersections) {
      nodePos.set(inter.id, project(inter.x, inter.y));
      interById.set(inter.id, inter);
    }

    // Detect opposite road pairs to build authentic right-hand bidirectional carriageways
    const roadKeySet = new Set(roads.map((r) => `${r.start_intersection}->${r.end_intersection}`));
    const hasOpposite = (road) => roadKeySet.has(`${road.end_intersection}->${road.start_intersection}`);
    const hasAnyBidirectional = roads.some(hasOpposite);

    const armPx = 300 * scale;
    const carriageW = hasAnyBidirectional
      ? Math.max(12, Math.min(26, armPx * 0.125))
      : Math.max(26, Math.min(44, armPx * 0.14));
    const medianGap = hasAnyBidirectional ? Math.max(3, Math.min(6, carriageW * 0.24)) : 0;
    const halfCorridor = hasAnyBidirectional ? carriageW + medianGap * 0.5 : carriageW * 0.5;
    const boxHalf = halfCorridor + (hasAnyBidirectional ? 3 : 2);
    const stopClear = boxHalf + (hasAnyBidirectional ? 14 : 6);
    const crosswalkNear = boxHalf + 3;
    const crosswalkFar = boxHalf + Math.max(8, Math.min(11, armPx * 0.055));

    const roadById = new Map(roads.map((r) => [r.id, r]));
    const roadHighlighted = (road) => {
      if (isFixed || !state.hoveredRuleActive) return true;
      if (state.hoveredRuleTargets.has(road.id)) return true;
      return road.lanes.some((l) => state.hoveredRuleTargets.has(l.id));
    };
    const isFiltering = !isFixed && (state.hoveredRuleActive || Boolean(state.selectedIntersection));
    const nodeHighlighted = (iid) => {
      if (isFixed) return true;
      if (state.hoveredRuleActive) return state.hoveredRuleTargets.has(iid);
      if (state.selectedIntersection) return state.selectedIntersection === iid;
      return true;
    };

    // Helper returning shifted centerline endpoints for any directed road
    const roadGeom = (road) => {
      const p0 = nodePos.get(road.start_intersection);
      const p1 = nodePos.get(road.end_intersection);
      if (!p0 || !p1) return null;
      const dx = p1.x - p0.x;
      const dy = p1.y - p0.y;
      const len = Math.hypot(dx, dy) || 1;
      const ux = dx / len;
      const uy = dy / len;
      // Right-hand normal in screen Y-down coords
      const rx = -uy;
      const ry = ux;
      const bidir = hasOpposite(road);
      const latOffset = bidir ? carriageW * 0.5 + medianGap * 0.5 : 0;
      const s0 = { x: p0.x + rx * latOffset, y: p0.y + ry * latOffset };
      const s1 = { x: p1.x + rx * latOffset, y: p1.y + ry * latOffset };
      return { p0, p1, s0, s1, ux, uy, rx, ry, len, bidir, latOffset };
    };

    // 1. Subtle median dividers drawn once per undirected bidirectional pair
    const drawnPairs = new Set();
    for (const road of roads) {
      if (!hasOpposite(road)) continue;
      const pairKey = [road.start_intersection, road.end_intersection].sort().join("|");
      if (drawnPairs.has(pairKey)) continue;
      drawnPairs.add(pairKey);
      const g = roadGeom(road);
      if (!g) continue;

      ctx.save();
      // Outer corridor shoulder uniting both directions
      ctx.beginPath();
      ctx.moveTo(g.p0.x, g.p0.y);
      ctx.lineTo(g.p1.x, g.p1.y);
      ctx.lineWidth = halfCorridor * 2 + 2;
      ctx.strokeStyle = COLORS.roadEdge;
      ctx.lineCap = "butt";
      ctx.stroke();

      // Median strip fill
      ctx.beginPath();
      ctx.moveTo(g.p0.x, g.p0.y);
      ctx.lineTo(g.p1.x, g.p1.y);
      ctx.lineWidth = halfCorridor * 2;
      ctx.strokeStyle = "#161B22";
      ctx.stroke();

      // Subtle double amber-muted centerline divider
      ctx.setLineDash([6, 6]);
      ctx.lineWidth = 1;
      ctx.strokeStyle = COLORS.median;
      ctx.beginPath();
      ctx.moveTo(g.p0.x, g.p0.y);
      ctx.lineTo(g.p1.x, g.p1.y);
      ctx.stroke();
      ctx.restore();
    }

    // 2. Draw each directed carriageway, lane divider, chevron, crosswalk, and stop bar
    for (const road of roads) {
      const g = roadGeom(road);
      if (!g) continue;
      const startInter = interById.get(road.start_intersection);
      const endInter = interById.get(road.end_intersection);
      const isLit = roadHighlighted(road);
      const laneCount = Math.max(1, road.lanes.length);
      const laneW = carriageW / laneCount;

      if (recordHits) {
        state.hitTargets.push({
          type: "road",
          id: road.id,
          x1: g.s0.x,
          y1: g.s0.y,
          x2: g.s1.x,
          y2: g.s1.y,
          halfW: carriageW * 0.5 + 4,
          vehicles,
          road,
        });
      }

      ctx.save();
      ctx.globalAlpha = !isFixed && state.hoveredRuleActive && !isLit ? 0.22 : 1;

      if (!g.bidir) {
        ctx.beginPath();
        ctx.moveTo(g.s0.x, g.s0.y);
        ctx.lineTo(g.s1.x, g.s1.y);
        ctx.lineWidth = carriageW + 2.5;
        ctx.strokeStyle = !isFixed && state.hoveredRuleActive && isLit ? COLORS.accent : COLORS.roadEdge;
        ctx.stroke();
      }

      // Asphalt carriageway
      ctx.beginPath();
      ctx.moveTo(g.s0.x, g.s0.y);
      ctx.lineTo(g.s1.x, g.s1.y);
      ctx.lineWidth = carriageW;
      ctx.strokeStyle = !isFixed && state.hoveredRuleActive && isLit ? "#222E2C" : COLORS.road;
      ctx.stroke();

      // Highlight specific hovered target lane
      if (!isFixed && state.hoveredRuleActive) {
        road.lanes.forEach((lane, idx) => {
          if (!state.hoveredRuleTargets.has(lane.id)) return;
          const off = carriageW * 0.5 - laneW * (idx + 0.5);
          ctx.beginPath();
          ctx.moveTo(g.s0.x + g.rx * off, g.s0.y + g.ry * off);
          ctx.lineTo(g.s1.x + g.rx * off, g.s1.y + g.ry * off);
          ctx.lineWidth = Math.max(2, laneW - 1.5);
          ctx.strokeStyle = "rgba(46, 189, 133, 0.24)";
          ctx.stroke();
        });
      }

      // Dashed lane separator inside carriageway
      if (laneCount > 1) {
        ctx.save();
        ctx.setLineDash([5, 6]);
        ctx.lineWidth = 1;
        ctx.strokeStyle = COLORS.laneDash;
        for (let i = 1; i < laneCount; i++) {
          const off = -carriageW * 0.5 + laneW * i;
          ctx.beginPath();
          ctx.moveTo(g.s0.x + g.rx * off, g.s0.y + g.ry * off);
          ctx.lineTo(g.s1.x + g.rx * off, g.s1.y + g.ry * off);
          ctx.stroke();
        }
        ctx.restore();
      }

      // Subtle directional chevrons strictly inside carriageway
      const startClear = startInter && !startInter.virtual ? boxHalf + 18 : 12;
      const endClear = endInter && !endInter.virtual ? stopClear + 8 : 12;
      if (g.len - startClear - endClear > 28) {
        ctx.strokeStyle = "rgba(138, 147, 162, 0.30)";
        ctx.lineWidth = 1.15;
        const chevPos = startClear + (g.len - startClear - endClear) * 0.45;
        const cxm = g.s0.x + g.ux * chevPos;
        const cym = g.s0.y + g.uy * chevPos;
        ctx.beginPath();
        ctx.moveTo(cxm - g.ux * 3.5 + g.rx * 3.5, cym - g.uy * 3.5 + g.ry * 3.5);
        ctx.lineTo(cxm + g.ux * 3.5, cym + g.uy * 3.5);
        ctx.lineTo(cxm - g.ux * 3.5 - g.rx * 3.5, cym - g.uy * 3.5 - g.ry * 3.5);
        ctx.stroke();
      }

      // Crosswalk zebra stripes & colored signal stop bar at signalized end intersection
      if (endInter && !endInter.virtual) {
        if (g.bidir) {
          const cwBars = Math.max(3, Math.round(carriageW / 5.5));
          ctx.fillStyle = COLORS.crosswalk;
          for (let b = 0; b < cwBars; b++) {
            const frac = (b + 0.5) / cwBars;
            const lat = -carriageW * 0.46 + frac * carriageW * 0.92;
            const bx = g.s1.x - g.ux * ((crosswalkNear + crosswalkFar) * 0.5) + g.rx * lat;
            const by = g.s1.y - g.uy * ((crosswalkNear + crosswalkFar) * 0.5) + g.ry * lat;
            ctx.save();
            ctx.translate(bx, by);
            ctx.rotate(Math.atan2(g.uy, g.ux));
            ctx.fillRect(-(crosswalkFar - crosswalkNear) * 0.42, -1.2, (crosswalkFar - crosswalkNear) * 0.84, 2.4);
            ctx.restore();
          }
        }

        const hasOpenLink = endInter.open_links.some((lnk) => lnk.start_road === road.id);
        const phaseColor = endInter.emergency_active && hasOpenLink
          ? COLORS.crimson
          : endInter.phase_name.includes("YELLOW") && hasOpenLink
            ? COLORS.amber
            : hasOpenLink
              ? COLORS.accent
              : "#465060";

        const sx = g.s1.x - g.ux * stopClear;
        const sy = g.s1.y - g.uy * stopClear;
        ctx.beginPath();
        ctx.moveTo(sx - g.rx * (carriageW * 0.47), sy - g.ry * (carriageW * 0.47));
        ctx.lineTo(sx + g.rx * (carriageW * 0.47), sy + g.ry * (carriageW * 0.47));
        ctx.lineWidth = hasOpenLink ? 2.8 : 2;
        ctx.strokeStyle = phaseColor;
        ctx.stroke();
      }

      ctx.restore();
    }

    // 3. Draw interpolated vehicles on exact right-hand shifted lane centerlines
    const lerpAlpha = REDUCED_MOTION
      ? 1
      : Math.max(0, Math.min(1, (now - state.lastUpdateAt) / state.stepDurationMs));

    for (const veh of vehicles) {
      const road = roadById.get(veh.road_id);
      if (!road) continue;
      const g = roadGeom(road);
      if (!g) continue;
      const startInter = interById.get(road.start_intersection);
      const endInter = interById.get(road.end_intersection);

      let posMeters = veh.position;
      const prev = prevVehMap.get(veh.id);
      if (prev && prev.road_id === veh.road_id && prev.lane_index === veh.lane_index) {
        posMeters = prev.position + (veh.position - prev.position) * lerpAlpha;
      }

      const usableStart = startInter && !startInter.virtual ? boxHalf + 18 : 6;
      const usableEnd = endInter && !endInter.virtual ? g.len - stopClear - 4 : g.len - 6;
      const usableSpan = Math.max(12, usableEnd - usableStart);
      const frac = Math.max(0, Math.min(1, posMeters / (veh.lane_length || 300)));

      const laneCount = Math.max(1, road.lanes.length);
      const laneW = carriageW / laneCount;
      // lane_index 0 = outer lane (right), lane_index 1 = inner lane (closer to median)
      const laneOff = g.bidir
        ? carriageW * 0.5 - laneW * (veh.lane_index + 0.5)
        : -carriageW * 0.5 + laneW * (veh.lane_index + 0.5);

      const vx = g.s0.x + g.ux * (usableStart + frac * usableSpan) + g.rx * laneOff;
      const vy = g.s0.y + g.uy * (usableStart + frac * usableSpan) + g.ry * laneOff;

      ctx.save();
      ctx.translate(vx, vy);
      ctx.rotate(Math.atan2(g.uy, g.ux));

      const carL = Math.max(6, Math.min(11, (veh.length / 300) * usableSpan * 1.4 + 4.2));
      const carW = Math.max(3, Math.min(laneW * 0.58, isSplit ? 4.5 : 5.8));

      if (veh.emergency) {
        const ring = REDUCED_MOTION ? 0.5 : (Math.sin(now / 145) + 1) * 0.5;
        ctx.beginPath();
        ctx.arc(0, 0, carL * 0.72 + ring * 4.5, 0, Math.PI * 2);
        ctx.strokeStyle = COLORS.crimson;
        ctx.globalAlpha = 0.72 - ring * 0.35;
        ctx.lineWidth = 1.3;
        ctx.stroke();
        ctx.globalAlpha = 1;
      }

      ctx.fillStyle = veh.emergency
        ? COLORS.crimson
        : veh.waiting
          ? COLORS.amber
          : COLORS.vehicleMoving;
      ctx.beginPath();
      ctx.roundRect(-carL * 0.5, -carW * 0.5, carL, carW, 1.5);
      ctx.fill();
      ctx.restore();
    }

    // 4. Kinetic phase-change impulse rings (policy views only)
    if (!isFixed && !REDUCED_MOTION) {
      state.impulses = state.impulses.filter((imp) => now - imp.bornAt < 900);
      for (const imp of state.impulses) {
        const pt = nodePos.get(imp.iid);
        if (!pt) continue;
        const t = (now - imp.bornAt) / 900;
        const ease = 1 - Math.pow(1 - t, 3);
        const r = boxHalf + ease * (boxHalf * PHI * 1.25);
        ctx.save();
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, r, 0, Math.PI * 2);
        ctx.strokeStyle = imp.color;
        ctx.globalAlpha = (1 - t) * 0.52;
        ctx.lineWidth = 1.5 * (1 - t * 0.45);
        ctx.stroke();
        ctx.restore();
      }
    }

    // 5. Draw signalized intersection boxes & virtual boundary endcaps
    for (const inter of intersections) {
      const pt = nodePos.get(inter.id);
      if (!pt) continue;

      if (inter.virtual) {
        // Minimal cardinal terminal tag (no traffic light box)
        const connected = roads.find(
          (r) => r.start_intersection === inter.id || r.end_intersection === inter.id
        );
        let ox = 0;
        let oy = 0;
        if (connected) {
          const otherId =
            connected.start_intersection === inter.id
              ? connected.end_intersection
              : connected.start_intersection;
          const otherPt = nodePos.get(otherId);
          if (otherPt) {
            const dx = pt.x - otherPt.x;
            const dy = pt.y - otherPt.y;
            const dlen = Math.hypot(dx, dy) || 1;
            ox = dx / dlen;
            oy = dy / dlen;
          }
        }
        const tag = inter.id.replace(/^v_/, "").toUpperCase();
        ctx.save();
        ctx.font = `600 ${isSplit ? 8.5 : 9.5}px "JetBrains Mono", monospace`;
        ctx.fillStyle = COLORS.muted;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(tag, pt.x + ox * (isSplit ? 11 : 15), pt.y + oy * (isSplit ? 11 : 15));
        ctx.restore();
        continue;
      }

      if (recordHits) {
        state.hitTargets.push({
          type: "intersection",
          id: inter.id,
          x: pt.x,
          y: pt.y,
          r: boxHalf + 8,
          inter,
        });
      }

      const isLit = nodeHighlighted(inter.id);
      const isSelected = !isFixed && state.selectedIntersection === inter.id;
      const isHoveredTarget = !isFixed && state.hoveredRuleActive && state.hoveredRuleTargets.has(inter.id);
      const isEmg = inter.emergency_active;
      const isYellow = inter.phase_name.includes("YELLOW");
      const signalColor = isEmg ? COLORS.crimson : isYellow ? COLORS.amber : COLORS.accent;

      ctx.save();
      ctx.globalAlpha = isFiltering && !isLit && !isSelected ? 0.36 : 1;

      // Junction box (clean rounded square matching 4-way CityFlow style)
      const rCorner = Math.max(4, Math.min(8, boxHalf * 0.24));
      ctx.beginPath();
      ctx.roundRect(pt.x - boxHalf, pt.y - boxHalf, boxHalf * 2, boxHalf * 2, rCorner);
      ctx.fillStyle = COLORS.junctionFill;
      ctx.fill();
      ctx.lineWidth = isSelected || isHoveredTarget ? 1.8 : 1.2;
      ctx.strokeStyle = isEmg
        ? COLORS.crimson
        : isSelected || isHoveredTarget
          ? COLORS.accent
          : COLORS.junctionStroke;
      ctx.stroke();

      // Active movement vectors (straight lines & smooth quadratic turns on true shifted lanes)
      for (const lnk of inter.open_links) {
        const sr = roadById.get(lnk.start_road);
        const er = roadById.get(lnk.end_road);
        if (!sr || !er) continue;
        const sg = roadGeom(sr);
        const eg = roadGeom(er);
        if (!sg || !eg) continue;
        const entryX = sg.s1.x - sg.ux * (boxHalf + 1);
        const entryY = sg.s1.y - sg.uy * (boxHalf + 1);
        const exitX = eg.s0.x + eg.ux * (boxHalf + 1);
        const exitY = eg.s0.y + eg.uy * (boxHalf + 1);

        ctx.beginPath();
        ctx.moveTo(entryX, entryY);
        ctx.quadraticCurveTo(pt.x, pt.y, exitX, exitY);
        ctx.strokeStyle = signalColor;
        ctx.globalAlpha = isEmg ? 0.72 : 0.42;
        ctx.lineWidth = isSplit ? 1.4 : 1.8;
        ctx.stroke();
      }
      ctx.globalAlpha = isFiltering && !isLit && !isSelected ? 0.36 : 1;

      // Emergency breathing beacon ring
      if (isEmg && !REDUCED_MOTION) {
        const pulse = (Math.sin(now / 170) + 1) * 0.5;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, boxHalf + 5 + pulse * 8, 0, Math.PI * 2);
        ctx.strokeStyle = COLORS.crimson;
        ctx.globalAlpha = 0.58 - pulse * 0.35;
        ctx.lineWidth = 1.6;
        ctx.stroke();
        ctx.globalAlpha = 1;
      }

      // Compact inner disc masking intersecting movement vectors behind ID
      const badgeR = Math.max(12, Math.min(18, boxHalf * 0.56));
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, badgeR, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(15, 17, 20, 0.92)";
      ctx.fill();

      // Phase progress ring tightly around center ID badge
      if (inter.phase_duration > 0 && !isEmg) {
        const frac = Math.max(0, Math.min(1, inter.phase_time / inter.phase_duration));
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, badgeR, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * frac);
        ctx.lineWidth = 2;
        ctx.strokeStyle = signalColor;
        ctx.stroke();
      } else if (isEmg) {
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, badgeR, 0, Math.PI * 2);
        ctx.lineWidth = 2;
        ctx.strokeStyle = COLORS.crimson;
        ctx.stroke();
      }

      // Node ID
      ctx.font = `600 ${isSplit ? 8.5 : 9.5}px "JetBrains Mono", monospace`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = COLORS.ink;
      ctx.fillText(inter.id, pt.x, pt.y);

      // Phase tag tucked cleanly in the NW empty diagonal quadrant (never hits N/S/E/W arms!)
      const shortPhase = inter.phase_name
        .replace("EMERGENCY_GREEN", "EMG")
        .replace("_GREEN", " · G")
        .replace("_YELLOW", " · Y");
      const elapsedSec = Math.round(inter.phase_time);
      const labelText = isEmg || (isYellow && elapsedSec === 0)
        ? shortPhase
        : `${shortPhase} ${elapsedSec}s`;

      ctx.font = `500 ${isSplit ? 8.5 : 9.5}px "JetBrains Mono", monospace`;
      ctx.textAlign = "right";
      ctx.textBaseline = "bottom";
      ctx.fillStyle = isEmg ? COLORS.crimson : isYellow ? COLORS.amber : COLORS.accent;
      ctx.fillText(labelText, pt.x - boxHalf - 5, pt.y - boxHalf - 5);

      // Golden-ratio selection reticle brackets
      if (isSelected || isHoveredTarget) {
        const br = boxHalf + 8;
        const arm = br / PHI / PHI;
        ctx.strokeStyle = COLORS.accent;
        ctx.lineWidth = 1.5;
        for (const [sx, sy] of [[-1, -1], [1, -1], [1, 1], [-1, 1]]) {
          ctx.beginPath();
          ctx.moveTo(pt.x + sx * br, pt.y + sy * (br - arm));
          ctx.lineTo(pt.x + sx * br, pt.y + sy * br);
          ctx.lineTo(pt.x + sx * (br - arm), pt.y + sy * br);
          ctx.stroke();
        }
      }

      ctx.restore();
    }

    // 6. Subtle viewport header badge in FIXED or SPLIT modes
    if (label) {
      const waitCnt = vehicles.filter((v) => v.waiting).length;
      ctx.save();
      ctx.font = `600 9.5px "JetBrains Mono", monospace`;
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      ctx.fillStyle = isFixed ? COLORS.muted : COLORS.accent;
      ctx.fillText(`${label}  ·  ${vehicles.length} ACT · ${waitCnt} WAIT`, rect.x + 16, rect.y + (isSplit ? 14 : 48));
      ctx.restore();
    }

    ctx.restore();
  }

  function drawRoadNetwork(now) {
    const w = state.canvasW;
    const h = state.canvasH;
    if (w < 2 || h < 2) return;

    ctx.clearRect(0, 0, w, h);

    const targetIso = state.iso ? 1 : 0;
    if (REDUCED_MOTION) {
      state.isoBlend = targetIso;
    } else {
      state.isoBlend += (targetIso - state.isoBlend) * 0.14;
      if (Math.abs(targetIso - state.isoBlend) < 0.002) state.isoBlend = targetIso;
    }

    const snap = state.snapshot;
    if (!snap) return;

    state.hitTargets = [];

    const fixedInter = (snap.fixed_view && snap.fixed_view.intersections) || snap.network.intersections;
    const fixedVehs = (snap.fixed_view && snap.fixed_view.vehicles) || [];

    if (state.viewMode === "split") {
      const topH = Math.floor(h * 0.5);
      const botH = h - topH;
      drawSceneIntoRect(
        { x: 0, y: 0, w, h: topH },
        snap.network.intersections,
        snap.vehicles,
        state.prevVehicles,
        now,
        { isSplit: true, label: "POLICY · DSL", isFixed: false, recordHits: true }
      );
      // Hairline divider separating policy vs fixed-time worlds
      ctx.save();
      ctx.strokeStyle = COLORS.divider;
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(0, topH + 0.5);
      ctx.lineTo(w, topH + 0.5);
      ctx.stroke();
      ctx.restore();

      drawSceneIntoRect(
        { x: 0, y: topH, w, h: botH },
        fixedInter,
        fixedVehs,
        state.prevFixedVehicles,
        now,
        { isSplit: true, label: "FIXED-TIME · 30/30s", isFixed: true, recordHits: false }
      );
    } else if (state.viewMode === "fixed") {
      drawSceneIntoRect(
        { x: 0, y: 0, w, h },
        fixedInter,
        fixedVehs,
        state.prevFixedVehicles,
        now,
        { isSplit: false, label: "FIXED-TIME · 30/30s", isFixed: true, recordHits: true }
      );
    } else {
      drawSceneIntoRect(
        { x: 0, y: 0, w, h },
        snap.network.intersections,
        snap.vehicles,
        state.prevVehicles,
        now,
        { isSplit: false, label: "", isFixed: false, recordHits: true }
      );
    }
  }

  function animationLoop(now) {
    drawRoadNetwork(now);
    requestAnimationFrame(animationLoop);
  }

  /* ------------------------------------------------------------------------
     Canvas Click & Hover Tooltip
     ------------------------------------------------------------------------ */

  dom.canvas.addEventListener("click", (event) => {
    const rect = dom.canvas.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;

    let hit = null;
    for (const item of state.hitTargets) {
      if (item.type === "intersection" && Math.hypot(x - item.x, y - item.y) <= item.r) {
        hit = item.id;
        break;
      }
    }
    setSelectedIntersection(hit === state.selectedIntersection ? null : hit);
  });

  dom.canvas.addEventListener("mousemove", (event) => {
    const rect = dom.canvas.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;

    // Priority: intersection first, then closest road segment
    for (const item of state.hitTargets) {
      if (item.type === "intersection" && Math.hypot(x - item.x, y - item.y) <= item.r) {
        const i = item.inter;
        const dur = i.phase_duration > 0 ? ` / ${Math.round(i.phase_duration)}s` : "";
        dom.stageTooltip.textContent = `${i.id} · ${i.phase_name} ${Math.round(i.phase_time)}s${dur}`;
        dom.stageTooltip.style.left = `${x}px`;
        dom.stageTooltip.style.top = `${y}px`;
        dom.stageTooltip.hidden = false;
        return;
      }
    }
    for (const item of state.hitTargets) {
      if (item.type === "road" && pointToSegmentDist(x, y, item.x1, item.y1, item.x2, item.y2) <= item.halfW) {
        const rVehs = item.vehicles.filter((v) => v.road_id === item.id);
        const waiting = rVehs.filter((v) => v.waiting).length;
        const avgSpd = rVehs.length
          ? rVehs.reduce((s, v) => s + v.speed, 0) / rVehs.length
          : 0;
        const totLen = item.road.lanes.reduce((s, l) => s + (l.length || 300), 0) || 300;
        const dens = rVehs.reduce((s, v) => s + (v.length || 4), 0) / totLen;
        dom.stageTooltip.textContent = `${item.id} · ${rVehs.length} veh · ${waiting} wait · ${avgSpd.toFixed(1)} m/s · d=${dens.toFixed(2)}`;
        dom.stageTooltip.style.left = `${x}px`;
        dom.stageTooltip.style.top = `${y}px`;
        dom.stageTooltip.hidden = false;
        return;
      }
    }
    dom.stageTooltip.hidden = true;
  });

  dom.canvas.addEventListener("mouseleave", () => {
    dom.stageTooltip.hidden = true;
  });

  /* ------------------------------------------------------------------------
     Magnetic Micro-Physics on Primary CTA
     ------------------------------------------------------------------------ */

  if (!REDUCED_MOTION) {
    dom.btnRun.addEventListener("mousemove", (event) => {
      const rect = dom.btnRun.getBoundingClientRect();
      const ox = (event.clientX - (rect.left + rect.width / 2)) * 0.18;
      const oy = (event.clientY - (rect.top + rect.height / 2)) * 0.22;
      dom.btnRun.style.transform = `translate3d(${ox.toFixed(1)}px, ${oy.toFixed(1)}px, 0)`;
    });
    dom.btnRun.addEventListener("mouseleave", () => {
      dom.btnRun.style.transform = "";
    });
  }

  /* ------------------------------------------------------------------------
     Event Bindings & Keyboard Shortcuts
     ------------------------------------------------------------------------ */

  dom.btnRun.addEventListener("click", () => setRunning(!state.running));
  dom.btnStep1.addEventListener("click", () => doStep(1));
  dom.btnStep10.addEventListener("click", () => doStep(10));
  if (dom.btnSpawnEmg) dom.btnSpawnEmg.addEventListener("click", () => doSpawnEmergency());
  dom.btnReset.addEventListener("click", () => doReset(state.snapshot ? state.snapshot.preset : "arterial"));
  dom.btnClearFocus.addEventListener("click", () => setSelectedIntersection(null));
  dom.btnDismissError.addEventListener("click", clearError);

  dom.btnIso.addEventListener("click", () => {
    state.iso = !state.iso;
    dom.btnIso.setAttribute("aria-pressed", String(state.iso));
  });

  dom.presetSwitcher.addEventListener("click", (event) => {
    const btn = event.target.closest(".preset-btn");
    if (!btn) return;
    doReset(btn.dataset.preset);
  });

  dom.viewSwitcher.addEventListener("click", (event) => {
    const btn = event.target.closest(".view-btn");
    if (!btn) return;
    setViewMode(btn.dataset.view);
  });

  document.querySelectorAll(".chip-btn[data-speed]").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".chip-btn[data-speed]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      state.speed = Number(btn.dataset.speed);
      if (state.running) scheduleNextTick();
    });
  });

  dom.btnEditDsl.addEventListener("click", () => setEditorOpen(!state.editorOpen));
  dom.btnValidateDsl.addEventListener("click", handleValidateDsl);
  dom.btnApplyDsl.addEventListener("click", handleApplyDsl);

  window.addEventListener("keydown", (event) => {
    if (event.target.tagName === "TEXTAREA" || event.target.tagName === "INPUT") return;
    if (event.code === "Space") {
      event.preventDefault();
      setRunning(!state.running);
    } else if (event.key.toLowerCase() === "s") {
      doStep(1);
    } else if (event.key.toLowerCase() === "e") {
      doSpawnEmergency();
    } else if (event.key.toLowerCase() === "r") {
      doReset(state.snapshot ? state.snapshot.preset : "arterial");
    } else if (event.key.toLowerCase() === "i") {
      state.iso = !state.iso;
      dom.btnIso.setAttribute("aria-pressed", String(state.iso));
    } else if (event.key.toLowerCase() === "v") {
      const order = ["policy", "fixed", "split"];
      setViewMode(order[(order.indexOf(state.viewMode) + 1) % order.length]);
    }
  });

  window.addEventListener("resize", () => {
    resizeCanvas();
    if (state.snapshot) syncPresetThumb(state.snapshot.preset);
  });

  /* ------------------------------------------------------------------------
     Boot
     ------------------------------------------------------------------------ */

  async function init() {
    resizeCanvas();
    requestAnimationFrame(animationLoop);
    try {
      const snap = await apiGet("/api/state");
      ingestSnapshot(snap);
      syncPresetThumb(snap.preset);
    } catch (error) {
      dom.stageSkeleton.classList.add("hidden");
      showError(`Unable to reach CityFlow-Lite server: ${error.message}`);
    }
  }

  init();
})();
