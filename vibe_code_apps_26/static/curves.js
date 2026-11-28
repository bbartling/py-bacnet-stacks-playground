/* global window, document */
(() => {
  "use strict";

  const C = window.VibeSimCommon;
  const opTrails = new WeakMap();

  function setupCanvas(canvas, cssH) {
    const wrap = canvas.parentElement;
    const w = wrap ? Math.max(1, canvas.closest(".control-room") ? wrap.clientWidth - 28 : wrap.clientWidth - 8) : 520;
    const h = cssH || 420;
    const dpr = window.devicePixelRatio || 1;
    canvas.style.width = w + "px";
    canvas.style.height = h + "px";
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    return { ctx, w, h };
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
    return out;
  }

  function fanFlowAxis() {
    const imperial = C.unitMode() === "imperial";
    return {
      title: imperial ? "Flow (cfm)" : "Flow (m³/s)",
      formatTick(m3s) {
        return imperial ? (m3s * 2118.88).toFixed(0) : m3s.toFixed(1);
      },
    };
  }

  function pumpFlowAxis() {
    const imperial = C.unitMode() === "imperial";
    return {
      title: imperial ? "Flow (gpm)" : "Flow (L/s)",
      formatTick(m3s) {
        return imperial ? (m3s * 15850.323).toFixed(1) : (m3s * 1000).toFixed(1);
      },
    };
  }

  function drawAxes(ctx, w, h, pad, scale, yKey, yLabel, flowAxis) {
    const { sx, sy, xmin, xmax, ymin, ymax } = scale;
    ctx.strokeStyle = "#475569";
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
    ctx.fillStyle = "#cbd5e1";
    ctx.font = "12px ui-sans-serif, system-ui";
    ctx.textAlign = "center";
    ctx.fillText(flowAxis.title, x0 + (x1 - x0) / 2, y0 + 42);
    ctx.save();
    ctx.translate(Math.max(18, pad.left * 0.38), (y1 + y0) / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.fillText(yLabel, 0, 0);
    ctx.restore();
    niceTicks(xmin, xmax, 6).forEach((v) => {
      const x = sx(v);
      ctx.strokeStyle = "#1e293b";
      ctx.beginPath();
      ctx.moveTo(x, y0);
      ctx.lineTo(x, y0 + 5);
      ctx.stroke();
      ctx.fillStyle = "#94a3b8";
      ctx.textAlign = "center";
      ctx.font = "11px ui-sans-serif";
      ctx.fillText(flowAxis.formatTick(v), x, y0 + 16);
    });
    const fmtY = (y) => {
      if (C.unitMode() === "imperial") {
        return yKey === "head_pa" ? (y / 6894.757).toFixed(1) + " psi"
          : (y * 0.00401463).toFixed(1) + " in";
      }
      if (yKey === "head_pa") return (y / 1000).toFixed(y >= 50_000 ? 0 : 1) + " kPa";
      if (y >= 1000) return (y / 1000).toFixed(1) + " kPa";
      return y.toFixed(0) + " Pa";
    };
    niceTicks(ymin, ymax, 5).forEach((v) => {
      const y = sy(v);
      ctx.strokeStyle = "#1e293b";
      ctx.beginPath();
      ctx.moveTo(x0 - 5, y);
      ctx.lineTo(x0, y);
      ctx.stroke();
      ctx.fillStyle = "#94a3b8";
      ctx.textAlign = "right";
      ctx.font = "11px ui-sans-serif";
      ctx.fillText(fmtY(v), x0 - 8, y + 4);
    });
  }

  function affinity(curve, speed, yKey) {
    const n = Math.max(0.15, Math.min(1.05, speed));
    return curve.map((p) => ({ flow_m3s: p.flow_m3s * n, [yKey]: p[yKey] * n * n }));
  }

  function strokeCurve(ctx, scale, series, yKey, color, width, dash) {
    if (!series.length) return;
    ctx.strokeStyle = color;
    ctx.lineWidth = width || 2;
    ctx.setLineDash(dash || []);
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

  function drawCurve(canvas, state, kind) {
    if (!canvas || !state) return;
    const { ctx, w, h } = setupCanvas(canvas, canvas.closest(".control-room") ? 240 : 420);
    const pad = { left: kind === "fan" ? 68 : 72, right: 22, top: 16, bottom: 52 };
    ctx.clearRect(0, 0, w, h);
    const curve = kind === "fan" ? state.fan_curve : state.pump_curve;
    const op = kind === "fan" ? state.fan_operating_point : state.pump_operating_point;
    if (!curve) return;
    const pts = curve.flow_vs_pressure || curve.flow_vs_head || [];
    const sys = curve.system_curve || [];
    const yKey = kind === "fan" ? "pressure_pa" : "head_pa";
    const cmdRaw = kind === "fan" ? Number(op?.supply_fan_command ?? state.points?.supply_fan_command ?? 0.7) : Number(op?.pump_command ?? state.points?.pump_command ?? 0.5);
    const speed = cmdRaw <= 1.05 ? cmdRaw : cmdRaw / 100;
    const atSpeed = affinity(pts, speed, yKey);
    const families = curve.vfd_speed_curves || [];
    const familyPts = families.flatMap((f) => f.flow_vs_pressure || f.flow_vs_head || []);
    const allPts = pts.concat(sys, atSpeed, familyPts);
    if (!allPts.length) return;
    if (Number.isFinite(op?.flow_m3s) && Number.isFinite(op?.[yKey])) allPts.push(op);
    const allX = allPts.map((p) => p.flow_m3s);
    const allY = allPts.map((p) => p[yKey]);
    const scale = curveScale(w, h, allX, allY, pad);
    ctx.fillStyle = "#0a0f16";
    ctx.fillRect(0, 0, w, h);
    const yTitle = kind === "fan" ? "Pressure rise" : "Pump head";
    drawAxes(ctx, w, h, pad, scale, yKey, yTitle, kind === "fan" ? fanFlowAxis() : pumpFlowAxis());
    families.forEach((fam) => {
      const sr = fam.speed_ratio || 1;
      if (Math.abs(sr - speed) < 0.04) return;
      strokeCurve(ctx, scale, fam.flow_vs_pressure || fam.flow_vs_head || [], yKey, "rgba(56,189,248,0.22)", 1.2, [3, 4]);
    });
    strokeCurve(ctx, scale, sys, yKey, "#64748b", 2, [6, 4]);
    strokeCurve(ctx, scale, pts, yKey, "rgba(56,189,248,0.4)", 1.5);
    strokeCurve(ctx, scale, atSpeed, yKey, kind === "fan" ? "#38bdf8" : "#f472b6", 3);
    if (op?.flow_m3s != null && op[yKey] != null) {
      const ox = scale.sx(op.flow_m3s);
      const oy = scale.sy(op[yKey]);
      const opTrail = opTrails.get(canvas) || [];
      opTrails.set(canvas, opTrail);
      const last = opTrail.at(-1);
      if (last?.flow !== op.flow_m3s || last?.pressure !== op[yKey]) {
        opTrail.push({ flow: op.flow_m3s, pressure: op[yKey] });
      }
      while (opTrail.length > 24) opTrail.shift();
      opTrail.forEach((p, i) => {
        ctx.fillStyle = `rgba(251, 191, 36, ${0.15 + (i / opTrail.length) * 0.5})`;
        ctx.beginPath();
        ctx.arc(scale.sx(p.flow), scale.sy(p.pressure), 3 + i * 0.15, 0, Math.PI * 2);
        ctx.fill();
      });
      ctx.shadowBlur = 16;
      ctx.shadowColor = "#fbbf24";
      ctx.fillStyle = "#fbbf24";
      ctx.beginPath();
      ctx.arc(ox, oy, 8, 0, Math.PI * 2);
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.strokeStyle = "#0f172a";
      ctx.lineWidth = 1;
      ctx.stroke();
    }
  }

  window.VibeCurves = { drawCurve, setupCanvas };
})();