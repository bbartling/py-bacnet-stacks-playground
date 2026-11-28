/* global window, requestAnimationFrame, document */
(() => {
  "use strict";

  const C = window.VibeSimCommon;

  function equipmentGraphic(kind, n, pts) {
    const fireOn = Number(pts?.boiler_operating_status || 0) > 0.5;
    const ccPct = (Number(pts?.cooling_coil_command || 0) <= 1 ? Number(pts?.cooling_coil_command || 0) * 100 : Number(pts?.cooling_coil_command || 0));
    const damperAngle = (p) => {
      const v = Number(C.pointValue(pts, { role: p }) || 0);
      const pct = v <= 1.05 ? v * 100 : v;
      return ((pct / 100) * 70 - 35).toFixed(1);
    };
    switch (kind) {
      case "fan":
        return `<g class="icon-fan"><circle class="volute" r="34" /><g class="rotor" data-spin="fan"><path d="M-22 0 L22 0 M0 -22 L0 22" stroke-width="4" class="blade"/><path d="M-16 -16 L16 16 M16 -16 L-16 16" stroke-width="2" class="blade2"/></g><circle r="6" class="hub"/></g>`;
      case "pump":
        return `<g class="icon-pump"><path d="M-34 -18 Q-8 -34 30 -14 L30 14 Q-8 34 -34 18 Z" class="volute"/><g class="rotor" data-spin="pump"><circle r="12" class="impeller"/><path d="M-12 0 L12 0 M0 -12 L0 12" stroke-width="3"/></g></g>`;
      case "boiler":
        return `<g class="icon-boiler"><rect x="-32" y="-26" width="64" height="52" rx="6" class="shell"/><rect x="-26" y="-18" width="52" height="30" rx="3" class="furnace"/>${fireOn ? '<path class="flame" d="M-10 8 Q0 -8 10 8 Q4 14 -4 14 Z"/>' : ""}</g>`;
      case "coil_cool":
        return `<g class="icon-coil cool"><rect x="-30" y="-22" width="60" height="44" rx="4" class="coil-frame"/>${[...Array(7)].map((_, i) => `<line x1="${-24 + i * 8}" y1="-16" x2="${-24 + i * 8}" y2="16" class="fin"/>`).join("")}<text y="28" text-anchor="middle" class="mini">${ccPct.toFixed(0)}%</text></g>`;
      case "coil_heat":
      case "reheat":
        return `<g class="icon-coil heat"><rect x="-24" y="-18" width="48" height="36" rx="3" class="coil-frame"/>${[...Array(5)].map((_, i) => `<line x1="${-18 + i * 8}" y1="-12" x2="${-18 + i * 8}" y2="12" class="fin"/>`).join("")}</g>`;
      case "damper":
        return `<g class="icon-damper"><rect x="-22" y="-12" width="44" height="24" rx="2" class="frame"/><g transform="rotate(${damperAngle(n.id === "oa" ? "outdoor_air_intake_damper_position" : n.id === "ra" ? "return_air_damper_position" : "exhaust_air_damper_position")})"><rect x="-18" y="-3" width="36" height="6" class="blade"/></g></g>`;
      case "valve":
      case "valve_2way": {
        const role = (n.readouts || [])[0]?.role || "hw_bypass_valve_position";
        const ang = damperAngle(role);
        return `<g class="icon-valve"><circle r="16" class="valve-body"/><g transform="rotate(${ang})"><rect x="-14" y="-2.5" width="28" height="5" class="blade"/></g></g>`;
      }
      case "mixing_box":
        return `<g><polygon points="-28,-22 28,-22 34,0 28,22 -28,22 -34,0" class="mix-box"/></g>`;
      case "vav":
        return `<rect class="vav-box" x="-26" y="-18" width="52" height="36" rx="4"/>`;
      case "sensor":
        return `<g><circle r="14" class="sensor-glass"/><line x1="-8" y1="0" x2="8" y2="0" class="sensor-needle"/></g>`;
      default:
        return `<rect x="-28" y="-20" width="56" height="40" rx="4" class="eq-box"/>`;
    }
  }

  function badgeGroup(n, idx, pts, design, yBase) {
    const items = [];
    (n.readouts || []).forEach((spec, bi) => {
      const f = C.formatRole(pts, spec, design);
      if (!f) return;
      const by = yBase + bi * 18;
      items.push(
        `<g class="value-badge" transform="translate(0, ${by})"><rect x="-52" y="-10" width="104" height="16" rx="4" class="badge-bg"/><text class="badge-lbl" x="-48" y="0">${f.label}</text><text class="badge-val" x="48" y="0" text-anchor="end">${f.text}</text></g>`
      );
    });
    return items.join("");
  }

  function drawDuct(ctx, pathEl) {
    const len = pathEl.getTotalLength();
    const step = 8;
    for (let d = 0; d < len; d += step) {
      const p = pathEl.getPointAtLength(d);
      const p2 = pathEl.getPointAtLength(Math.min(len, d + 1));
      const ang = Math.atan2(p2.y - p.y, p2.x - p.x);
      const nx = Math.sin(ang) * 4;
      const ny = -Math.cos(ang) * 4;
      const wall = pathEl.dataset.medium || "supply";
      ctx.strokeStyle = wall.includes("hw") ? "#f472b6" : wall === "return" ? "#94a3b8" : "#38bdf8";
      ctx.lineWidth = 5;
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(p.x + nx, p.y + ny);
      ctx.lineTo(p.x - nx, p.y - ny);
      ctx.stroke();
    }
  }

  function renderTopology(svg, topo, pts) {
    if (!svg || !topo) return;
    svg.setAttribute("viewBox", topo.viewBox || "0 0 1280 480");
    svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    svg.innerHTML = "";
    const defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
    defs.innerHTML =
      '<filter id="glow-good"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter><filter id="glow-soft"><feGaussianBlur stdDeviation="6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>';
    svg.appendChild(defs);

    const edgeG = document.createElementNS("http://www.w3.org/2000/svg", "g");
    edgeG.setAttribute("class", "schem-edges");
    (topo.edges || []).forEach((e) => {
      const hit = document.createElementNS("http://www.w3.org/2000/svg", "path");
      hit.setAttribute("d", e.path);
      hit.setAttribute("class", "pipe-hit " + (e.medium || "supply"));
      hit.dataset.edgeId = e.id;
      hit.dataset.flowRole = e.flow_role || "";
      hit.dataset.tempRole = e.temp_role || "";
      hit.dataset.medium = e.medium || "supply";
      edgeG.appendChild(hit);
      const outer = document.createElementNS("http://www.w3.org/2000/svg", "path");
      outer.setAttribute("d", e.path);
      outer.setAttribute("class", "pipe-outer " + (e.medium || "supply"));
      edgeG.appendChild(outer);
      const inner = document.createElementNS("http://www.w3.org/2000/svg", "path");
      inner.setAttribute("d", e.path);
      inner.setAttribute("class", "pipe-inner " + (e.medium || "supply"));
      edgeG.appendChild(inner);
    });
    svg.appendChild(edgeG);

    const design = topo.design || {};
    const nodeG = document.createElementNS("http://www.w3.org/2000/svg", "g");
    nodeG.setAttribute("class", "schem-nodes");
    (topo.nodes || []).forEach((n) => {
      const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
      const glow = n.kind === "boiler" && Number(pts?.boiler_operating_status) > 0.5 ? " state-heat" : " state-live";
      g.setAttribute("class", "schem-node" + glow);
      g.setAttribute("transform", `translate(${n.x}, ${n.y})`);
      g.dataset.nodeId = n.id;
      const graphic = equipmentGraphic(n.kind, n, pts);
      const badges = badgeGroup(n, 0, pts, design, 44);
      g.innerHTML = `${graphic}<text class="lbl" y="-38" text-anchor="middle">${n.label}</text>${badges}`;
      nodeG.appendChild(g);
    });
    svg.appendChild(nodeG);
  }

  function startParticles(canvas, svg, stateProvider) {
    const ctx = canvas.getContext("2d");
    const particles = [];
    let raf = 0;
    let last = performance.now();

    function fitCanvas() {
      const rect = svg.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.floor(rect.width * dpr);
      canvas.height = Math.floor(rect.height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function spawnAlongPath(path, color, speed) {
      const n = 14;
      for (let i = 0; i < n; i++) {
        particles.push({
          path,
          t: Math.random(),
          color,
          speed: speed * (0.6 + Math.random() * 0.8),
          r: 2.5 + Math.random() * 2.5,
        });
      }
    }

    function resync() {
      particles.length = 0;
      const st = stateProvider() || {};
      const pts = st.points || {};
      const reduced = C.prefersReducedMotion();
      const designFan = st.topology?.design?.fan_m3s || 7.2;
      const designPump = st.topology?.design?.pump_m3s || 0.012;
      svg.querySelectorAll(".pipe-hit").forEach((path) => {
        const fr = path.dataset.flowRole;
        let flow = fr ? C.pointValue(pts, { role: fr }) : null;
        if (flow == null && fr === "discharge_air_volume_flow_rate") flow = C.pointValue(pts, { role: fr });
        if (flow == null) flow = st.domain === "waterside" ? designPump * 0.5 : designFan * 0.45;
        const cap = st.domain === "waterside" ? designPump * 1.2 : designFan * 1.2;
        const norm = Math.min(1.4, Math.max(0.05, Number(flow) / cap));
        const tempRole = path.dataset.tempRole;
        const temp = tempRole ? C.pointValue(pts, { role: tempRole }) : 20;
        const color = C.tempColorC(temp || 20);
        if (!reduced) spawnAlongPath(path, color, 0.0012 + norm * 0.004);
      });
    }

    function frame(now) {
      const dt = Math.min(32, now - last);
      last = now;
      fitCanvas();
      const st = stateProvider() || {};
      const pts = st.points || {};
      const cmd =
        st.domain === "waterside"
          ? (C.pointValue(pts, { role: "pump_command" }) || 0.5) <= 1.05
            ? Number(C.pointValue(pts, { role: "pump_command" }) || 0.5)
            : Number(C.pointValue(pts, { role: "pump_command" }) || 50) / 100
          : (C.pointValue(pts, { role: "supply_fan_command" }) || 0.5) <= 1.05
            ? Number(C.pointValue(pts, { role: "supply_fan_command" }) || 0.5)
            : Number(C.pointValue(pts, { role: "supply_fan_command" }) || 50) / 100;
      const rect = svg.getBoundingClientRect();
      const vb = svg.viewBox.baseVal;
      const sx = rect.width / vb.width;
      const sy = rect.height / vb.height;
      ctx.clearRect(0, 0, rect.width, rect.height);
      const reduced = C.prefersReducedMotion();
      svg.querySelectorAll(".rotor").forEach((rot) => {
        rot.setAttribute("transform", reduced ? "rotate(0)" : `rotate(${(now * 0.15 * cmd) % 360})`);
      });
      if (!reduced) {
        particles.forEach((p) => {
          p.t += p.speed * dt;
          if (p.t > 1) p.t -= 1;
          const pt = p.path.getPointAtLength(p.t * p.path.getTotalLength());
          ctx.shadowBlur = 8;
          ctx.shadowColor = p.color;
          ctx.beginPath();
          ctx.fillStyle = p.color;
          ctx.arc(pt.x * sx, pt.y * sy, p.r, 0, Math.PI * 2);
          ctx.fill();
          ctx.shadowBlur = 0;
        });
      }
      raf = requestAnimationFrame(frame);
    }

    resync();
    window.addEventListener("resize", fitCanvas);
    raf = requestAnimationFrame(frame);
    return {
      refresh() {
        resync();
      },
      stop() {
        cancelAnimationFrame(raf);
        window.removeEventListener("resize", fitCanvas);
      },
    };
  }

  window.VibeSchematic = { renderTopology, startParticles };
})();