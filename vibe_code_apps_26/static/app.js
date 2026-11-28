(() => {
  "use strict";

  let state = null;
  let poll = null;
  let history = { dat: [], sap: [], flow: [], zone: [] };
  const $ = (id) => document.getElementById(id);

  async function api(path, opts) {
    const r = await fetch(path, Object.assign({ headers: { "Content-Type": "application/json" } }, opts || {}));
    return r.json();
  }

  async function refresh() {
    state = await api("/api/sim/state");
    render();
  }

  async function control(patch) {
    state = await api("/api/sim/control", { method: "POST", body: JSON.stringify(patch) });
    render();
  }

  function fmtTemp(c) {
    if (c == null) return "—";
    const u = $("ctl-units").value;
    const f = (c * 9) / 5 + 32;
    if (u === "imperial") return f.toFixed(1) + " °F";
    if (u === "both") return `${c.toFixed(1)} °C / ${f.toFixed(1)} °F`;
    return c.toFixed(1) + " °C";
  }

  function fmtFlow(v) {
    if (v == null) return "—";
    const u = $("ctl-units").value;
    const cfm = v * 2118.88;
    if (u === "imperial") return cfm.toFixed(0) + " cfm";
    if (u === "both") return `${v.toFixed(3)} m³/s / ${cfm.toFixed(0)} cfm`;
    return v.toFixed(3) + " m³/s";
  }

  function fmtPress(v) {
    if (v == null) return "—";
    const u = $("ctl-units").value;
    const inwg = v * 0.00401463;
    if (u === "imperial") return inwg.toFixed(2) + " in w.g.";
    if (u === "both") return `${v.toFixed(0)} Pa / ${inwg.toFixed(2)} in w.g.`;
    return v.toFixed(0) + " Pa";
  }

  function renderPills() {
    const p = state.permissives || {};
    const el = $("status-pills");
    el.innerHTML = "";
    Object.entries(p).forEach(([k, ok]) => {
      const span = document.createElement("span");
      span.className = "pill " + (ok ? "ok" : "bad");
      span.textContent = k + (ok ? " OK" : " BLOCK");
      el.appendChild(span);
    });
    (state.faults_active || []).forEach((f) => {
      const span = document.createElement("span");
      span.className = "pill warn";
      span.textContent = f;
      el.appendChild(span);
    });
  }

  function renderAlarmBanner() {
    const active = (state.alarms || []).filter((a) => a.active);
    const el = $("alarm-banner");
    if (!el) return;
    if (!active.length) {
      el.classList.add("hidden");
      el.textContent = "";
      return;
    }
    el.classList.remove("hidden");
    el.textContent = "ALARM · " + active.map((a) => `${a.id} ${a.title}`).join(" · ");
  }

  function renderPid(pts) {
    $("sim-clock").textContent = state.clock || "—";
    $("pid-OA").textContent = fmtTemp(pts.outdoor_air_intake_temperature);
    $("pid-MAT").textContent = fmtTemp(pts.mixed_air_temperature);
    const fanPct = (pts.supply_fan_command||0)*100 || 0;
    $("pid-FAN").textContent = fanPct.toFixed(0) + "%";
    $("pid-DAT").textContent = "DAT " + fmtTemp(pts.discharge_air_temperature);
    $("pid-SAP").textContent = "SAP " + fmtPress(pts.discharge_air_static_pressure_sensed ?? pts.discharge_air_static_pressure);
    const pumpPct = ((pts.chilled_water_pump_command ?? pts.pump_command ?? 0) * 100).toFixed(0);
    if ($("pid-PUMP")) $("pid-PUMP").textContent = pumpPct + "% · " + (pts.hw_loop_flow_m3s || 0).toFixed(4) + " m³/s";
    if ($("pid-BOILER")) $("pid-BOILER").textContent = (pts.boiler_operating_status ? "ON" : "OFF") + " · " + fmtTemp(pts.supply_hot_water_temperature);
    $("timeline-bar").textContent = Object.entries(state.permissives || {})
      .map(([k, v]) => `${k}: ${v ? "GO" : "HOLD"}`)
      .join(" · ");

    const faults = state.faults_active || [];
    const fanTrip = faults.includes("fan_vfd_fault") || faults.includes("return_fan_trip");
    const datBad = faults.includes("failed_dat_sensor") || faults.includes("leaking_cooling_valve");
    const fanDisc = document.querySelector(".fan-disc");
    const datTag = $("pid-DAT");
    if (fanDisc) fanDisc.classList.toggle("trip", fanTrip);
    if (datTag) datTag.classList.toggle("bad", datBad);
    document.querySelectorAll(".flow-line").forEach((ln) => {
      const slow = fanPct < 35;
      const stop = fanTrip || fanPct < 5;
      ln.classList.toggle("slow", slow && !stop);
      ln.classList.toggle("stop", stop);
      const dur = Math.max(0.35, 2.5 - fanPct / 60);
      ln.style.animationDuration = dur + "s";
    });
    const rotor = $("fan-rotor");
    if (rotor) rotor.style.animationDuration = Math.max(0.5, 3.2 - fanPct / 40) + "s";

    history.dat.push(pts.discharge_air_temperature || 0);
    history.sap.push(pts.discharge_air_static_pressure || 0);
    history.flow.push(pts.discharge_air_volume_flow_rate || 0);
    history.zone.push(pts['zone_air_temperature@SPACE3-1']||pts.zone_air_temperature || 22);
    ["dat", "sap", "flow", "zone"].forEach((k) => {
      if (history[k].length > 48) history[k].shift();
    });
    renderAlarmBanner();
  }

  function renderTree(node, parent) {
    const ul = document.createElement("ul");
    const li = document.createElement("li");
    li.textContent = `${node.label} · ${node.type || "?"}`;
    ul.appendChild(li);
    (node.children || []).forEach((ch) => {
      const sub = document.createElement("ul");
      renderTree(ch, sub);
      li.appendChild(sub);
    });
    parent.appendChild(ul);
  }

  function collectVavFromTree(node, out, seen) {
    if (!node) return out;
    if (node.type === "VAV_Box") {
      const zpt = (node.points || []).find((p) => p.role === "zone_air_temperature");
      const zn = (zpt && zpt.energyplus_zone) || node.energyplus_zone;
      const key = zn || node.uri;
      if (zn && !seen.has(key)) {
        seen.add(key);
        out.push({ label: node.label, zone: zn });
      }
    }
    (node.children || []).forEach((ch) => collectVavFromTree(ch, out, seen));
    return out;
  }

  function renderSiteHeader() {
    const m = state.site_meta || {};
    if ($("hdr-title")) $("hdr-title").textContent = m.building_label || state.claim || "Building sim";
    const parts = [];
    if (m.climate_zone) parts.push(String(m.climate_zone).replace(/^ASHRAE\s*/i, "CZ"));
    if (m.floor_area_sqft) parts.push(`~${Math.round(m.floor_area_sqft).toLocaleString()} ft²`);
    if (m.vav_terminal_count) parts.push(`${m.vav_terminal_count} VAV`);
    if ($("hdr-meta")) $("hdr-meta").textContent = parts.join(" · ");
    const cap = $("vav-caption");
    if (cap && m.vav_terminal_count) {
      const n = collectVavFromTree(state.equipment_tree, [], new Set()).length;
      cap.textContent = `${m.vav_terminal_count} VAV terminals · ${n} zone surrogates in replay`;
    }
  }

  function renderVavGrid(pts) {
    const grid = $("vav-grid");
    grid.innerHTML = "";
    const seen = new Set();
    const zones = [];
    collectVavFromTree(state.equipment_tree, zones, seen);
    const design = (state.fan_curve && state.fan_curve.design) || {};
    const designFlow = design.design_flow_m3s || 0.45;
    zones.forEach(({ label, zone: zn }) => {
      const tile = document.createElement("div");
      const zt = pts["zone:" + zn] ?? pts["zone_air_temperature@" + zn] ?? pts.zone_air_temperature;
      const flow = pts["discharge_air_volume_flow_rate@" + zn] ?? pts["vav_flow:" + zn] ?? pts.discharge_air_volume_flow_rate ?? 0;
      const pct = Math.min(100, (flow / designFlow) * 100);
      let cls = "vav-tile";
      if (zt > 24.5) cls += " warn";
      if ((state.faults_active || []).includes("vav_damper_stuck")) cls += " bad";
      tile.className = cls;
      tile.innerHTML = `<div>${label}</div><div class="val">${fmtTemp(zt)}</div><div class="mono">${fmtFlow(flow)}</div><div class="vav-bar"><i style="width:${pct.toFixed(0)}%"></i></div>`;
      grid.appendChild(tile);
    });
  }

  function curveScale(ctx, w, h, xs, ys, pad) {
    const xmin = Math.min(...xs);
    const xmax = Math.max(...xs);
    const ymin = Math.min(...ys);
    const ymax = Math.max(...ys);
    const sx = (x) => pad + ((x - xmin) / (xmax - xmin || 1)) * (w - 2 * pad);
    const sy = (y) => h - pad - ((y - ymin) / (ymax - ymin || 1)) * (h - 2 * pad);
    return { sx, sy };
  }

  function drawFanCurve() {
    const canvas = $("chart-fan");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const fan = state.fan_curve || {};
    const pts = fan.flow_vs_pressure || [];
    const sys = fan.system_curve || [];
    const w = canvas.width;
    const h = canvas.height;
    const pad = 22;
    ctx.clearRect(0, 0, w, h);
    const src = $("fan-curve-src");
    if (src) src.textContent = fan.provenance || fan.source || "";
    if (!pts.length) return;
    const allX = pts.map((p) => p.flow_m3s).concat(sys.map((p) => p.flow_m3s));
    const allY = pts.map((p) => p.pressure_pa).concat(sys.map((p) => p.pressure_pa));
    const { sx, sy } = curveScale(ctx, w, h, allX, allY, pad);
    if (sys.length) {
      ctx.strokeStyle = "#64748b";
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      sys.forEach((p, i) => {
        const x = sx(p.flow_m3s);
        const y = sy(p.pressure_pa);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.strokeStyle = "#38bdf8";
    ctx.beginPath();
    pts.forEach((p, i) => {
      const x = sx(p.flow_m3s);
      const y = sy(p.pressure_pa);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    const fop = state.fan_operating_point || {};
    const flow = fop.flow_m3s ?? state.points.discharge_air_volume_flow_rate ?? 0;
    const press = fop.pressure_pa ?? state.points.discharge_air_static_pressure ?? 0;
    ctx.fillStyle = "#fbbf24";
    ctx.beginPath();
    ctx.arc(sx(flow), sy(press), 5, 0, Math.PI * 2);
    ctx.fill();
  }

  function drawPumpCurve() {
    const canvas = $("chart-pump");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const pump = state.pump_curve || {};
    const pts = pump.flow_vs_head || [];
    const sys = pump.system_curve || [];
    const w = canvas.width;
    const h = canvas.height;
    const pad = 22;
    ctx.clearRect(0, 0, w, h);
    const src = $("pump-curve-src");
    if (src) src.textContent = pump.provenance || "EnergyPlus default (autosized placeholder)";
    if (!pts.length) return;
    const allX = pts.map((p) => p.flow_m3s).concat(sys.map((p) => p.flow_m3s));
    const allY = pts.map((p) => p.head_pa).concat(sys.map((p) => p.head_pa));
    const { sx, sy } = curveScale(ctx, w, h, allX, allY, pad);
    if (sys.length) {
      ctx.strokeStyle = "#64748b";
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      sys.forEach((p, i) => {
        const x = sx(p.flow_m3s);
        const y = sy(p.head_pa);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
      ctx.setLineDash([]);
    }
    ctx.strokeStyle = "#f472b6";
    ctx.beginPath();
    pts.forEach((p, i) => {
      const x = sx(p.flow_m3s);
      const y = sy(p.head_pa);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    const pop = state.pump_operating_point || {};
    const flow = pop.flow_m3s ?? (state.points.hw_loop_flow_m3s || 0);
    const designHead = (pump.design && pump.design.design_head_pa) || 0;
    const head = pop.head_pa ?? designHead * (pop.pump_command || 0.5) ** 2;
    if (head > 0) {
      ctx.fillStyle = "#fbbf24";
      ctx.beginPath();
      ctx.arc(sx(flow), sy(head), 5, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function drawTrends() {
    const canvas = $("chart-trends");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    const lanes = [
      { key: "dat", color: "#fbbf24" },
      { key: "sap", color: "#38bdf8" },
      { key: "flow", color: "#2dd4bf" },
      { key: "zone", color: "#4ade80" },
    ];
    lanes.forEach((lane, li) => {
      const data = history[lane.key];
      if (!data.length) return;
      const y0 = (h / 4) * li + 8;
      const y1 = y0 + h / 4 - 16;
      const min = Math.min(...data);
      const max = Math.max(...data);
      ctx.strokeStyle = lane.color;
      ctx.beginPath();
      data.forEach((v, i) => {
        const x = 20 + (i / (data.length - 1 || 1)) * (w - 40);
        const y = y1 - ((v - min) / (max - min || 1)) * (y1 - y0);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
    });
  }

  function renderAlarms(tableId) {
    const tbody = $(tableId).querySelector("tbody");
    if (!tbody) return;
    tbody.innerHTML = "";
    (state.alarms || []).forEach((a) => {
      const tr = document.createElement("tr");
      const status = a.active ? "ACTIVE" : "CLR";
      if (tableId === "hmi-alarms") {
        tr.innerHTML = `<td>${a.id}</td><td>${a.title}</td><td></td><td></td>`;
        const ack = tr.children[2];
        const rst = tr.children[3];
        const b1 = document.createElement("button");
        b1.textContent = "Ack";
        b1.onclick = () => api("/api/sim/alarm/ack", { method: "POST", body: JSON.stringify({ alarm_id: a.id }) }).then(refresh);
        const b2 = document.createElement("button");
        b2.textContent = "Rst";
        b2.onclick = () => api("/api/sim/alarm/reset", { method: "POST", body: JSON.stringify({ alarm_id: a.id }) }).then(refresh);
        ack.appendChild(b1);
        rst.appendChild(b2);
      } else {
        tr.innerHTML = `<td>${a.id}</td><td>${a.title}</td><td>${status}</td><td></td>`;
        const b1 = document.createElement("button");
        b1.textContent = "Ack";
        b1.onclick = () => api("/api/sim/alarm/ack", { method: "POST", body: JSON.stringify({ alarm_id: a.id }) }).then(refresh);
        tr.children[3].appendChild(b1);
      }
      tbody.appendChild(tr);
    });
  }

  function renderFaults() {
    const grid = $("fault-grid");
    if (!grid) return;
    if (!state) return;
    grid.innerHTML = "";
    const cat = state.fault_catalog || {};
    Object.entries(cat).forEach(([id, meta]) => {
      const btn = document.createElement("button");
      btn.className = "fault-btn" + ((state.faults_active || []).includes(id) ? " on" : "");
      btn.textContent = meta.title || id;
      btn.onclick = async () => {
        const active = !(state.faults_active || []).includes(id);
        await api("/api/sim/fault", { method: "POST", body: JSON.stringify({ fault_id: id, active }) });
        await refresh();
      };
      grid.appendChild(btn);
    });
  }

  function renderHmi(pts) {
    const box = $("hmi-readouts");
    box.innerHTML = [
      ["DAT", fmtTemp(pts.discharge_air_temperature)],
      ["SAT SP", fmtTemp(pts.discharge_air_temperature_setpoint)],
      ["SAP", fmtPress(pts.discharge_air_static_pressure)],
      ["Fan", (((pts.supply_fan_command||0)*100 || 0).toFixed(1)) + "%"],
      ["Supply flow", fmtFlow(pts.discharge_air_volume_flow_rate)],
      ["OA flow", fmtFlow(pts.outdoor_air_intake_damper_position)],
    ]
      .map(([k, v]) => `<div><span class="sim-tag">${k}</span> <span class="hmi-val">${v}</span></div>`)
      .join("");
  }

  function render() {
    if (!state) return;
    try {
      const pts = state.points || {};
      renderSiteHeader();
      renderPills();
      renderAlarmBanner();
      renderPid(pts);
      renderVavGrid(pts);
      drawFanCurve();
      drawPumpCurve();
      drawTrends();
      renderAlarms("alarm-console");
      const hmiAlarms = $("hmi-alarms");
      if (hmiAlarms) renderAlarms("hmi-alarms");
      renderFaults();
      const hmi = $("hmi-readouts");
      if (hmi) renderHmi(pts);
      const perf = $("perf-json");
      if (perf) {
        perf.textContent = JSON.stringify(
          { idx: state.idx, speed: state.speed, faults: state.faults_active, alarm_count: (state.alarms || []).length },
          null,
          2
        );
      }
      const root = $("tree-root");
      if (root && state.equipment_tree) {
        root.innerHTML = "";
        renderTree(state.equipment_tree, root);
      }
      const live = pts.outdoor_air_intake_temperature != null && pts.discharge_air_temperature != null;
      document.body.dataset.simLive = live ? "1" : "0";
    } catch (e) {
      window.VIBE26_RENDER_ERROR = (e && e.stack) || String(e);
      throw e;
    }
  }

  async function loadCommissioning() {
    const data = await api("/api/commissioning");
    const el = $("commissioning-list");
    el.innerHTML = "";
    (data.checks || []).forEach((c) => {
      const row = document.createElement("div");
      row.className = "check-row";
      row.innerHTML = `<span>${c.id} ${c.item}</span><span class="pill ${c.passed ? "ok" : "bad"}">${c.passed ? "PASS" : "FAIL"}</span>`;
      el.appendChild(row);
    });
  }

  async function loadMissions() {
    const data = await api("/api/missions");
    const el = $("mission-list");
    el.innerHTML = "";
    (data.results || []).forEach((m) => {
      const row = document.createElement("div");
      row.className = "mission-row";
      row.innerHTML = `<span>${m.mission_id} ${m.title}</span><span class="pill ${m.passed ? "ok" : "bad"}">${m.summary}</span>`;
      el.appendChild(row);
    });
  }

  function runHookHarness() {
    const pts = state.points || {};
    const perms = state.permissives || {};
    const ctx = {
      read(role) {
        return pts[role];
      },
      permissive(name) {
        return !!perms[name];
      },
      write(role, value) {
        return api("/api/sim/write", { method: "POST", body: JSON.stringify({ key: role, value }) });
      },
    };
    const lines = [];
    (window.VIBE26_HOOKS || []).forEach((hook) => {
      try {
        const res = hook.run(ctx);
        lines.push(`${res.passed ? "PASS" : "FAIL"} ${hook.id}: ${res.detail}`);
      } catch (e) {
        lines.push(`FAIL ${hook.id}: ${e.message}`);
      }
    });
    $("hook-console").textContent = lines.join("\n");
  }

  function formatFunctional(ev) {
    if (!ev) return "No result.";
    const rows = [];
    ["recirc", "max_cool"].forEach((key) => {
      const block = ev[key];
      if (!block) return;
      rows.push(`${block.passed ? "PASS" : "FAIL"} ${block.test_id}: ${block.summary}`);
      (block.hooks || []).forEach((h) => rows.push(`  ${h.passed ? "PASS" : "FAIL"} ${h.hook_id}: ${h.detail}`));
      if (block.skipped && block.skipped.length) rows.push(`  skipped: ${block.skipped.join(", ")}`);
      const fop = block.fan_operating_point;
      if (fop) rows.push(`  fan OP: ${fop.flow_m3s?.toFixed(3)} m³/s @ ${fop.pressure_pa?.toFixed(0)} Pa`);
    });
    if (ev.passed != null) rows.unshift(`Suite: ${ev.passed ? "PASS" : "FAIL"}`);
    return rows.join("\n");
  }

  async function runFunctional(path) {
    const ev = await api(path, { method: "POST" });
    await refresh();
    $("hook-console").textContent = formatFunctional(ev);
  }

  function bindUi() {
    document.querySelectorAll(".tab").forEach((tab) => {
      tab.onclick = () => {
        document.querySelectorAll(".tab").forEach((t) => t.classList.remove("active"));
        document.querySelectorAll(".tab-pane").forEach((p) => p.classList.remove("active"));
        tab.classList.add("active");
        $("pane-" + tab.dataset.tab).classList.add("active");
        if (tab.dataset.tab === "commissioning") loadCommissioning();
        if (tab.dataset.tab === "missions") loadMissions();
      };
    });

    $("ctl-mode").onchange = () => control({ mode: $("ctl-mode").value });
    if ($("ctl-lab")) $("ctl-lab").onchange = () => control({ lab_mode: $("ctl-lab").value });
    if ($("ctl-role")) $("ctl-role").onchange = () => control({ role: $("ctl-role").value });
    $("ctl-units").onchange = () => control({ units: $("ctl-units").value }).then(render);
    $("ctl-speed").oninput = () => {
      $("speed-label").textContent = $("ctl-speed").value + "×";
      control({ speed: parseFloat($("ctl-speed").value), paused: false });
    };
    $("btn-pause").onclick = () => control({ paused: true, speed: 0 });
    $("btn-1x").onclick = () => control({ paused: false, speed: 1 });
    $("btn-10x").onclick = () => control({ paused: false, speed: 10 });
    if ($("btn-60x")) $("btn-60x").onclick = () => control({ paused: false, speed: 60 });
    $("btn-step").onclick = () => control({ mode: "step", paused: false }).then(() => api("/api/sim/tick", { method: "POST" })).then(refresh);
    if ($("btn-jump")) $("btn-jump").onclick = () => control({ idx: (state.idx || 0) + 6 }).then(refresh);
    if ($("btn-undo")) $("btn-undo").onclick = () => api("/api/sim/undo", { method: "POST" }).then(refresh);
    if ($("btn-export-log")) $("btn-export-log").onclick = async () => {
      const log = await api("/api/sim/session-log");
      const blob = new Blob([JSON.stringify(log, null, 2)], { type: "application/json" });
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = "vibe26_session_log.json";
      a.click();
    };
    $("btn-run-missions").onclick = loadMissions;
    $("btn-run-hooks").onclick = runHookHarness;
    const btnRecirc = $("btn-run-recirc");
    const btnMax = $("btn-run-max-cool");
    const btnFull = $("btn-run-functional");
    if (btnRecirc) btnRecirc.onclick = () => runFunctional("/api/functional/recirc");
    if (btnMax) btnMax.onclick = () => runFunctional("/api/functional/max-cool");
    if (btnFull) btnFull.onclick = () => runFunctional("/api/functional/run");

    document.querySelectorAll(".hotspot").forEach((g) => {
      g.onclick = () => {
        const id = g.dataset.id;
        const pts = state.points || {};
        const fanPct = ((pts.supply_fan_command || 0) * 100).toFixed(0);
        $("detail-panel").innerHTML = `<strong>${id}</strong><br/>OAT ${fmtTemp(pts.outdoor_air_intake_temperature)}<br/>MAT ${fmtTemp(pts.mixed_air_temperature)}<br/>Fan ${fanPct}%`;
      };
    });
  }

  async function waitUntilLive(maxMs) {
    const end = Date.now() + maxMs;
    while (Date.now() < end) {
      await refresh();
      const pts = state.points || {};
      if (pts.outdoor_air_intake_temperature != null && pts.discharge_air_temperature != null) return true;
      await api("/api/sim/tick?steps=8", { method: "POST" }).catch(() => {});
      await new Promise((r) => setTimeout(r, 400));
    }
    return false;
  }

  async function boot() {
    bindUi();
    const tab = new URLSearchParams(location.search).get("tab");
    await control({ paused: false, speed: 2, mode: "auto" });
    await refresh();
  }

  window.vibe26Refresh = refresh;
  window.vibe26Boot = async () => {
    await boot();
    const tab = new URLSearchParams(location.search).get("tab");
    if (tab) document.querySelector(`.tab[data-tab="${tab}"]`)?.click();
    poll = setInterval(refresh, 800);
    await refresh();
    window.VIBE26_READY = true;
  };

  vibe26Boot().catch((e) => {
    console.error("vibe26 boot failed", e);
    window.VIBE26_BOOT_ERROR = String(e);
  });
})();