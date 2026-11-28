/* global window */
(() => {
  "use strict";

  function drawTrends(canvas, series) {
    if (!canvas || !Array.isArray(series)) return;
    const wrap = canvas.parentElement;
    const w = Math.max(320, (wrap && wrap.clientWidth - 8) || canvas.clientWidth || 900);
    const h = 140;
    const dpr = window.devicePixelRatio || 1;
    canvas.style.width = w + "px";
    canvas.style.height = h + "px";
    canvas.width = Math.floor(w * dpr);
    canvas.height = Math.floor(h * dpr);
    const ctx = canvas.getContext("2d");
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    ctx.fillStyle = "#0a0f16";
    ctx.fillRect(0, 0, w, h);
    const lanes = series.filter((lane) => lane.values && lane.values.length >= 1);
    if (!lanes.length) return;
    const pad = { l: 48, r: 14, t: 10, b: 24 };
    const laneH = (h - pad.t - pad.b) / lanes.length;
    lanes.forEach((lane, li) => {
      const vals = lane.values;
      const ymin = Math.min(...vals);
      const ymax = Math.max(...vals);
      const span = ymax - ymin || 1;
      const yTop = pad.t + li * laneH + 6;
      const yBot = pad.t + (li + 1) * laneH - 6;
      ctx.strokeStyle = "rgba(148, 163, 184, 0.2)";
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(pad.l, yBot);
      ctx.lineTo(w - pad.r, yBot);
      ctx.stroke();
      ctx.strokeStyle = lane.color || "#38bdf8";
      ctx.lineWidth = 1.8;
      ctx.beginPath();
      vals.forEach((v, i) => {
        const x = pad.l + (vals.length === 1 ? 0.5 : i / (vals.length - 1)) * (w - pad.l - pad.r);
        const y = yBot - ((v - ymin) / span) * (yBot - yTop);
        if (i === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
      const last = vals[vals.length - 1];
      ctx.fillStyle = lane.color || "#38bdf8";
      ctx.beginPath();
      ctx.arc(w - pad.r - 2, yBot - ((last - ymin) / span) * (yBot - yTop), 3.5, 0, Math.PI * 2);
      ctx.fill();
      ctx.font = "11px ui-monospace, monospace";
      ctx.fillText(`${lane.label}: ${Number(last).toFixed(1)}`, pad.l, yTop + 2);
    });
  }

  window.VibeTrends = { drawTrends };
})();