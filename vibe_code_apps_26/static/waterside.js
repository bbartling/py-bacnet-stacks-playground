(() => {
  "use strict";
  const C = window.VibeSimCommon;
  const P = window.VIBE_API_PREFIX;
  const $ = C.$;
  let state = null;
  let particles = null;
  const hist = { hws: [], hwr: [], flow: [], dp: [] };
  const MAX = 80;

  function pushHist(key, v) {
    if (v == null) return;
    hist[key].push(v);
    if (hist[key].length > MAX) hist[key].shift();
  }

  function renderSteps(ev) {
    const el = $("test-steps");
    const suite = (ev || state?.functional_tests) || {};
    const seq = [
      ["pump_curve_dp", "Pump curve ∩ system + DP"],
      ["valve_stroke_max", "Reheat valves 100% — max flow"],
      ["boiler_enable_reset", "Boiler enable / reset"],
      ["min_flow_bypass", "Min-flow bypass"],
    ];
    el.innerHTML = "";
    seq.forEach(([k, title]) => {
      const b = suite[k];
      const li = document.createElement("li");
      li.className = b ? (b.passed ? "ok" : "bad") : "idle";
      li.textContent = `${title}${b ? (b.passed ? " ✓" : " ✗") : " …"}`;
      el.appendChild(li);
    });
  }

  async function refresh() {
    state = await C.api(P + "/state");
    $("prov-label").textContent = `Provenance: ${state.provenance || "EnergyPlus"} · ${state.claim || ""}`;
    $("claim-tag").textContent = state.claim || "";
    $("curve-src").textContent = state.provenance || "EnergyPlus";
    const p = state.points || {};
    pushHist("hws", p.supply_hot_water_temperature);
    pushHist("hwr", p.return_hot_water_temperature);
    pushHist("flow", p.hw_loop_flow_m3s != null ? p.hw_loop_flow_m3s * 1000 : null);
    pushHist("dp", p.hw_differential_pressure_pa != null ? p.hw_differential_pressure_pa / 1000 : null);
    window.VibeSchematic.renderTopology($("schem-svg"), state.topology, p);
    if (particles) particles.refresh();
    else particles = window.VibeSchematic.startParticles($("schem-canvas"), $("schem-svg"), () => state);
    window.VibeCurves.drawCurve($("chart-curve"), state, "pump");
    window.VibeTrends.drawTrends($("chart-trends"), [
      { key: "hws", values: hist.hws, label: "HWS °C", color: "#f472b6" },
      { key: "hwr", values: hist.hwr, label: "HWR °C", color: "#fb923c" },
      { key: "flow", values: hist.flow, label: "Q L/s", color: "#2dd4bf" },
      { key: "dp", values: hist.dp, label: "dP kPa", color: "#a78bfa" },
    ]);
    renderSteps(state.functional_tests);
    window.VIBE26_READY = true;
  }

  function formatSuite(ev) {
    const lines = [`Suite: ${ev.passed ? "PASS" : "FAIL"}`];
    ["pump_curve_dp", "valve_stroke_max", "boiler_enable_reset", "min_flow_bypass"].forEach((k) => {
      const b = ev[k];
      if (!b) return;
      lines.push(`${b.passed ? "PASS" : "FAIL"} ${b.test_id}: ${b.summary}`);
    });
    return lines.join("\n");
  }

  async function boot() {
    C.bindLabChrome(refresh);
    $("ctl-pump").oninput = async () => {
      const v = Number($("ctl-pump").value) / 100;
      await C.api(P + "/write", { method: "POST", body: JSON.stringify({ key: "pump_command", value: v }) });
      await refresh();
    };
    $("btn-run-tests").onclick = async () => {
      const ev = await C.api(P + "/tests/run", { method: "POST" });
      $("test-console").textContent = formatSuite(ev);
      renderSteps(ev);
      await refresh();
    };
    await C.api(P + "/control", { method: "POST", body: JSON.stringify({ paused: false, speed: 2 }) });
    await refresh();
    setInterval(() => refresh(), 900);
  }

  window.vibe26Boot = boot;
  if (document.readyState !== "loading") boot();
  else document.addEventListener("DOMContentLoaded", boot);
})();