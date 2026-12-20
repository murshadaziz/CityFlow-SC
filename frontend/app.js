/* ==========================================================================
   CityFlow-Lite — Chronometric Cartography Client
   60fps Canvas Interpolation · Golden-Ratio Geometry · Lockstep API Bridge
   ========================================================================== */

(() => {
  "use strict";

  const PHI = 1.6180339887;
  const COLORS = {
    void: "#0F1114",
    stage: "#13161A",
    road: "#1F252E",
    roadEdge: "#363F4D",
    laneDash: "rgba(138, 147, 162, 0.36)",
    nodeFill: "#1E242D",
    nodeStroke: "#3B4452",
    ink: "#E8ECF2",
    vehicleMoving: "rgba(154, 165, 181, 0.82)",
    muted: "#8A93A2",
    dim: "#626D7D",
    accent: "#2EBD85",
    accentSoft: "rgba(46, 189, 133, 0.28)",
    accentWash: "rgba(46, 189, 133, 0.09)",
    amber: "#D99B26",
    amberSoft: "rgba(217, 155, 38, 0.28)",
    crimson: "#D45D5D",
    crimsonSoft: "rgba(212, 93, 93, 0.28)",
  };

  // Canonical 2x2 intersection coordinates in normalized unit space
  const NODE_LAYOUT = {
    int_1: { gx: 0, gy: 0 },
    int_2: { gx: 1, gy: 0 },
    int_3: { gx: 0, gy: 1 },
    int_4: { gx: 1, gy: 1 },
  };

  const REDUCED_MOTION = window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  const dom = {
    canvas: document.getElementById("network-canvas"),
    stagePane: document.getElementById("stage-pane"),
    stageSkeleton: document.getElementById("stage-skeleton"),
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
    lastUpdateAt: performance.now(),
    stepDurationMs: 250,
    running: false,
    inFlight: false,
    speed: 4,
    timerId: null,
    iso: false,
    isoBlend: 0,
    selectedIntersection: null,
    hoveredRuleTargets: new Set(),
    hoveredRuleActive: false,
    impulses: [], // { iid, bornAt, color }
    lastAppliedKeys: new Set(),
    editorOpen: false,
    renderedRulesKey: "",
    nodeScreenPositions: new Map(),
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
     Preset Segmented Control Thumb
     ------------------------------------------------------------------------ */

  function syncPresetThumb(activePreset) {
    const buttons = Array.from(dom.presetSwitcher.querySelectorAll(".preset-btn"));
    let targetBtn = null;
    for (const btn of buttons) {
      const match = btn.dataset.preset === activePreset;
      btn.classList.toggle("active", match);
      if (match) targetBtn = btn;
    }
    if (!targetBtn) return;
    dom.presetThumb.style.width = `${targetBtn.offsetWidth}px`;
    dom.presetThumb.style.transform = `translate3d(${targetBtn.offsetLeft - 3}px, 0, 0)`;
  }

  /* ------------------------------------------------------------------------
     State Ingestion & DOM Updates
     ------------------------------------------------------------------------ */

  function ingestSnapshot(nextSnap) {
    const now = performance.now();
    // Snapshot previous vehicle positions for smooth 60fps interpolation
    const prevMap = new Map();
    if (state.snapshot && nextSnap.step > state.snapshot.step) {
      for (const v of state.snapshot.vehicles) {
        prevMap.set(v.id, v);
      }
      state.stepDurationMs = Math.max(90, Math.min(900, 1000 / state.speed));
    }
    state.prevVehicles = prevMap;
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
    // Float effective > noop > hold > previously fired > idle so active controls never hide.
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

    const area =
      `${toLine(policyPts)} L${lastPt[0].toFixed(1)},${h} L${policyPts[0][0].toFixed(1)},${h} Z`;
    dom.sparkArea.setAttribute("d", area);
  }

  function renderEventStream(events) {
    if (!events || !events.length) {
      dom.eventStream.innerHTML = '<div class="stream-empty mono">READY · PRESS RUN</div>';
      return;
    }
    // Collapse consecutive identical events so repeated idempotent actions don't spam 3 lines.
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
    await doReset(state.snapshot ? state.snapshot.preset : "rush", dom.dslTextarea.value);
    setEditorOpen(false);
  }

  /* ------------------------------------------------------------------------
     High-DPI Canvas Renderer (Golden-Ratio 2x2 Network + Optional Isometric)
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

  function projectPoint(wx, wy, w, h, isoT) {
    // Center world square around (0.5, 0.5) using golden-ratio frame proportion
    const span = Math.min(w, h) * 0.60;
    const cx = w * 0.5;
    const cy = h * 0.5;
    const lx = (wx - 0.5) * span;
    const ly = (wy - 0.5) * span;

    // Smooth blend between crisp 2D orthographic and elevated isometric plane
    const rot = -Math.PI / 5.5 * isoT;
    const rx = lx * Math.cos(rot) - ly * Math.sin(rot);
    const ry = lx * Math.sin(rot) + ly * Math.cos(rot);
    const squashY = 1 - 0.34 * isoT;
    return { x: cx + rx, y: cy + ry * squashY };
  }

  function drawRoadNetwork(now) {
    const w = state.canvasW;
    const h = state.canvasH;
    if (w < 2 || h < 2) return;

    ctx.clearRect(0, 0, w, h);

    // Smooth isometric blend transition
    const targetIso = state.iso ? 1 : 0;
    if (REDUCED_MOTION) {
      state.isoBlend = targetIso;
    } else {
      state.isoBlend += (targetIso - state.isoBlend) * 0.14;
      if (Math.abs(targetIso - state.isoBlend) < 0.002) state.isoBlend = targetIso;
    }

    const snap = state.snapshot;
    if (!snap) return;

    const isoT = state.isoBlend;
    const nodes = {};
    for (const [iid, pos] of Object.entries(NODE_LAYOUT)) {
      const p = projectPoint(pos.gx, pos.gy, w, h, isoT);
      nodes[iid] = p;
      state.nodeScreenPositions.set(iid, p);
    }

    // Subtle calibration crosshairs
    ctx.save();
    ctx.strokeStyle = "rgba(138, 147, 162, 0.065)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(w * 0.5, 24);
    ctx.lineTo(w * 0.5, h - 24);
    ctx.moveTo(24, h * 0.5);
    ctx.lineTo(w - 24, h * 0.5);
    ctx.stroke();
    ctx.restore();

    const roadWidth = Math.max(44, Math.min(60, Math.min(w, h) * 0.094));
    const nodeRadius = roadWidth * 0.60;
    const isFiltering = state.hoveredRuleActive || Boolean(state.selectedIntersection);

    // Aggregate per-road live telemetry so DSL conditions are directly verifiable on canvas.
    const roadStats = new Map();
    for (const road of snap.network.roads) {
      const vehs = snap.vehicles.filter((v) => v.road_id === road.id);
      const waiting = vehs.filter((v) => v.waiting).length;
      const avgSpeed = vehs.length
        ? vehs.reduce((sum, v) => sum + v.speed, 0) / vehs.length
        : 0;
      const totalLen = road.lanes.reduce((sum, l) => sum + (l.length || 300), 0) || 300;
      const density = vehs.reduce((sum, v) => sum + (v.length || 4), 0) / totalLen;
      roadStats.set(road.id, { count: vehs.length, waiting, avgSpeed, density });
    }

    const roadHighlighted = (road) => {
      if (!state.hoveredRuleActive) return true;
      if (state.hoveredRuleTargets.has(road.id)) return true;
      return road.lanes.some((l) => state.hoveredRuleTargets.has(l.id));
    };

    const nodeHighlighted = (iid) => {
      if (state.hoveredRuleActive) return state.hoveredRuleTargets.has(iid);
      if (state.selectedIntersection) return state.selectedIntersection === iid;
      return true;
    };

    // 1. Draw recessed graphite roadbeds, lane dividers, chevrons, outward labels, and stop bars
    for (const road of snap.network.roads) {
      const p0 = nodes[road.start_intersection];
      const p1 = nodes[road.end_intersection];
      if (!p0 || !p1) continue;

      const dx = p1.x - p0.x;
      const dy = p1.y - p0.y;
      const len = Math.hypot(dx, dy) || 1;
      const ux = dx / len;
      const uy = dy / len;
      const nx = -uy;
      const ny = ux;

      const isLit = roadHighlighted(road);
      const laneCount = Math.max(1, road.lanes.length);
      const laneW = roadWidth / laneCount;

      ctx.save();
      ctx.globalAlpha = state.hoveredRuleActive && !isLit ? 0.24 : 1;

      // Outer boundary edge
      ctx.beginPath();
      ctx.moveTo(p0.x, p0.y);
      ctx.lineTo(p1.x, p1.y);
      ctx.lineWidth = roadWidth + 2.5;
      ctx.strokeStyle = state.hoveredRuleActive && isLit ? COLORS.accent : COLORS.roadEdge;
      ctx.lineCap = "butt";
      ctx.stroke();

      // Road asphalt surface (clearly separated from #13161A stage)
      ctx.beginPath();
      ctx.moveTo(p0.x, p0.y);
      ctx.lineTo(p1.x, p1.y);
      ctx.lineWidth = roadWidth;
      ctx.strokeStyle = COLORS.road;
      ctx.stroke();

      // Soft wash on hovered target lane
      if (state.hoveredRuleActive) {
        road.lanes.forEach((lane, idx) => {
          if (!state.hoveredRuleTargets.has(lane.id)) return;
          const offset = -roadWidth / 2 + laneW * (idx + 0.5);
          ctx.beginPath();
          ctx.moveTo(p0.x + nx * offset, p0.y + ny * offset);
          ctx.lineTo(p1.x + nx * offset, p1.y + ny * offset);
          ctx.lineWidth = laneW - 2;
          ctx.strokeStyle = "rgba(46, 189, 133, 0.22)";
          ctx.stroke();
        });
      }

      // Crisp dashed lane divider
      if (laneCount > 1) {
        ctx.save();
        ctx.setLineDash([7, 7]);
        ctx.lineWidth = 1;
        ctx.strokeStyle = COLORS.laneDash;
        for (let i = 1; i < laneCount; i++) {
          const off = -roadWidth / 2 + laneW * i;
          ctx.beginPath();
          ctx.moveTo(p0.x + nx * off, p0.y + ny * off);
          ctx.lineTo(p1.x + nx * off, p1.y + ny * off);
          ctx.stroke();
        }
        ctx.restore();
      }

      // Golden-ratio surveyor ticks (0.382 / 0.618 along each road axis)
      ctx.strokeStyle = "rgba(138, 147, 162, 0.26)";
      ctx.lineWidth = 1;
      for (const ratio of [0.382, 0.618]) {
        const tx = p0.x + dx * ratio;
        const ty = p0.y + dy * ratio;
        const half = roadWidth * 0.5 + 4;
        ctx.beginPath();
        ctx.moveTo(tx + nx * half, ty + ny * half);
        ctx.lineTo(tx + nx * (half + 5), ty + ny * (half + 5));
        ctx.stroke();
      }

      // Directional flow chevrons strictly inside roadbed
      const midX = (p0.x + p1.x) * 0.5;
      const midY = (p0.y + p1.y) * 0.5;
      ctx.strokeStyle = "rgba(138, 147, 162, 0.34)";
      ctx.lineWidth = 1.3;
      for (const frac of [0.28, 0.72]) {
        const cxm = p0.x + dx * frac;
        const cym = p0.y + dy * frac;
        ctx.beginPath();
        ctx.moveTo(cxm - ux * 4 + nx * 4, cym - uy * 4 + ny * 4);
        ctx.lineTo(cxm + ux * 4, cym + uy * 4);
        ctx.lineTo(cxm - ux * 4 - nx * 4, cym - uy * 4 - ny * 4);
        ctx.stroke();
      }

      // Strict outward cardinal vector pointing away from the 2x2 center (0.5, 0.5)
      const cxWorld = (nodes.int_1.x + nodes.int_4.x) * 0.5;
      const cyWorld = (nodes.int_1.y + nodes.int_4.y) * 0.5;
      const outSign = (midX - cxWorld) * nx + (midY - cyWorld) * ny >= 0 ? 1 : -1;
      const ox = nx * outSign;
      const oy = ny * outSign;

      // Road & lane annotation strictly OUTSIDE the roadbed (zero overlap!)
      const isVertical = Math.abs(dy) > Math.abs(dx);
      const labelDist = roadWidth * 0.5 + (isVertical ? 18 : 22);
      const lx = midX + ox * labelDist;
      const ly = midY + oy * labelDist;

      ctx.textBaseline = "middle";
      if (isVertical) {
        ctx.textAlign = ox >= 0 ? "left" : "right";
      } else {
        ctx.textAlign = "center";
      }
      ctx.font = `600 10.5px "JetBrains Mono", monospace`;
      ctx.fillStyle = state.hoveredRuleActive && isLit ? COLORS.accent : COLORS.ink;
      ctx.fillText(road.id, lx, ly - 6);
      ctx.font = `400 10px "JetBrains Mono", monospace`;
      ctx.fillStyle = COLORS.muted;
      ctx.fillText(road.lanes.map((l) => l.id).join(" · "), lx, ly + 7);

      // Live per-road telemetry readout tucked cleanly on the INNER void perimeter
      const st = roadStats.get(road.id);
      const innerSpan = Math.min(
        Math.abs(nodes.int_2.x - nodes.int_1.x),
        Math.abs(nodes.int_3.y - nodes.int_1.y)
      );
      if (st && innerSpan >= 280) {
        const innerDist = roadWidth * 0.5 + 18;
        const ix = midX - ox * innerDist;
        const iy = midY - oy * innerDist;
        ctx.font = `500 9.5px "JetBrains Mono", monospace`;
        ctx.textAlign = isVertical ? (ox >= 0 ? "right" : "left") : "center";
        ctx.fillStyle = st.waiting > 0 ? COLORS.amber : COLORS.muted;
        ctx.fillText(
          `w:${st.waiting}  v:${st.avgSpeed.toFixed(1)}  d:${st.density.toFixed(2)}`,
          ix,
          iy
        );
      }

      // Stop line bar clipped safely before intersection halo (nodeRadius + 6)
      const stopX = p1.x - ux * (nodeRadius + 6);
      const stopY = p1.y - uy * (nodeRadius + 6);
      const endInt = snap.network.intersections.find((i) => i.id === road.end_intersection);
      const hasOpenLink = endInt
        ? endInt.open_links.some((lnk) => lnk.start_road === road.id)
        : false;
      const phaseColor = !endInt
        ? COLORS.dim
        : endInt.emergency_active && hasOpenLink
          ? COLORS.crimson
          : endInt.phase_name.includes("YELLOW") && hasOpenLink
            ? COLORS.amber
            : hasOpenLink
              ? COLORS.accent
              : "#465060";

      ctx.beginPath();
      ctx.moveTo(stopX - nx * (roadWidth * 0.44), stopY - ny * (roadWidth * 0.44));
      ctx.lineTo(stopX + nx * (roadWidth * 0.44), stopY + ny * (roadWidth * 0.44));
      ctx.lineWidth = hasOpenLink ? 3 : 2;
      ctx.strokeStyle = phaseColor;
      ctx.stroke();

      ctx.restore();
    }

    // 2. Understated Operational Center Readout inside the 2x2 void
    const centerX = (nodes.int_1.x + nodes.int_4.x) * 0.5;
    const centerY = (nodes.int_1.y + nodes.int_4.y) * 0.5;
    const totalWait = snap.vehicles.filter((v) => v.waiting).length;
    ctx.save();
    ctx.globalAlpha = state.hoveredRuleActive ? 0.3 : 1;
    ctx.strokeStyle = "rgba(138, 147, 162, 0.14)";
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.arc(centerX, centerY, 44, 0, Math.PI * 2);
    ctx.stroke();

    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.font = `600 9px "Outfit", sans-serif`;
    ctx.fillStyle = COLORS.dim;
    ctx.fillText("NETWORK LOAD", centerX, centerY - 12);
    ctx.font = `500 18px "JetBrains Mono", monospace`;
    ctx.fillStyle = COLORS.ink;
    ctx.fillText(String(snap.vehicles.length), centerX, centerY + 4);
    ctx.font = `500 9.5px "JetBrains Mono", monospace`;
    ctx.fillStyle = totalWait > 0 ? COLORS.amber : COLORS.muted;
    ctx.fillText(`${totalWait} WAITING`, centerX, centerY + 21);
    ctx.restore();

    // 3. Draw Smoothly Interpolated Vehicles (demoted substrate so signals own focus)
    const lerpAlpha = REDUCED_MOTION
      ? 1
      : Math.max(0, Math.min(1, (now - state.lastUpdateAt) / state.stepDurationMs));
    const roadById = new Map(snap.network.roads.map((r) => [r.id, r]));

    for (const veh of snap.vehicles) {
      const road = roadById.get(veh.road_id);
      if (!road) continue;
      const p0 = nodes[road.start_intersection];
      const p1 = nodes[road.end_intersection];
      if (!p0 || !p1) continue;

      let posMeters = veh.position;
      const prev = state.prevVehicles.get(veh.id);
      if (prev && prev.road_id === veh.road_id && prev.lane_index === veh.lane_index) {
        posMeters = prev.position + (veh.position - prev.position) * lerpAlpha;
      }

      const dx = p1.x - p0.x;
      const dy = p1.y - p0.y;
      const fullLen = Math.hypot(dx, dy) || 1;
      const ux = dx / fullLen;
      const uy = dy / fullLen;
      const nx = -uy;
      const ny = ux;

      // Clip cars cleanly away from intersection node halos
      const usableStart = nodeRadius + 11;
      const usableEnd = fullLen - nodeRadius - 14;
      const usableSpan = Math.max(20, usableEnd - usableStart);
      const frac = Math.max(0, Math.min(1, posMeters / (veh.lane_length || 300)));

      const laneCount = Math.max(1, road.lanes.length);
      const laneW = roadWidth / laneCount;
      const laneOffset = -roadWidth / 2 + laneW * (veh.lane_index + 0.5);

      const vx = p0.x + ux * (usableStart + frac * usableSpan) + nx * laneOffset;
      const vy = p0.y + uy * (usableStart + frac * usableSpan) + ny * laneOffset;
      const angle = Math.atan2(dy, dx);

      ctx.save();
      ctx.translate(vx, vy);
      ctx.rotate(angle);

      const carL = Math.max(9, Math.min(14, (veh.length / 300) * usableSpan * 1.35 + 6));
      const carW = Math.min(laneW * 0.52, 7);

      if (veh.emergency) {
        const ring = REDUCED_MOTION ? 0.5 : (Math.sin(now / 150) + 1) * 0.5;
        ctx.beginPath();
        ctx.arc(0, 0, carL * 0.72 + ring * 5, 0, Math.PI * 2);
        ctx.strokeStyle = COLORS.crimson;
        ctx.globalAlpha = 0.65 - ring * 0.35;
        ctx.lineWidth = 1.4;
        ctx.stroke();
        ctx.globalAlpha = 1;
      }

      ctx.fillStyle = veh.emergency
        ? COLORS.crimson
        : veh.waiting
          ? COLORS.amber
          : COLORS.vehicleMoving;
      ctx.beginPath();
      ctx.roundRect(-carL * 0.5, -carW * 0.5, carL, carW, 2);
      ctx.fill();

      ctx.restore();
    }

    // 4. Kinetic phase-change impulse rings (Design Spell)
    state.impulses = state.impulses.filter((imp) => now - imp.bornAt < 900);
    if (!REDUCED_MOTION) {
      for (const imp of state.impulses) {
        const pt = nodes[imp.iid];
        if (!pt) continue;
        const t = (now - imp.bornAt) / 900;
        const ease = 1 - Math.pow(1 - t, 3);
        const r = nodeRadius + ease * (nodeRadius * PHI * 1.35);
        ctx.save();
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, r, 0, Math.PI * 2);
        ctx.strokeStyle = imp.color;
        ctx.globalAlpha = (1 - t) * 0.52;
        ctx.lineWidth = 1.6 * (1 - t * 0.5);
        ctx.stroke();
        ctx.restore();
      }
    }

    // 5. Draw Intersection Nodes LAST with crisp #0F1114 halo so nothing ever collides
    for (const inter of snap.network.intersections) {
      const pt = nodes[inter.id];
      if (!pt) continue;

      const isLit = nodeHighlighted(inter.id);
      const isSelected = state.selectedIntersection === inter.id;
      const isHoveredTarget = state.hoveredRuleActive && state.hoveredRuleTargets.has(inter.id);
      const isEmg = inter.emergency_active;
      const isYellow = inter.phase_name.includes("YELLOW");
      const signalColor = isEmg ? COLORS.crimson : isYellow ? COLORS.amber : COLORS.accent;

      ctx.save();
      ctx.globalAlpha = isFiltering && !isLit && !isSelected ? 0.36 : 1;

      // Clean outer halo disc blocking roadbed/stop-line bleed
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, nodeRadius + 3, 0, Math.PI * 2);
      ctx.fillStyle = COLORS.void;
      ctx.fill();

      // Node body
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, nodeRadius, 0, Math.PI * 2);
      ctx.fillStyle = COLORS.nodeFill;
      ctx.fill();
      ctx.lineWidth = isSelected || isHoveredTarget ? 2 : 1.3;
      ctx.strokeStyle = isEmg
        ? COLORS.crimson
        : isSelected || isHoveredTarget
          ? COLORS.accent
          : COLORS.nodeStroke;
      ctx.stroke();

      // Open signal vector curve (true incoming/outgoing road direction, masked behind text disc)
      for (const lnk of inter.open_links) {
        const startRoad = roadById.get(lnk.start_road);
        const endRoad = roadById.get(lnk.end_road);
        if (!startRoad || !endRoad) continue;
        const s0 = nodes[startRoad.start_intersection];
        const s1 = nodes[startRoad.end_intersection];
        const e0 = nodes[endRoad.start_intersection];
        const e1 = nodes[endRoad.end_intersection];
        if (!s0 || !s1 || !e0 || !e1) continue;

        const inLen = Math.hypot(s1.x - s0.x, s1.y - s0.y) || 1;
        const outLen = Math.hypot(e1.x - e0.x, e1.y - e0.y) || 1;
        const v1x = (s0.x - s1.x) / inLen;
        const v1y = (s0.y - s1.y) / inLen;
        const v2x = (e1.x - e0.x) / outLen;
        const v2y = (e1.y - e0.y) / outLen;

        ctx.beginPath();
        ctx.moveTo(pt.x + v1x * (nodeRadius - 5), pt.y + v1y * (nodeRadius - 5));
        ctx.quadraticCurveTo(pt.x, pt.y, pt.x + v2x * (nodeRadius - 5), pt.y + v2y * (nodeRadius - 5));
        ctx.strokeStyle = signalColor;
        ctx.globalAlpha = 0.65;
        ctx.lineWidth = 2.2;
        ctx.stroke();
      }
      ctx.globalAlpha = isFiltering && !isLit && !isSelected ? 0.36 : 1;

      // Active-phase progress arc with crisp focal emphasis
      if (inter.phase_duration > 0 && !isEmg) {
        const frac = Math.max(0, Math.min(1, inter.phase_time / inter.phase_duration));
        ctx.save();
        if (!isYellow) {
          ctx.shadowBlur = 12;
          ctx.shadowColor = "rgba(46, 189, 133, 0.35)";
        }
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, nodeRadius - 2.5, -Math.PI / 2, -Math.PI / 2 + Math.PI * 2 * frac);
        ctx.lineWidth = 2.6;
        ctx.strokeStyle = signalColor;
        ctx.stroke();
        ctx.restore();
      }

      // Emergency breathing beacon ring
      if (isEmg && !REDUCED_MOTION) {
        const pulse = (Math.sin(now / 180) + 1) * 0.5;
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, nodeRadius + 6 + pulse * 8, 0, Math.PI * 2);
        ctx.strokeStyle = COLORS.crimson;
        ctx.globalAlpha = 0.55 - pulse * 0.35;
        ctx.lineWidth = 1.6;
        ctx.stroke();
        ctx.globalAlpha = 1;
      }

      // Inner badge disc keeps intersection ID crystal-clear over signal vectors
      ctx.beginPath();
      ctx.arc(pt.x, pt.y, nodeRadius * 0.56, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(15, 17, 20, 0.9)";
      ctx.fill();

      // Intersection ID label
      ctx.font = `600 10.5px "JetBrains Mono", monospace`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillStyle = COLORS.ink;
      ctx.fillText(inter.id, pt.x, pt.y);

      // Centered phase micro-tag (suppress meaningless Y 0s noise)
      const tagY = pt.y + (NODE_LAYOUT[inter.id].gy === 0 ? -nodeRadius - 15 : nodeRadius + 15);
      ctx.font = `500 10px "JetBrains Mono", monospace`;
      ctx.textAlign = "center";
      ctx.fillStyle = isEmg
        ? COLORS.crimson
        : isYellow
          ? COLORS.amber
          : inter.phase_time >= 1
            ? COLORS.accent
            : COLORS.muted;
      const shortPhase = inter.phase_name
        .replace("EMERGENCY_GREEN", "EMG")
        .replace("_GREEN", " · G")
        .replace("_YELLOW", " · Y");
      const elapsedSec = Math.round(inter.phase_time);
      const labelText = isEmg || (isYellow && elapsedSec === 0)
        ? shortPhase
        : `${shortPhase} ${elapsedSec}s`;
      ctx.fillText(labelText, pt.x, tagY);

      // Golden-ratio selection / hover reticle brackets
      if (isSelected || isHoveredTarget) {
        const br = nodeRadius + 10;
        const arm = br / PHI / PHI;
        ctx.strokeStyle = COLORS.accent;
        ctx.lineWidth = 1.6;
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
  }

  function animationLoop(now) {
    drawRoadNetwork(now);
    requestAnimationFrame(animationLoop);
  }

  /* ------------------------------------------------------------------------
     Canvas Click Hit-Testing (Intersection Focus)
     ------------------------------------------------------------------------ */

  dom.canvas.addEventListener("click", (event) => {
    const rect = dom.canvas.getBoundingClientRect();
    const x = event.clientX - rect.left;
    const y = event.clientY - rect.top;

    let hit = null;
    for (const [iid, pt] of state.nodeScreenPositions.entries()) {
      if (Math.hypot(x - pt.x, y - pt.y) <= 38) {
        hit = iid;
        break;
      }
    }
    setSelectedIntersection(hit === state.selectedIntersection ? null : hit);
  });

  /* ------------------------------------------------------------------------
     Magnetic Micro-Physics on Primary CTA (Design Spell)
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
  dom.btnReset.addEventListener("click", () => doReset(state.snapshot ? state.snapshot.preset : "rush"));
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
      doReset(state.snapshot ? state.snapshot.preset : "rush");
    } else if (event.key.toLowerCase() === "i") {
      state.iso = !state.iso;
      dom.btnIso.setAttribute("aria-pressed", String(state.iso));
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
