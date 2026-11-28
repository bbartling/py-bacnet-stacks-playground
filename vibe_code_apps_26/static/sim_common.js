/* global window, document, fetch */
(() => {
  "use strict";

  function prefersReducedMotion() {
    return (
      document.documentElement.dataset.reducedMotion === "true" ||
      window.matchMedia("(prefers-reduced-motion: reduce)").matches
    );
  }

  function $(id) {
    return document.getElementById(id);
  }

  async function api(path, opts) {
    const r = await fetch(path, Object.assign({ headers: { "Content-Type": "application/json" } }, opts || {}));
    return r.json();
  }

  function unitMode() {
    const el = $("ctl-units");
    return el ? el.value : "si";
  }

  function fmtTemp(c) {
    if (c == null) return "—";
    const u = unitMode();
    const f = (c * 9) / 5 + 32;
    if (u === "imperial") return f.toFixed(1) + " °F";
    return c.toFixed(1) + " °C";
  }

  function fmtFlowM3s(v) {
    if (v == null) return "—";
    const u = unitMode();
    const cfm = v * 2118.88;
    if (u === "imperial") return cfm.toFixed(0) + " cfm";
    return v.toFixed(2) + " m³/s";
  }

  function fmtFlowLs(vM3s) {
    if (vM3s == null) return "—";
    const u = unitMode();
    if (u === "imperial") return (vM3s * 15850.323).toFixed(1) + " gpm";
    return (vM3s * 1000).toFixed(1) + " L/s";
  }

  function fmtPress(v) {
    if (v == null) return "—";
    const u = unitMode();
    const inwg = v * 0.00401463;
    if (u === "imperial") return inwg.toFixed(2) + " in w.g.";
    if (v >= 1000) return (v / 1000).toFixed(1) + " kPa";
    return v.toFixed(0) + " Pa";
  }

  function tempColorC(c) {
    const t = Math.max(5, Math.min(55, Number(c) || 20));
    const r = Math.round(40 + ((t - 5) / 50) * 215);
    const b = Math.round(220 - ((t - 5) / 50) * 200);
    return `rgb(${r}, 100, ${b})`;
  }

  function bindLabChrome(refresh) {
    $("ctl-units").onchange = () => api(window.VIBE_API_PREFIX + "/control", { method: "POST", body: JSON.stringify({ units: $("ctl-units").value }) }).then(refresh);
    $("ctl-speed").oninput = () => {
      $("speed-label").textContent = $("ctl-speed").value + "×";
      api(window.VIBE_API_PREFIX + "/control", {
        method: "POST",
        body: JSON.stringify({ speed: parseFloat($("ctl-speed").value), paused: false }),
      }).then(refresh);
    };
    $("btn-pause").onclick = () => api(window.VIBE_API_PREFIX + "/control", { method: "POST", body: JSON.stringify({ paused: true }) }).then(refresh);
    $("btn-1x").onclick = () => api(window.VIBE_API_PREFIX + "/control", { method: "POST", body: JSON.stringify({ paused: false, speed: 1 }) }).then(refresh);
    $("btn-10x").onclick = () => api(window.VIBE_API_PREFIX + "/control", { method: "POST", body: JSON.stringify({ paused: false, speed: 10 }) }).then(refresh);
    const rm = $("ctl-reduced-motion");
    if (rm) {
      rm.onchange = () => {
        document.documentElement.dataset.reducedMotion = rm.checked ? "true" : "false";
        refresh();
      };
    }
  }

  window.VibeSimCommon = {
    $,
    api,
    prefersReducedMotion,
    fmtTemp,
    fmtFlowM3s,
    fmtFlowLs,
    fmtPress,
    tempColorC,
    bindLabChrome,
    unitMode,
  };
})();