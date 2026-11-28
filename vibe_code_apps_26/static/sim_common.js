/* global window, document, fetch */
(() => {
  "use strict";

  const LIMITS = {
    temp_c: { min: -40, max: 120 },
    flow_m3s: { min: 0, maxFactor: 1.2 },
    flow_ls: { min: 0, maxFactor: 1.2 },
    pressure_pa: { min: 0, max: 250_000 },
    percent: { min: 0, max: 100 },
    status: { min: 0, max: 1 },
  };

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

  function pointValue(pts, roleSpec) {
    if (!pts || !roleSpec) return null;
    const role = typeof roleSpec === "string" ? roleSpec : roleSpec.role;
    if (pts[role] != null) return Number(pts[role]);
    if (role.includes("@")) {
      const zone = role.split("@")[1];
      const base = role.split("@")[0];
      const keys = [role, `${base}@${zone}`, `vav_flow:${zone}`, `zone:${zone}`];
      for (const k of keys) {
        if (pts[k] != null) return Number(pts[k]);
      }
      return null;
    }
    return null;
  }

  function formatRole(pts, roleSpec, design) {
    const kind = typeof roleSpec === "string" ? "auto" : roleSpec.kind || "auto";
    const role = typeof roleSpec === "string" ? roleSpec : roleSpec.role;
    const label = typeof roleSpec === "string" ? "" : roleSpec.label || "";
    let v = pointValue(pts, roleSpec);
    if (v == null) return null;
    const inferred =
      kind !== "auto"
        ? kind
        : role.includes("temperature")
          ? "temp_c"
          : role.includes("volume_flow")
            ? "flow_m3s"
            : role === "hw_loop_flow_m3s"
              ? "flow_ls"
              : role.includes("pressure") || role.includes("static")
                ? "pressure_pa"
                : role.includes("command") || role.includes("damper") || role.includes("valve") || role.includes("position")
                  ? "percent"
                  : role.includes("status")
                    ? "status"
                    : "number";
    if (inferred === "temp_c") {
      if (v > 200) return null;
      if (v < LIMITS.temp_c.min || v > LIMITS.temp_c.max) return null;
      return { label: label || "T", text: fmtTemp(v) };
    }
    if (inferred === "flow_m3s") {
      const cap = (design?.fan_m3s || 7.5) * LIMITS.flow_m3s.maxFactor;
      if (v < 0 || v > cap) v = Math.min(cap, Math.max(0, v));
      return { label: label || "Q", text: fmtFlowM3s(v) };
    }
    if (inferred === "flow_ls") {
      const cap = (design?.pump_m3s || 0.012) * LIMITS.flow_ls.maxFactor;
      if (v < 0 || v > cap) return null;
      return { label: label || "Q", text: fmtFlowLs(v) };
    }
    if (inferred === "pressure_pa") return { label: label || "P", text: fmtPress(v) };
    if (inferred === "percent") {
      const pct = v <= 1.05 ? v * 100 : v;
      if (pct < 0 || pct > 100) return null;
      return { label: label || "pos", text: pct.toFixed(0) + "%" };
    }
    if (inferred === "status") return { label: label || "st", text: v > 0.5 ? "ON" : "OFF" };
    return { label, text: String(v) };
  }

  function bindLabChrome(refresh) {
    $("ctl-units").onchange = () => api(window.VIBE_API_PREFIX + "/control", { method: "POST", body: JSON.stringify({ units: $("ctl-units").value  }) }).then(refresh);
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
    const theme = $("ctl-theme");
    if (theme) {
      theme.checked = document.documentElement.dataset.theme === "dark";
      theme.onchange = () => {
        document.documentElement.dataset.theme = theme.checked ? "dark" : "light";
        try {
          localStorage.setItem("vibe26-theme", document.documentElement.dataset.theme);
        } catch (_e) {
          /* ignore */
        }
        refresh();
      };
    }
  }

  function applyStoredTheme() {
    try {
      const t = localStorage.getItem("vibe26-theme");
      if (t === "dark" || t === "light") document.documentElement.dataset.theme = t;
    } catch (_e) {
      /* ignore */
    }
    if (!document.documentElement.dataset.theme) document.documentElement.dataset.theme = "light";
  }
  applyStoredTheme();

  function trendHistory() {
    const buckets = {};
    return {
      push(key, idx, v, maxPts) {
        if (v == null || idx == null) return;
        if (!buckets[key]) buckets[key] = [];
        const arr = buckets[key];
        const tail = arr[arr.length - 1];
        if (tail && tail.idx === idx) tail.v = v;
        else arr.push({ idx, v });
        while (arr.length > maxPts) arr.shift();
      },
      get(key) {
        return buckets[key] || [];
      },
    };
  }

  function renderTbSteps(el, seq, suite, runUi) {
    if (!el) return;
    el.innerHTML = "";
    const ui = runUi || {};
    seq.forEach(([key, title], i) => {
      const b = suite?.[key];
      const li = document.createElement("li");
      let cls = "idle";
      if (ui.phase === "running") {
        if (i === ui.current) cls = "running active";
        else cls = "pending";
      } else if (ui.phase === "done" && ui.result?.[key]) {
        cls = ui.result[key].passed ? "ok" : "bad";
      } else if (b) cls = b.passed ? "ok" : "bad";
      else cls = "pending";
      li.className = cls;
      li.dataset.step = key;
      const suffix = cls === "ok" ? "" : cls === "bad" ? "" : cls === "running" ? " — running…" : "";
      li.textContent = title + suffix;
      el.appendChild(li);
    });
  }

  async function runTbSuiteAnimated(apiPrefix, seq, onProgress) {
    for (let i = 0; i < seq.length; i++) {
      onProgress({ phase: "running", current: i });
      await new Promise((r) => setTimeout(r, 320));
    }
    const ev = await api(apiPrefix + "/tests/run", { method: "POST" });
    onProgress({ phase: "done", result: ev });
    return ev;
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
    pointValue,
    formatRole,
    LIMITS,
    trendHistory,
    renderTbSteps,
    runTbSuiteAnimated,
  };
})();