(() => {
  "use strict";
  const C = window.VibeSimCommon;
  const P = window.VIBE_API_PREFIX;
  const $ = C.$;
  let state = null;
  let particles = null;
  const hist = { dat: [], sap: [], flow: [], fan: [] };
  const MAX = 80;

  function pushHist(key, v) {
    if (v == null) return;
    hist[key].push(v);
    if (hist[key].length > MAX) hist[key].shift();
  }

  function renderSteps(ev) {
    const el = $("test-steps");
    if (!el) return;
    const suite = (ev || state?.functional_tests) || {};
    const seq = [
      ["recirc", "ahu.recirc — OA 0%, MAT≈RAT"],
      ["max_cool", "vav.max_cool — peak cooling"],
      ["static_pressure_reset", "Static pressure reset"],
      ["damper_stroke", "Damper stroke 0→100%"],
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
    pushHist("dat", p.discharge_air_temperature);
    pushHist("sap", p.discharge_air_static_pressure);
    pushHist("flow", p.discharge_air_volume_flow_rate);
    pushHist("fan", (p.supply_fan_command || 0) <= 1 ? (p.supply_fan_command || 0) * 100 : p.supply_fan_command);
    window.VibeSchematic.renderTopology($("schem-svg"), state.topology, p);
    if (particles) particles.refresh();
    else particles = window.VibeSchematic.startParticles($("schem-canvas"), $("schem-svg"), () => state);
    window.VibeCurves.drawCurve($("chart-curve"), state, "fan");
    window.VibeTrends.drawTrends($("chart-trends"), [
      { key: "dat", values: hist.dat, label: "DAT °C" },
      { key: "sap", values: hist.sap, label: "SAP Pa" },
      { key: "flow", values: hist.flow, label: "Q m³/s" },
      { key: "fan", values: hist.fan, label: "VFD %" },
    ].map((r) => ({ ...r, color: r.key === "dat" ? "#fbbf24" : r.key === "sap" ? "#38bdf8" : r.key === "flow" ? "#2dd4bf" : "#a78bfa" })));
    renderSteps(state.functional_tests);
    window.VIBE26_READY = true;
  }

  function formatSuite(ev) {
    const lines = [`Suite: ${ev.passed ? "PASS" : "FAIL"}`];
    ["recirc", "max_cool", "static_pressure_reset", "damper_stroke"].forEach((k) => {
      const b = ev[k];
      if (!b) return;
      lines.push(`${b.passed ? "PASS" : "FAIL"} ${b.test_id}: ${b.summary}`);
    });
    return lines.join("\n");
  }

  async function boot() {
    C.bindLabChrome(refresh);
    $("ctl-fan").oninput = async () => {
      const v = Number($("ctl-fan").value) / 100;
      await C.api(P + "/write", { method: "POST", body: JSON.stringify({ key: "supply_fan_command", value: v }) });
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