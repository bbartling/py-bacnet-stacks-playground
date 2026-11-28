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
      const key = node.uri || `${node.label}:${zn || ""}`;
      if (!seen.has(key)) {
        seen.add(key);
        out.push({ label: node.label, zone: zn, uri: node.uri });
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
      if (!zn) return;
      const tile = document.createElement("div");
      const zt = pts["zone:" + zn] ?? pts["zone_air_temperature@" + zn];
      const flow = pts["discharge_air_volume_flow_rate@" + zn] ?? pts["vav_flow:" + zn];
      const pct = flow == null ? 0 : Math.min(100, (flow / designFlow) * 100);
      let cls = "vav-tile";
      if (zt != null && zt > 24.5) cls += " warn";
      if ((state.faults_active || []).includes("vav_damper_stuck")) cls += " bad";
      tile.className = cls;
      const ztTxt = zt == null ? "—" : (zt.toFixed(2) + " °C");
      const flowTxt = flow == null ? "—" : (flow.toFixed(3) + " m³/s");
      tile.innerHTML = `<div>${label}</div><div class="val">${ztTxt}</div><div class="mono">${flowTxt}</div><div class="vav-bar"><i style="width:${flow == null ? 0 : pct.toFixed(0)}%"></i></div>`;
      grid.appendChild(tile);
    });
  }

  function curveScale(w, h, xs, ys, pad) {
    const xmin = Math.min(...xs);
    const xmax = Math.max(...xs);
    const ymin = Math.min(...ys);
    const ymax = Math.max(...ys);
    const sx = (x) => pad.left + ((x - xmin) / (xmax - xmin || 1)) * (w - pad.left - pad.right);
    const sy = (y) => h - pad.bottom - ((y - ymin) / (ymax - ymin || 1)) * (h - pad.top - pad.bottom);
    return { sx, sy, xmin, xmax, ymin, ymax };
  }

  function niceTicks(min, max, count) {
    const span = max - min || 1;
    const step = Math.pow(10, Math.floor(Math.log10(span / count)));
    const err = (span / count) / step;
    const mult = err >= 7.5 ? 10 : err >= 3.5 ? 5 : err >= 1.5 ? 2 : 1;
    const tick = step * mult;
    const start = Math.ceil(min / tick) * tick;
    const out = [];
    for (let v = start; v <= max + tick * 0.01; v += tick) out.push(v);
    return { ticks: out, tick };
  }

  function formatTickY(y, yKey) {
    if (yKey === "head_pa") return y >= 10000 ? (y / 1000).toFixed(0) + " kPa" : y.toFixed(0) + " Pa";
    if (y >= 1000) return (y / 1000).toFixed(1) + " kPa";
    return y.toFixed(0) + " Pa";
  }

  function curveUnitMode() {
    const el = $("ctl-units");
    return el ? el.value : "si";
  }

  function fanFlowAxis() {
    const imperial = curveUnitMode() === "imperial";
    return {
      title: imperial ? "Flow (cfm)" : "Flow (m³/s)",
      formatTick(m3s) {
        return imperial ? (m3s * 2118.88).toFixed(0) : m3s.toFixed(1);
      },
    };
  }

  function pumpFlowAxis() {
    const imperial = curveUnitMode() === "imperial";
    return {
      title: imperial ? "Flow (gpm)" : "Flow (L/s)",
      formatTick(m3s) {
        return imperial ? (m3s * 15850.323).toFixed(1) : (m3s * 1000).toFixed(1);
      },
    };
  }

  function drawCurveAxes(ctx, w, h, pad, scale, yKey, yLabel, flowAxis) {
    const { sx, sy, xmin, xmax, ymin, ymax } = scale;
    ctx.strokeStyle = "#334155";
    ctx.lineWidth = 1;
    const x0 = sx(xmin);
    const y0 = sy(ymin);
    const x1 = sx(xmax);
    const y1 = sy(ymax);
    ctx.beginPath();
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y0);
    ctx.lineTo(x1, y1);
    ctx.stroke();
    ctx.fillStyle = "#94a3b8";
    ctx.font = "10px ui-sans-serif, system-ui";
    ctx.textAlign = "center";
    ctx.fillText(flowAxis.title, x0 + (x1 - x0) / 2, y0 + 38);
    ctx.textAlign = "left";
    ctx.save();
    ctx.translate(Math.max(14, pad.left * 0.42), (y1 + y0) / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.textAlign = "center";
    ctx.fillText(yLabel, 0, 0);
    ctx.restore();
    ctx.textAlign = "left";
    const xt = niceTicks(xmin, xmax, 5);
    xt.ticks.forEach((v) => {
      const x = sx(v);
      ctx.strokeStyle = "#1e293b";
      ctx.beginPath();
      ctx.moveTo(x, y0);
      ctx.lineTo(x, y0 + 4);
      ctx.stroke();
      ctx.fillStyle = "#64748b";
      ctx.textAlign = "center";
      ctx.fillText(flowAxis.formatTick(v), x, y0 + 12);
    });
    const yt = niceTicks(ymin, ymax, 4);
    yt.ticks.forEach((v) => {
      const y = sy(v);
      ctx.strokeStyle = "#1e293b";
      ctx.beginPath();
      ctx.moveTo(x0 - 4, y);
      ctx.lineTo(x0, y);
      ctx.stroke();
      ctx.fillStyle = "#64748b";
      ctx.textAlign = "right";
      ctx.fillText(formatTickY(v, yKey), x0 - 8, y + 3);
    });
    ctx.textAlign = "left";
  }

  function strokeCurve(ctx, scale, series, yKey, style) {
    if (!series.length) return;
    ctx.strokeStyle = style.color;
    ctx.lineWidth = style.width || 1.5;
    ctx.setLineDash(style.dash || []);
    ctx.beginPath();
    series.forEach((p, i) => {
      const x = scale.sx(p.flow_m3s);
      const y = scale.sy(p[yKey]);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    ctx.setLineDash([]);
  }

  function setCurveLegend(el, items) {
    if (!el) return;
    el.innerHTML = items
      .map(
        (item) =>
          `<span><i class="curve-swatch" style="background:${item.color};${item.dash ? "opacity:.7" : ""}"></i>${item.label}</span>`
      )
      .join("");
  }

  function affinityScaleCurve(curve, speed, yKey) {
    const n = Math.max(0.15, Math.min(1.05, speed));
    return curve.map((p) => ({
      flow_m3s: p.flow_m3s * n,
      [yKey]: p[yKey] * n * n,
    }));
  }

  function drawFanCurve() {
    const canvas = $("chart-fan");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const fan = state.fan_curve || {};
    const pts = fan.flow_vs_pressure || [];
    const sys = fan.system_curve || [];
    const vfd = fan.vfd_speed_curves || [];
    const speed = Number(state.fan_operating_point?.speed_ratio ?? state.fan_operating_point?.supply_fan_command ?? state.points?.supply_fan_command ?? 1);
    const fanAtSpeed = affinityScaleCurve(pts, speed, "pressure_pa");
    const w = canvas.width;
    const h = canvas.height;
    const pad = { left: 62, right: 18, top: 10, bottom: 46 };
    ctx.clearRect(0, 0, w, h);
    const src = $("fan-curve-src");
    if (src) src.textContent = fan.provenance || fan.source || "EnergyPlus";
    if (!pts.length) return;
    const extra = vfd.flatMap((fam) => (fam.flow_vs_pressure || []).map((p) => p.pressure_pa));
    const allX = pts.map((p) => p.flow_m3s).concat(sys.map((p) => p.flow_m3s), fanAtSpeed.map((p) => p.flow_m3s));
    const allY = pts.map((p) => p.pressure_pa).concat(sys.map((p) => p.pressure_pa), extra, fanAtSpeed.map((p) => p.pressure_pa));
    const scale = curveScale(w, h, allX, allY, pad);
    drawCurveAxes(ctx, w, h, pad, scale, "pressure_pa", "ΔP (Pa)", fanFlowAxis());
    vfd.forEach((fam) => {
      const sr = fam.speed_ratio || 1;
      if (sr >= 0.99 || Math.abs(sr - speed) < 0.04) return;
      strokeCurve(ctx, scale, fam.flow_vs_pressure || [], "pressure_pa", {
        color: "rgba(56, 189, 248, 0.28)",
        width: 1,
        dash: [2, 3],
      });
    });
    strokeCurve(ctx, scale, sys, "pressure_pa", { color: "#64748b", width: 1.5, dash: [5, 4] });
    strokeCurve(ctx, scale, pts, "pressure_pa", { color: "rgba(56, 189, 248, 0.35)", width: 1.25 });
    strokeCurve(ctx, scale, fanAtSpeed, "pressure_pa", { color: "#38bdf8", width: 2.5 });
    const fop = state.fan_operating_point || {};
    const flow = fop.flow_m3s;
    const press = fop.pressure_pa;
    if (flow != null && press != null) {
      ctx.fillStyle = "#fbbf24";
      ctx.beginPath();
      ctx.arc(scale.sx(flow), scale.sy(press), 5, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#0f172a";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    const pct = Math.round(speed * 100);
    setCurveLegend($("fan-curve-legend"), [
      { label: `Fan @ ${pct}% VFD`, color: "#38bdf8" },
      { label: "Fan @ 100%", color: "rgba(56,189,248,0.5)" },
      { label: "System", color: "#64748b", dash: 1 },
      { label: "Operating point", color: "#fbbf24" },
    ]);
  }

  function drawPumpCurve() {
    const canvas = $("chart-pump");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const pump = state.pump_curve || {};
    const pts = pump.flow_vs_head || [];
    const sys = pump.system_curve || [];
    const speed = Number(state.pump_operating_point?.pump_command ?? state.points?.chilled_water_pump_command ?? state.points?.pump_command ?? 0.5);
    const pumpAtSpeed = affinityScaleCurve(pts, speed, "head_pa");
    const w = canvas.width;
    const h = canvas.height;
    const pad = { left: 68, right: 18, top: 10, bottom: 46 };
    ctx.clearRect(0, 0, w, h);
    const src = $("pump-curve-src");
    if (src) src.textContent = pump.provenance || "EnergyPlus default (autosized placeholder)";
    if (!pts.length) return;
    const allX = pts.map((p) => p.flow_m3s).concat(sys.map((p) => p.flow_m3s), pumpAtSpeed.map((p) => p.flow_m3s));
    const allY = pts.map((p) => p.head_pa).concat(sys.map((p) => p.head_pa), pumpAtSpeed.map((p) => p.head_pa));
    const scale = curveScale(w, h, allX, allY, pad);
    drawCurveAxes(ctx, w, h, pad, scale, "head_pa", "Head (Pa)", pumpFlowAxis());
    strokeCurve(ctx, scale, sys, "head_pa", { color: "#64748b", width: 1.5, dash: [5, 4] });
    strokeCurve(ctx, scale, pts, "head_pa", { color: "rgba(244, 114, 182, 0.4)", width: 1.25 });
    strokeCurve(ctx, scale, pumpAtSpeed, "head_pa", { color: "#f472b6", width: 2.5 });
    const pop = state.pump_operating_point || {};
    const flow = pop.flow_m3s;
    const head = pop.head_pa;
    if (flow != null && head != null && head > 0) {
      ctx.fillStyle = "#fbbf24";
      ctx.beginPath();
      ctx.arc(scale.sx(flow), scale.sy(head), 5, 0, Math.PI * 2);
      ctx.fill();
      ctx.strokeStyle = "#0f172a";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    const pct = Math.round(speed * 100);
    setCurveLegend($("pump-curve-legend"), [
      { label: `Pump @ ${pct}% speed`, color: "#f472b6" },
      { label: "Pump @ 100%", color: "rgba(244,114,182,0.5)" },
      { label: "System Hₛ+kQ²", color: "#64748b", dash: 1 },
      { label: "Operating point", color: "#fbbf24" },
    ]);
  }

  function drawTrends() {
    const canvas = $("chart-trends");
    if (!canvas) return;
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    const lanes = [
      { key: "dat", color: "#fbbf24", label: "DAT (°C)" },
      { key: "sap", color: "#38bdf8", label: "SAP (Pa)" },
      { key: "flow", color: "#2dd4bf", label: "Supply flow (m³/s)" },
      { key: "zone", color: "#4ade80", label: "Zone T (°C)" },
    ];
    const leg = $("trend-legend");
    if (leg) leg.textContent = lanes.map((l) => l.label).join(" · ");
    lanes.forEach((lane, li) => {
      const data = history[lane.key];
      if (!data.length) return;
      const y0 = (h / 4) * li + 10;
      const y1 = y0 + h / 4 - 18;
      const min = Math.min(...data);
      const max = Math.max(...data);
      ctx.fillStyle = lane.color;
      ctx.font = "10px ui-monospace, monospace";
      ctx.fillText(lane.label, 6, y0 + 10);
      ctx.fillStyle = "#64748b";
      ctx.fillText(`${min.toFixed(1)}–${max.toFixed(1)}`, 6, y1 + 10);
      ctx.strokeStyle = lane.color;
      ctx.beginPath();
      data.forEach((v, i) => {
        const x = 108 + (i / (data.length - 1 || 1)) * (w - 124);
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