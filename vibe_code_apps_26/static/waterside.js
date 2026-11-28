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
    ["pump_curve_dp", "Pump curve ∩ system + DP"],
    ["valve_stroke_max", "Reheat valves 100% — max flow"],
    ["boiler_enable_reset", "Boiler enable / reset"],
    ["min_flow_bypass", "Min-flow bypass"],
  ];

  function loopFlowLs(st, p) {
    const op = st.pump_operating_point;
    const m3s = op?.flow_m3s ?? p.hw_loop_flow_m3s;
    return m3s != null ? m3s * 1000 : null;
  }

  function maxHistPts(st) {
    const iv = st?.interval_minutes || 1;
    return Math.max(12, Math.ceil(10 / iv));
  }

  function recordTrend(st, p) {
    const idx = st.idx ?? 0;
    const cap = maxHistPts(st);
    hist.push("hws", idx, p.supply_hot_water_temperature, cap);
    hist.push("hwr", idx, p.return_hot_water_temperature, cap);
    hist.push("flow", idx, loopFlowLs(st, p), cap);
    const dp = p.hw_differential_pressure_pa != null ? p.hw_differential_pressure_pa / 1000 : null;
    hist.push("dp", idx, dp, cap);
  }

  function drawTrendPanel(st, p) {
    window.VibeTrends.drawTrends(
      $("chart-trends"),
      [
        { key: "hws", samples: hist.get("hws"), label: "HWS", unit: "°C", decimals: 1, color: "#f472b6" },
        { key: "hwr", samples: hist.get("hwr"), label: "HWR", unit: "°C", decimals: 1, color: "#fb923c" },
        { key: "flow", samples: hist.get("flow"), label: "Q", unit: "L/s", decimals: 2, color: "#2dd4bf" },
        { key: "dp", samples: hist.get("dp"), label: "dP", unit: "kPa", decimals: 1, color: "#a78bfa" },
      ],
      { maxMinutes: 10, intervalMinutes: st.interval_minutes || 1, currentIdx: st.idx ?? 0 }
    );
  }

  async function refresh() {
    state = await C.api(P + "/state");
    const p = state.points || {};
    C.renderRoom(state, "pump");
    recordTrend(state, p);
    window.VibeSchematic.renderTopology($("schem-svg"), state.topology, p);
    if (particles) particles.refresh();
    else particles = window.VibeSchematic.startParticles($("schem-svg"), () => state);
    window.VibeCurves.drawCurve($("chart-curve"), state, "pump");
    drawTrendPanel(state, p);
    C.renderTbSteps($("test-steps"), TB_SEQ, state.functional_tests, suiteUi);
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
    $("ctl-pump").oninput = () => {
      $("room-drive-value").textContent = $("ctl-pump").value + "%";
    };
    $("ctl-pump").onchange = async () => {
      const v = Number($("ctl-pump").value) / 100;
      await C.api(P + "/write", { method: "POST", body: JSON.stringify({ key: "pump_command", value: v }) });
      await refresh();
    };
    $("btn-run-tests").onclick = async () => {
      const run = $("btn-run-tests");
      run.disabled = true;
      $("test-console").textContent = "Running waterside suite…";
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