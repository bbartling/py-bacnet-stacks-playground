(() => {
  "use strict";
  const C = window.VibeSimCommon;
  const P = window.VIBE_API_PREFIX;
  const $ = C.$;
  let state = null;
  let particles = null;

  async function refresh() {
    state = await C.api(P + "/state");
    const prov = $("prov-label");
    if (prov) prov.textContent = `Provenance: ${state.provenance || "EnergyPlus"} · ${state.claim || ""}`;
    const claim = $("claim-tag");
    if (claim) claim.textContent = state.claim || "";
    const src = $("curve-src");
    if (src) src.textContent = state.provenance || "EnergyPlus";
    window.VibeSchematic.renderTopology($("schem-svg"), state.topology, state.points);
    if (particles) particles.refresh();
    else {
      particles = window.VibeSchematic.startParticles($("schem-canvas"), $("schem-svg"), () => state);
    }
    window.VibeCurves.drawCurve($("chart-curve"), state, "fan");
    window.VIBE26_READY = true;
  }

  function formatSuite(ev) {
    if (!ev) return "No result.";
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