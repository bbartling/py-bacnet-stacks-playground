/* global window, document */
(() => {
  "use strict";

  const C = window.VibeSimCommon;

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
    ctx.strokeStyle = "#334155";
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
    ctx.save();
    ctx.translate(Math.max(14, pad.left * 0.42), (y1 + y0) / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.fillText(yLabel, 0, 0);
    ctx.restore();
    niceTicks(xmin, xmax, 5).ticks.forEach((v) => {
      const x = sx(v);
      ctx.fillStyle = "#64748b";
      ctx.textAlign = "center";
      ctx.fillText(flowAxis.formatTick(v), x, y0 + 12);
    });
    const fmtY = (y) => (yKey === "head_pa" && y >= 10000 ? (y / 1000).toFixed(0) + " kPa" : y >= 1000 ? (y / 1000).toFixed(1) + " kPa" : y.toFixed(0) + " Pa");
    niceTicks(ymin, ymax, 4).ticks.forEach((v) => {
      ctx.textAlign = "right";
      ctx.fillStyle = "#64748b";
      ctx.fillText(fmtY(v), x0 - 8, sy(v) + 3);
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
    const ctx = canvas.getContext("2d");
    const w = canvas.width;
    const h = canvas.height;
    const pad = { left: kind === "fan" ? 62 : 68, right: 18, top: 12, bottom: 46 };
    ctx.clearRect(0, 0, w, h);
    const curve = kind === "fan" ? state.fan_curve : state.pump_curve;
    const op = kind === "fan" ? state.fan_operating_point : state.pump_operating_point;
    if (!curve) return;
    const pts = curve.flow_vs_pressure || curve.flow_vs_head || [];
    const sys = curve.system_curve || [];
    const yKey = kind === "fan" ? "pressure_pa" : "head_pa";
    const speed = kind === "fan" ? Number(op?.supply_fan_command ?? state.points?.supply_fan_command ?? 0.7) : Number(op?.pump_command ?? state.points?.pump_command ?? 0.5);
    const atSpeed = affinity(pts, speed, yKey);
    const allX = pts.concat(sys, atSpeed).map((p) => p.flow_m3s);
    const allY = pts.concat(sys, atSpeed).map((p) => p[yKey]);
    const scale = curveScale(w, h, allX, allY, pad);
    drawAxes(ctx, w, h, pad, scale, yKey, kind === "fan" ? "ΔP (Pa)" : "Head (Pa)", kind === "fan" ? fanFlowAxis() : pumpFlowAxis());
    strokeCurve(ctx, scale, sys, yKey, "#64748b", 1.5, [5, 4]);
    strokeCurve(ctx, scale, pts, yKey, "rgba(56,189,248,0.35)", 1.25);
    strokeCurve(ctx, scale, atSpeed, yKey, kind === "fan" ? "#38bdf8" : "#f472b6", 2.5);
    if (op?.flow_m3s != null && op[yKey] != null) {
      ctx.fillStyle = "#fbbf24";
      ctx.beginPath();
      ctx.arc(scale.sx(op.flow_m3s), scale.sy(op[yKey]), 6, 0, Math.PI * 2);
      ctx.fill();
    }
  }

  window.VibeCurves = { drawCurve };
})();