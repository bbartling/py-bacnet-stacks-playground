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
    if (!r.ok) throw new Error("HTTP " + r.status);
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

  function renderTerminalBank(state, fan) {
    const inventory = state.terminal_inventory || [];
    const bank = $("terminal-bank");
    bank.hidden = inventory.length === 0;
    if (bank.hidden) return;
    const container = $("terminal-groups");
    const assumed = inventory.filter((row) => row.source === "assumed_assignment").length;
    $("terminal-coverage").textContent = `${inventory.length} modeled · ${assumed} inferred assignments`;
    if (!container.childElementCount) {
      const groups = new Map();
      for (const row of inventory) {
        if (!groups.has(row.zone)) {
          const group = document.createElement("section");
          const title = document.createElement("h3");
          title.textContent = row.zone_label;
          const branches = document.createElement("ul");
          group.append(title, branches);
          container.appendChild(group);
          groups.set(row.zone, branches);
        }
        const item = document.createElement("li");
        const label = document.createElement("span");
        label.textContent = row.id;
        label.title = row.source === "rdf_mapping" ? row.terminal_label || "Mapped in RDF" : "Inferred zone assignment";
        const value = document.createElement("strong");
        value.dataset.terminal = row.id;
        item.append(label, value);
        groups.get(row.zone).appendChild(item);
      }
    }
    const role = fan ? "discharge_air_volume_flow_rate" : "reheat_water_flow";
    for (const element of container.querySelectorAll("[data-terminal]")) {
      const id = element.dataset.terminal;
      const flow = state.points?.[`${role}@${id}`];
      if (fan && flow != null && unitMode() === "si") {
        element.textContent = (flow * 1000).toFixed(1) + " L/s";
      } else {
        element.textContent = fan ? fmtFlowM3s(flow) : fmtFlowLs(flow);
      }
      if (fan) {
        element.title = fmtTemp(state.points?.[`terminal_unit_discharge_air_temperature@${id}`]);
      }
    }
  }

  function renderRoom(state, kind) {
    const p = state.points || {};
    const fan = kind === "fan";
    const flow = fan ? fmtFlowM3s : fmtFlowLs;
    const op = state[fan ? "fan_operating_point" : "pump_operating_point"];
    const pressure = op?.[fan ? "pressure_pa" : "head_pa"];
    const dutyPressure = !fan && pressure != null && unitMode() === "imperial"
      ? (pressure / 6894.757).toFixed(1) + " psi"
      : fmtPress(pressure);
    const command = op?.[fan ? "supply_fan_command" : "pump_command"]
      ?? p[fan ? "supply_fan_command" : "pump_command"];
    const percent = (value) => value == null ? "—" : Math.round(value <= 1.05 ? value * 100 : value) + "%";
    const readings = fan
      ? [flow(p.discharge_air_volume_flow_rate), fmtPress(p.discharge_air_static_pressure),
        fmtTemp(p.discharge_air_temperature), percent(p.outdoor_air_intake_damper_position)]
      : [flow(p.hw_loop_flow_m3s), dutyPressure,
        fmtTemp(p.supply_hot_water_temperature), fmtTemp(p.return_hot_water_temperature)];

    document.querySelectorAll("[data-metric]").forEach((el, i) => { el.textContent = readings[i]; });
    const clock = $("room-clock");
    clock.dateTime = state.clock || "";
    $("btn-pause").textContent = state.paused ? "Resume" : "Pause";
    $("btn-pause").dataset.paused = String(state.paused);
    if (document.activeElement !== $("ctl-speed")) {
      $("ctl-speed").value = state.speed;
      $("speed-label").textContent = state.speed + "×";
    }
    clock.textContent = (state.paused ? "Paused" : "Replay") + " · " + (state.clock || "—").replace("T", " ");
    const source = state.timeseries_source || {};
    const dataLabel = source.kind === "energyplus_native_minute" ? "ACME surrogate · EnergyPlus replay"
      : source.eplus_timestep_note ? "Alfalfa replay · interpolated"
      : "Simulation replay";
    $("prov-label").textContent = dataLabel + " · " + state.interval_minutes + " min samples";
    renderTerminalBank(state, fan);
    const terminals = state.terminal_inventory?.length || state.topology?.vav_zones?.length;
    $("claim-tag").textContent = terminals ? terminals + (fan ? " VAV terminals" : " reheat branches") : "";
    $("room-duty").textContent = op ? flow(op.flow_m3s) + " / " + dutyPressure : "Operating point unavailable";
    const slider = $("ctl-" + kind);
    if (document.activeElement !== slider && command != null) {
      slider.value = parseInt(percent(command), 10);
      $("room-drive-value").textContent = percent(command);
    } else if ($("room-drive-value").textContent === "—") {
      $("room-drive-value").textContent = percent(command);
    }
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
    $("btn-pause").onclick = () => api(window.VIBE_API_PREFIX + "/control", { method: "POST", body: JSON.stringify({ paused: $("btn-pause").dataset.paused !== "true" }) }).then(refresh);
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
    renderRoom,
    unitMode,
    pointValue,
    formatRole,
    LIMITS,
    trendHistory,
    renderTbSteps,
    runTbSuiteAnimated,
  };
})();