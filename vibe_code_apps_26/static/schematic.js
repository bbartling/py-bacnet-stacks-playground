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

  function badgeAnchor(kind) {
    if (kind === "vav" || kind === "reheat" || kind === "valve") return "east";
    if (kind === "damper" || kind === "header") return "west";
    return "south";
  }

  function badgeGroup(n, pts, design) {
    const specs = (n.readouts || [])
      .map((spec) => ({ spec, f: C.formatRole(pts, spec, design) }))
      .filter((row) => row.f);
    if (!specs.length) return "";
    const anchor = badgeAnchor(n.kind);
    const bw = 112;
    const bh = 20;
    const gap = 22;
    const parts = [];
    specs.forEach((row, bi) => {
      const { f } = row;
      let ox = 0;
      let oy = 44 + bi * gap;
      let lx = 0;
      let ly = 32;
      if (anchor === "east") {
        ox = 58;
        oy = -28 + bi * gap;
        lx = 28;
        ly = 0;
      } else if (anchor === "west") {
        ox = -58 - bw;
        oy = -12 + bi * gap;
        lx = -26;
        ly = 0;
      } else if (anchor === "south" && specs.length > 2) {
        ox = bi % 2 === 0 ? -bw - 8 : 8;
        oy = 44 + Math.floor(bi / 2) * gap;
        lx = bi % 2 === 0 ? -24 : 24;
        ly = 28;
      }
      parts.push(
        `<line class="badge-leader" x1="${lx}" y1="${ly}" x2="${ox + bw / 2}" y2="${oy + bh / 2}" />`,
        `<g class="value-badge" transform="translate(${ox}, ${oy})">` +
          `<rect x="0" y="0" width="${bw}" height="${bh}" rx="5" class="badge-bg"/>` +
          `<text class="badge-lbl" x="6" y="13">${f.label}</text>` +
          `<text class="badge-val" x="${bw - 6}" y="13" text-anchor="end">${f.text}</text>` +
          `</g>`
      );
    });
    return parts.join("");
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
      const badges = badgeGroup(n, pts, design);
      const lblY = n.kind === "vav" || n.kind === "reheat" ? -48 : -42;
      g.innerHTML = `${graphic}<text class="lbl" y="${lblY}" text-anchor="middle">${n.label}</text>${badges}`;
      nodeG.appendChild(g);
    });
    svg.appendChild(nodeG);
  }

  function pathNormFlow(path, pts, st, designFan, designPump) {
    const fr = path.dataset.flowRole;
    if (!fr) return 0.4;
    let flow = C.pointValue(pts, { role: fr });
    if (flow == null && fr.includes(":")) flow = C.pointValue(pts, { role: fr });
    const cap = st.domain === "waterside" ? designPump * 1.15 : designFan * 1.15;
    if (flow == null) flow = cap * 0.45;
    if (fr.includes("damper") || fr.includes("position")) {
      const pct = Number(flow) <= 1.05 ? Number(flow) : Number(flow) / 100;
      return Math.min(1, Math.max(0.08, pct));
    }
    return Math.min(1.2, Math.max(0.06, Number(flow) / cap));
  }

  function startParticles(canvas, svg, stateProvider) {
    const ctx = canvas.getContext("2d");
    const particles = [];
    let raf = 0;
    let last = performance.now();
    let clipPaths = [];

    function fitCanvas() {
      const rect = svg.getBoundingClientRect();
      const dpr = window.devicePixelRatio || 1;
      canvas.width = Math.floor(rect.width * dpr);
      canvas.height = Math.floor(rect.height * dpr);
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
    }

    function mapPt(pt, vb, sx, sy) {
      return { x: (pt.x - vb.x) * sx, y: (pt.y - vb.y) * sy };
    }

    function buildClip(vb, sx, sy) {
      clipPaths = [];
      svg.querySelectorAll(".pipe-hit").forEach((path) => {
        const len = path.getTotalLength();
        const corridor = [];
        for (let d = 0; d <= len; d += 3) {
          corridor.push(mapPt(path.getPointAtLength(d), vb, sx, sy));
        }
        if (corridor.length > 1) clipPaths.push(corridor);
      });
    }

    function insideCorridor(x, y) {
      for (const corridor of clipPaths) {
        for (const p of corridor) {
          if ((p.x - x) ** 2 + (p.y - y) ** 2 < 100) return true;
        }
      }
      return clipPaths.length === 0;
    }

    function spawnAlongPath(path, color, speed, count) {
      for (let i = 0; i < count; i++) {
        particles.push({
          path,
          t: i / count,
          color,
          speed: speed * (0.85 + (i % 5) * 0.04),
          r: 1.6 + (i % 3) * 0.6,
        });
      }
    }

    function resync() {
      particles.length = 0;
      const st = stateProvider() || {};
      const pts = st.points || {};
      const reduced = C.prefersReducedMotion();
      if (reduced) return;
      const designFan = st.topology?.design?.fan_m3s || 7.2;
      const designPump = st.topology?.design?.pump_m3s || 0.012;
      const rect = svg.getBoundingClientRect();
      const vb = svg.viewBox.baseVal;
      const sx = rect.width / vb.width;
      const sy = rect.height / vb.height;
      buildClip(vb, sx, sy);
      svg.querySelectorAll(".pipe-hit").forEach((path) => {
        const norm = pathNormFlow(path, pts, st, designFan, designPump);
        const tempRole = path.dataset.tempRole;
        const temp = tempRole ? C.pointValue(pts, { role: tempRole }) : 20;
        const color = C.tempColorC(temp || 20);
        const n = Math.floor(6 + norm * 16);
        spawnAlongPath(path, color, 0.00035 + norm * 0.0016, n);
      });
    }

    function drawParticle(pt, p, vb, sx, sy) {
      const x = (pt.x - vb.x) * sx;
      const y = (pt.y - vb.y) * sy;
      if (!insideCorridor(x, y)) return;
      ctx.save();
      ctx.shadowBlur = 4;
      ctx.shadowColor = p.color;
      ctx.fillStyle = p.color;
      ctx.beginPath();
      ctx.arc(x, y, p.r, 0, Math.PI * 2);
      ctx.fill();
      ctx.shadowBlur = 0;
      ctx.fillStyle = "#f8fafc";
      ctx.globalAlpha = 0.55;
      ctx.beginPath();
      ctx.arc(x, y, Math.max(0.8, p.r * 0.45), 0, Math.PI * 2);
      ctx.fill();
      ctx.globalAlpha = 1;
      ctx.restore();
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
      if (!clipPaths.length) buildClip(vb, sx, sy);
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
          drawParticle(pt, p, vb, sx, sy);
        });
      }
      raf = requestAnimationFrame(frame);
    }

    resync();
    window.addEventListener("resize", () => {
      clipPaths = [];
      resync();
    });
    raf = requestAnimationFrame(frame);
    return {
      refresh() {
        resync();
      },
      stop() {
        cancelAnimationFrame(raf);
      },
    };
  }

  window.VibeSchematic = { renderTopology, startParticles };
})();