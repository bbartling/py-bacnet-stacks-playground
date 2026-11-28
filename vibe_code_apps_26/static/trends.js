/* global window */
(() => {
  "use strict";

  function drawTrends(canvas, series, meta) {
    if (!canvas || !Array.isArray(series)) return;
    const wrap = canvas.parentElement;
    const w = Math.max(360, (wrap && wrap.clientWidth - 12) || canvas.clientWidth || 900);
    const h = meta?.height || 200;
    const dpr = window.devicePixelRatio || 1;
    canvas.style.width = w + "px";
    canvas.style.height = h + "px";
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#0a0f16";
    ctx.fillRect(0, 0, w, h);

    const maxMin = meta?.maxMinutes ?? 10;
    const interval = meta?.intervalMinutes ?? 1;
    const spanIdx = Math.max(1, Math.ceil(maxMin / interval));
    const currentIdx = meta?.currentIdx ?? 0;
    const lanes = series.filter((lane) => lane.samples && lane.samples.length >= 1);
    if (!lanes.length) return;

    const pad = { l: 52, r: 16, t: 14, b: 34 };
    const plotW = w - pad.l - pad.r;
    const plotH = h - pad.t - pad.b;
    const laneH = plotH / lanes.length;

    const xForIdx = (idx) => {
      const age = (currentIdx - idx) / spanIdx;
      return pad.l + (1 - Math.max(0, Math.min(1, age))) * plotW;
    };

    ctx.strokeStyle = "rgba(51, 65, 85, 0.55)";
    ctx.lineWidth = 1;
    for (let g = 0; g <= 4; g++) {
      const gx = pad.l + (g / 4) * plotW;
      ctx.beginPath();
      ctx.moveTo(gx, pad.t);
      ctx.lineTo(gx, h - pad.b);
      ctx.stroke();
      const minAgo = Math.round((1 - g / 4) * maxMin);
      ctx.fillStyle = "#64748b";
      ctx.font = "10px ui-monospace, monospace";
      ctx.textAlign = "center";
      ctx.fillText(minAgo === 0 ? "now" : `−${minAgo}m`, gx, h - 10);
    }

    lanes.forEach((lane, li) => {
      const samples = lane.samples;
      const vals = samples.map((s) => s.v);
      const ymin = Math.min(...vals);
      const ymax = Math.max(...vals);
      const span = ymax - ymin || 1;
      const yTop = pad.t + li * laneH + 8;
      const yBot = pad.t + (li + 1) * laneH - 10;

      ctx.strokeStyle = "rgba(71, 85, 105, 0.35)";
      ctx.beginPath();
      ctx.moveTo(pad.l, yBot);
      ctx.lineTo(w - pad.r, yBot);
      ctx.stroke();

      for (let t = 0; t <= 2; t++) {
        const gv = ymin + (span * t) / 2;
        const gy = yBot - ((gv - ymin) / span) * (yBot - yTop);
        ctx.strokeStyle = "rgba(30, 41, 59, 0.6)";
        ctx.beginPath();
        ctx.moveTo(pad.l, gy);
        ctx.lineTo(w - pad.r, gy);
        ctx.stroke();
      }

      ctx.strokeStyle = lane.color || "#38bdf8";
      ctx.lineWidth = 2;
      ctx.beginPath();
      samples.forEach((s, i) => {
        const x = xForIdx(s.idx);
        const y = yBot - ((s.v - ymin) / span) * (yBot - yTop);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();

      const last = samples[samples.length - 1];
      const lx = xForIdx(last.idx);
      const ly = yBot - ((last.v - ymin) / span) * (yBot - yTop);
      ctx.fillStyle = lane.color || "#38bdf8";
      ctx.beginPath();
      ctx.arc(lx, ly, 3.5, 0, Math.PI * 2);
      ctx.fill();

      const unit = lane.unit || "";
      ctx.font = "11px ui-monospace, monospace";
      ctx.fillStyle = lane.color || "#94a3b8";
      ctx.textAlign = "left";
      ctx.fillText(`${lane.label}  ${Number(last.v).toFixed(lane.decimals ?? 1)} ${unit}`.trim(), pad.l, yTop + 2);
    });
  }

  window.VibeTrends = { drawTrends };
})();