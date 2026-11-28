(() => {
  "use strict";
  const C = window.VibeSimCommon;
  const P = window.VIBE_API_PREFIX;
  const $ = C.$;
  let state = null;
  let particles = null;
  let suiteUi = null;
  const hist = C.trendHistory();
  const TB_SEQ = [
    ["recirc", "ahu.recirc — OA 0%, MAT≈RAT"],
    ["max_cool", "vav.max_cool — peak cooling"],
    ["static_pressure_reset", "Static pressure reset"],
    ["damper_stroke", "Damper stroke 0→100%"],
  ];

  function maxHistPts(st) {
    const iv = st?.interval_minutes || 1;
    return Math.max(12, Math.ceil(10 / iv));
  }

  function recordTrend(st, p) {
    const idx = st.idx ?? 0;
    const cap = maxHistPts(st);
    hist.push("dat", idx, p.discharge_air_temperature, cap);
    hist.push("sap", idx, p.discharge_air_static_pressure, cap);
    hist.push("flow", idx, p.discharge_air_volume_flow_rate, cap);
    const command = p.supply_fan_command ?? st.fan_operating_point?.supply_fan_command;
    const fan = command <= 1 ? command * 100 : command;
    hist.push("fan", idx, fan, cap);
  }

  function drawTrendPanel(st) {
    window.VibeTrends.drawTrends(
      $("chart-trends"),
      [
        { key: "dat", samples: hist.get("dat"), label: "DAT", unit: "°C", decimals: 1, color: "#fbbf24" },
        { key: "sap", samples: hist.get("sap"), label: "SAP", unit: "Pa", decimals: 0, color: "#38bdf8" },
        { key: "flow", samples: hist.get("flow"), label: "Q", unit: "m³/s", decimals: 2, color: "#2dd4bf" },
        { key: "fan", samples: hist.get("fan"), label: "VFD", unit: "%", decimals: 0, color: "#a78bfa" },
      ],
      { maxMinutes: 10, intervalMinutes: st.interval_minutes || 1, currentIdx: st.idx ?? 0 }
    );
  }

  async function refresh() {
    state = await C.api(P + "/state");
    const p = state.points || {};
    C.renderRoom(state, "fan");
    recordTrend(state, p);
    window.VibeSchematic.renderTopology($("schem-svg"), state.topology, p);
    if (particles) particles.refresh();
    else particles = window.VibeSchematic.startParticles($("schem-svg"), () => state);
    window.VibeCurves.drawCurve($("chart-curve"), state, "fan");
    drawTrendPanel(state);
    C.renderTbSteps($("test-steps"), TB_SEQ, state.functional_tests, suiteUi);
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
    $("ctl-fan").oninput = () => {
      $("room-drive-value").textContent = $("ctl-fan").value + "%";
    };
    $("ctl-fan").onchange = async () => {
      const v = Number($("ctl-fan").value) / 100;
      await C.api(P + "/write", { method: "POST", body: JSON.stringify({ key: "supply_fan_command", value: v }) });
      await refresh();
    };
    $("btn-run-tests").onclick = async () => {
      const run = $("btn-run-tests");
      run.disabled = true;
      $("test-console").textContent = "Running airside suite…";
      try {
        await C.runTbSuiteAnimated(P, TB_SEQ, (ui) => {
          suiteUi = ui;
          C.renderTbSteps($("test-steps"), TB_SEQ, state?.functional_tests, ui);
          if (ui.phase === "done") $("test-console").textContent = formatSuite(ui.result);
        });
        await refresh();
      } catch (error) {
        suiteUi = null;
        C.renderTbSteps($("test-steps"), TB_SEQ, state?.functional_tests, null);
        $("test-console").textContent = "Suite request failed. " + error.message;
      } finally {
        run.disabled = false;
      }
    };
    await C.api(P + "/control", { method: "POST", body: JSON.stringify({ paused: false, speed: 2 }) });
    await refresh();
    async function poll() {
      try {
        await refresh();
      } catch {
        $("room-clock").textContent = "Connection unavailable";
      } finally {
        setTimeout(poll, 850);
      }
    }
    setTimeout(poll, 850);
  }

  window.vibe26Boot = boot;
  if (document.readyState !== "loading") boot();
  else document.addEventListener("DOMContentLoaded", boot);
})();