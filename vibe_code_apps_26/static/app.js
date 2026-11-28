(() => {
  "use strict";

  let bundle = null;
  let idx = 0;
  let timer = null;
  let imperial = false;

  const $ = (id) => document.getElementById(id);

  function roleSeries(role) {
    const s = (bundle.timeseries.series || []).find((x) => x.role === role);
    return s ? s.values : [];
  }

  function valAt(role, i) {
    const v = roleSeries(role);
    return v.length ? v[i % v.length] : null;
  }

  function fmtTemp(c) {
    if (c == null) return "—";
    if (imperial) return (c * 9 / 5 + 32).toFixed(1) + " °F";
    return c.toFixed(1) + " °C";
  }

  function fmtFlow(m3s) {
    if (m3s == null) return "—";
    if (imperial) return (m3s * 2118.88).toFixed(0) + " cfm";
    return m3s.toFixed(3) + " m³/s";
  }

  function fmtPress(pa) {
    if (pa == null) return "—";
    if (imperial) return (pa * 0.00401463).toFixed(2) + " in w.g.";
    return pa.toFixed(0) + " Pa";
  }

  function renderTree(node, ul) {
    const li = document.createElement("li");
    li.textContent = node.label + (node.type ? " · " + node.type : "");
    ul.appendChild(li);
    if (node.children && node.children.length) {
      const sub = document.createElement("ul");
      li.appendChild(sub);
      node.children.forEach((ch) => renderTree(ch, sub));
    }
  }

  function drawLineChart(canvas, pts, xKey, yKey, color, dot) {
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    ctx.clearRect(0, 0, w, h);
    if (!pts.length) return;
    const xs = pts.map((p) => p[xKey]);
    const ys = pts.map((p) => p[yKey]);
    const xmin = Math.min(...xs);
    const xmax = Math.max(...xs);
    const ymin = Math.min(...ys);
    const ymax = Math.max(...ys);
    const pad = 24;
    const sx = (x) => pad + ((x - xmin) / (xmax - xmin || 1)) * (w - 2 * pad);
    const sy = (y) => h - pad - ((y - ymin) / (ymax - ymin || 1)) * (h - 2 * pad);
    ctx.strokeStyle = "#2d3a4a";
    ctx.beginPath();
    ctx.moveTo(pad, h - pad);
    ctx.lineTo(w - pad, h - pad);
    ctx.stroke();
    ctx.strokeStyle = color;
    ctx.lineWidth = 2;
    ctx.beginPath();
    pts.forEach((p, i) => {
      const x = sx(p[xKey]);
      const y = sy(p[yKey]);
      if (i === 0) ctx.moveTo(x, y);
      else ctx.lineTo(x, y);
    });
    ctx.stroke();
    if (dot) {
      ctx.fillStyle = "#f59e0b";
      ctx.beginPath();
      ctx.arc(sx(dot[xKey]), sy(dot[yKey]), 5, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  function refreshLive() {
    const ts = bundle.timeseries.timestamps || [];
    $("sim-clock").textContent = ts[idx] || "t=" + idx;
    $("live-OA").textContent = fmtTemp(valAt("outdoor_air_temp", idx));
    $("live-DAT").textContent = "DAT " + fmtTemp(valAt("ahu_discharge_air_temp", idx));
    $("live-SAP").textContent = "SAP " + fmtPress(valAt("ahu_static_pressure", idx));
    $("live-FLOW").textContent = "Flow " + fmtFlow(valAt("ahu_supply_air_flow", idx));
    $("live-Z1").textContent = fmtTemp(valAt("zone_air_temp", idx));
    const fan = (bundle.curves.fans || [])[0];
    if (fan) {
      const flow = valAt("ahu_supply_air_flow", idx) || 0;
      const press = valAt("ahu_static_pressure", idx) || 0;
      drawLineChart($("chart-fan-p"), fan.flow_vs_pressure, "flow_m3s", "pressure_pa", "#2dd4bf", { flow_m3s: flow, pressure_pa: press });
      const pwr = flow ** 3 * ((fan.design && fan.design.design_power_w) || 4800) / ((fan.design && fan.design.design_flow_m3s) || 2.55) ** 3;
      drawLineChart($("chart-fan-w"), fan.flow_vs_power, "flow_m3s", "power_w", "#2dd4bf", { flow_m3s: flow, power_w: pwr });
    }
  }

  async function loadBundle() {
    const r = await fetch("/api/bundle");
    bundle = await r.json();
    const root = $("equip-tree");
    const ul = document.createElement("ul");
    renderTree(bundle.equipment_tree, ul);
    root.appendChild(ul);
    refreshLive();
  }

  async function runFdd() {
    const r = await fetch("/api/fdd");
    const data = await r.json();
    const box = $("fdd-list");
    box.innerHTML = "";
    (data.results || []).forEach((row) => {
      const div = document.createElement("div");
      div.className = "fdd-item " + (row.passed ? "pass" : "fail");
      div.innerHTML = "<strong class=\"status\">" + (row.passed ? "PASS" : "FAIL") + "</strong> " + row.title + "<br/><span>" + row.summary + "</span>";
      box.appendChild(div);
    });
  }

  $("btn-play").onclick = () => {
    if (timer) return;
    timer = setInterval(() => {
      idx = (idx + 1) % 168;
      refreshLive();
    }, 400);
  };
  $("btn-pause").onclick = () => {
    clearInterval(timer);
    timer = null;
  };
  $("unit-toggle").onchange = (e) => {
    imperial = e.target.checked;
    refreshLive();
  };
  $("btn-fdd").onclick = () => runFdd();
  loadBundle().catch(console.error);
})();