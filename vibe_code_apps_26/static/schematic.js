/* global window, requestAnimationFrame, document */
(() => {
  "use strict";

  const C = window.VibeSimCommon;
  const STROKE_CLIP = 14;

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
        return `<g class="icon-fan"><circle class="volute" r="40" /><g class="rotor" data-spin="fan"><path d="M-26 0 L26 0 M0 -26 L0 26" stroke-width="4" class="blade"/><path d="M-18 -18 L18 18 M18 -18 L-18 18" stroke-width="2" class="blade2"/></g><circle r="7" class="hub"/></g>`;
      case "pump":
        return `<g class="icon-pump"><path d="M-40 -20 Q-10 -38 34 -16 L34 16 Q-10 38 -40 20 Z" class="volute"/><g class="rotor" data-spin="pump"><circle r="14" class="impeller"/><path d="M-14 0 L14 0 M0 -14 L0 14" stroke-width="3"/></g></g>`;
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
      '<filter id="glow-good"><feGaussianBlur stdDeviation="3" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter><filter id="glow-soft"><feGaussianBlur stdDeviation="6" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter><filter id="particle-glow"><feGaussianBlur stdDeviation="1.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>';
    svg.appendChild(defs);

    const SCALE = Number(topo.layoutScale || 1);
    const content = document.createElementNS("http://www.w3.org/2000/svg", "g");
    content.setAttribute("class", "schem-content");
    if (SCALE !== 1) {
      const vbParts = (topo.viewBox || "0 0 1280 480").split(/\s+/).map(Number);
      const cx = vbParts[0] + vbParts[2] / 2;
      const cy = vbParts[1] + vbParts[3] / 2;
      content.setAttribute("transform", `translate(${cx} ${cy}) scale(${SCALE}) translate(${-cx} ${-cy})`);
    }
    svg.appendChild(content);

    const edgeG = document.createElementNS("http://www.w3.org/2000/svg", "g");
    edgeG.setAttribute("class", "schem-edges");
    (topo.edges || []).forEach((e) => {
      const clipId = `clip-${e.id}`;
      const clip = document.createElementNS("http://www.w3.org/2000/svg", "clipPath");
      clip.setAttribute("id", clipId);
      clip.setAttribute("clipPathUnits", "userSpaceOnUse");
      const clipPath = document.createElementNS("http://www.w3.org/2000/svg", "path");
      clipPath.setAttribute("d", e.path);
      clipPath.setAttribute("fill", "none");
      clipPath.setAttribute("stroke", "#000");
      clipPath.setAttribute("stroke-width", String(STROKE_CLIP));
      clipPath.setAttribute("stroke-linecap", "round");
      clipPath.setAttribute("stroke-linejoin", "round");
      clip.appendChild(clipPath);
      defs.appendChild(clip);

      const hit = document.createElementNS("http://www.w3.org/2000/svg", "path");
      hit.setAttribute("d", e.path);
      hit.setAttribute("class", "pipe-hit " + (e.medium || "supply"));
      hit.dataset.edgeId = e.id;
      hit.dataset.flowRole = e.flow_role || "";
      hit.dataset.tempRole = e.temp_role || "";
      hit.dataset.medium = e.medium || "supply";
      hit.dataset.clipId = clipId;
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
    content.appendChild(edgeG);

    const partRoot = document.createElementNS("http://www.w3.org/2000/svg", "g");
    partRoot.setAttribute("class", "schem-particles");
    partRoot.setAttribute("pointer-events", "none");
    content.appendChild(partRoot);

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
    content.appendChild(nodeG);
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

  function distToPath(path, x, y) {
    const len = path.getTotalLength();
    let best = Infinity;
    for (let d = 0; d <= len; d += Math.max(1.5, len / 180)) {
      const p = path.getPointAtLength(d);
      const dx = p.x - x;
      const dy = p.y - y;
      best = Math.min(best, Math.hypot(dx, dy));
    }
    return best;
  }

  function parseTranslate(g) {
    const tf = g.getAttribute("transform") || "";
    const m = tf.match(/translate\(\s*([-\d.]+)(?:[\s,]+([-\d.]+))?/);
    return { x: m ? Number(m[1]) : 0, y: m ? Number(m[2] || 0) : 0 };
  }

  function verifyZonesInViewport(svg, pad = 52) {
    const vb = svg.viewBox.baseVal;
    const xmin = vb.x + pad;
    const xmax = vb.x + vb.width - pad;
    const ymin = vb.y + pad;
    const ymax = vb.y + vb.height - pad;
    const zoneSel = ".schem-node[data-node-id^='vav-'], .schem-node[data-node-id^='rhv-']";
    const failures = [];
    svg.querySelectorAll(zoneSel).forEach((g) => {
      const { x, y } = parseTranslate(g);
      if (x < xmin || x > xmax || y < ymin || y > ymax) failures.push({ id: g.dataset.nodeId, x, y });
    });
    return { ok: failures.length === 0, count: svg.querySelectorAll(zoneSel).length, failures };
  }

  function verifyParticlesOnPipes(svg, maxDist = STROKE_CLIP / 2 + 4) {
    const hits = Array.from(svg.querySelectorAll(".pipe-hit"));
    const circles = Array.from(svg.querySelectorAll("circle.flow-particle"));
    const failures = [];
    circles.forEach((c) => {
      const x = Number(c.getAttribute("cx"));
      const y = Number(c.getAttribute("cy"));
      const edgeId = c.closest(".particle-lane")?.dataset?.edgeId;
      const path = edgeId ? hits.find((h) => h.dataset.edgeId === edgeId) : null;
      if (!path) {
        failures.push({ edgeId, x, y, reason: "no-path" });
        return;
      }
      const d = distToPath(path, x, y);
      if (d > maxDist) failures.push({ edgeId, x, y, dist: d });
    });
    return { ok: failures.length === 0, count: circles.length, maxDist, failures: failures.slice(0, 8) };
  }

  function startParticles(svg, stateProvider) {
    const particles = [];
    let raf = 0;
    let last = performance.now();

    function clearLanes() {
      particles.length = 0;
      const root = svg.querySelector(".schem-particles");
      if (root) root.innerHTML = "";
    }

    function resync() {
      clearLanes();
      const st = stateProvider() || {};
      const pts = st.points || {};
      if (C.prefersReducedMotion()) return;
      const designFan = st.topology?.design?.fan_m3s || 7.2;
      const designPump = st.topology?.design?.pump_m3s || 0.012;
      const root = svg.querySelector(".schem-particles");
      if (!root) return;

      svg.querySelectorAll(".pipe-hit").forEach((path) => {
        const norm = pathNormFlow(path, pts, st, designFan, designPump);
        const tempRole = path.dataset.tempRole;
        const temp = tempRole ? C.pointValue(pts, { role: tempRole }) : 20;
        const color = C.tempColorC(temp || 20);
        const n = Math.floor(6 + norm * 18);
        const clipId = path.dataset.clipId;
        const lane = document.createElementNS("http://www.w3.org/2000/svg", "g");
        lane.setAttribute("class", "particle-lane");
        lane.dataset.edgeId = path.dataset.edgeId || "";
        if (clipId) lane.setAttribute("clip-path", `url(#${clipId})`);

        for (let i = 0; i < n; i++) {
          const circle = document.createElementNS("http://www.w3.org/2000/svg", "circle");
          circle.setAttribute("class", "flow-particle");
          circle.setAttribute("r", String(1.6 + (i % 3) * 0.7));
          circle.setAttribute("fill", color);
          circle.setAttribute("filter", "url(#particle-glow)");
          lane.appendChild(circle);
          particles.push({
            el: circle,
            path,
            t: i / n,
            speed: (0.00032 + norm * 0.0015) * (0.9 + (i % 4) * 0.05),
          });
        }
        root.appendChild(lane);
      });
    }

    function frame(now) {
      const dt = Math.min(32, now - last);
      last = now;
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
      const reduced = C.prefersReducedMotion();
      svg.querySelectorAll(".rotor").forEach((rot) => {
        rot.setAttribute("transform", reduced ? "rotate(0)" : `rotate(${(now * 0.15 * cmd) % 360})`);
      });
      if (!reduced) {
        particles.forEach((p) => {
          p.t += p.speed * dt;
          if (p.t > 1) p.t -= 1;
          const len = p.path.getTotalLength();
          const pt = p.path.getPointAtLength(p.t * len);
          p.el.setAttribute("cx", String(pt.x));
          p.el.setAttribute("cy", String(pt.y));
        });
      }
      raf = requestAnimationFrame(frame);
    }

    resync();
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

  window.VibeSchematic = { renderTopology, startParticles, verifyParticlesOnPipes, verifyZonesInViewport, STROKE_CLIP };
})();