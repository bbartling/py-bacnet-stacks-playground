(() => {
  "use strict";
  const C = window.VibeSimCommon;
  const P = window.VIBE_API_PREFIX;
  const $ = C.$;
  let state = null;
  let particles = null;

  async function refresh() {
    state = await C.api(P + "/state");
    $("prov-label").textContent = `Provenance: ${state.provenance || "EnergyPlus"} · ${state.claim || ""}`;
    $("claim-tag").textContent = state.claim || "";
    $("curve-src").textContent = state.provenance || "EnergyPlus";
    window.VibeSchematic.renderTopology($("schem-svg"), state.topology, state.points);
    if (particles) particles.refresh();
    else particles = window.VibeSchematic.startParticles($("schem-canvas"), $("schem-svg"), () => state);
    window.VibeCurves.drawCurve($("chart-curve"), state, "pump");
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
      await refresh();
    };
    await C.api(P + "/control", { method: "POST", body: JSON.stringify({ paused: false, speed: 2 }) });
    await refresh();
    setInterval(() => refresh(), 1200);
  }

  window.vibe26Boot = boot;
  if (document.readyState !== "loading") boot();
  else document.addEventListener("DOMContentLoaded", boot);
})();