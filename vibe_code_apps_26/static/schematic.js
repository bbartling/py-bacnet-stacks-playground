/* global window, requestAnimationFrame */
(() => {
  "use strict";

  const C = window.VibeSimCommon;

  function roleValue(pts, role) {
    if (!pts) return null;
    if (pts[role] != null) return pts[role];
    const hit = Object.keys(pts).find((k) => k.startsWith(role));
    return hit ? pts[hit] : null;
  }

  function nodeGlow(kind, active) {
    if (!active) return "";
    if (kind === "fan" || kind === "pump") return "state-live";
    if (kind === "boiler") return "state-heat";
    if (kind === "coil_cool") return "state-cool";
    return "state-live";
  }

  function renderTopology(svg, topo, pts) {
    if (!svg || !topo) return;
    const vb = topo.viewBox || "0 0 980 420";
    svg.setAttribute("viewBox", vb);
    svg.innerHTML = "";
    const defs = document.createElementNS("http://www.w3.org/2000/svg", "defs");
    defs.innerHTML =
      '<filter id="glow-good"><feGaussianBlur stdDeviation="2.2" result="b"/><feMerge><feMergeNode in="b"/><feMergeNode in="SourceGraphic"/></feMerge></filter>';
    svg.appendChild(defs);

    const edgeG = document.createElementNS("http://www.w3.org/2000/svg", "g");
    edgeG.setAttribute("class", "schem-edges");
    (topo.edges || []).forEach((e) => {
      const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
      p.setAttribute("d", e.path);
      p.setAttribute("class", "pipe " + (e.medium || "supply"));
      p.dataset.edgeId = e.id;
      p.dataset.flowRole = e.flow_role || "";
      p.dataset.tempRole = e.temp_role || "";
      edgeG.appendChild(p);
    });
    svg.appendChild(edgeG);

    const nodeG = document.createElementNS("http://www.w3.org/2000/svg", "g");
    (topo.nodes || []).forEach((n) => {
      const g = document.createElementNS("http://www.w3.org/2000/svg", "g");
      g.setAttribute("class", "schem-node " + nodeGlow(n.kind, true));
      g.setAttribute("transform", `translate(${n.x}, ${n.y})`);
      g.dataset.nodeId = n.id;
      let shape = "";
      const w = n.kind === "fan" || n.kind === "pump" ? 36 : 28;
      if (n.kind === "fan" || n.kind === "pump") {
        shape = `<circle class="rotor-shell" r="${w}" /><g class="rotor" data-spin="${n.kind}"><line x1="-16" y1="0" x2="16" y2="0" stroke-width="3"/><line x1="0" y1="-16" x2="0" y2="16" stroke-width="3"/></g>`;
      } else if (n.kind === "damper" || n.kind === "valve" || n.kind === "valve_2way") {
        const stroke = n.kind === "valve_2way" ? 70 : 55;
        shape = `<rect class="damper-blade" x="-14" y="-8" width="28" height="16" transform="rotate(${stroke})"/><line x1="-18" y1="0" x2="18" y2="0" class="damper-frame"/>`;
      } else {
        shape = `<rect class="eq-box" x="${-w / 2}" y="${-w / 2}" width="${w}" height="${w}" rx="4"/>`;
      }
      const badge = (n.roles || [])
        .map((r) => {
          const v = roleValue(pts, r.split("@")[0]);
          if (v == null) return "";
          let txt = typeof v === "number" ? v.toFixed(1) : String(v);
          if (r.includes("temperature")) txt = C.fmtTemp(v);
          else if (r.includes("volume_flow") || r === "hw_loop_flow_m3s") txt = r.includes("hw") ? C.fmtFlowLs(v) : C.fmtFlowM3s(v);
          else if (r.includes("pressure") || r.includes("static")) txt = C.fmtPress(v);
          else if (r.includes("command") || r.includes("position") || r.includes("damper")) txt = (v <= 1.05 ? v * 100 : v).toFixed(0) + "%";
          return `<tspan class="badge-line">${txt}</tspan>`;
        })
        .join("");
      g.innerHTML = `${shape}<text class="lbl" y="${w + 10}" text-anchor="middle">${n.label}</text><text class="live-val badge" y="${w + 22}" text-anchor="middle">${badge}</text>`;
      nodeG.appendChild(g);
    });
    svg.appendChild(nodeG);
  }

  function startParticles(canvas, svg, stateProvider) {
    const ctx = canvas.getContext("2d");
    const particles = [];
    let raf = 0;
    let last = performance.now();

    function spawnAlongPath(path, color, speed) {
      const len = path.getTotalLength();
      for (let i = 0; i < 5; i++) {
        particles.push({ path, t: Math.random(), color, speed: speed * (0.7 + Math.random() * 0.6), r: 2 + Math.random() * 2 });
      }
    }

    function resync() {
      particles.length = 0;
      const st = stateProvider() || {};
      const pts = st.points || {};
      const reduced = C.prefersReducedMotion();
      svg.querySelectorAll(".schem-edges path").forEach((path) => {
        const fr = path.dataset.flowRole;
        let flow = fr ? roleValue(pts, fr) : 0.5;
        if (flow == null) flow = 0.35;
        const norm = Math.min(1.5, Math.max(0.05, Number(flow) / (fr && fr.includes("hw") ? 0.012 : 3.5)));
        const tempRole = path.dataset.tempRole;
        const temp = tempRole ? roleValue(pts, tempRole.split("@")[0]) : 20;
        const color = C.tempColorC(temp);
        if (!reduced) spawnAlongPath(path, color, 0.0008 + norm * 0.0025);
      });
    }

    function frame(now) {
      const dt = Math.min(32, now - last);
      last = now;
      const st = stateProvider() || {};
      const cmd = st.domain === "waterside" ? st.points?.pump_command || 0.5 : st.points?.supply_fan_command || 0.5;
      ctx.clearRect(0, 0, canvas.width, canvas.height);
      const reduced = C.prefersReducedMotion();
      svg.querySelectorAll(".rotor").forEach((rot) => {
        if (reduced) rot.style.transform = "rotate(0deg)";
        else rot.style.transform = `rotate(${(now * 0.12 * cmd) % 360}deg)`;
      });
      if (!reduced) {
        particles.forEach((p) => {
          p.t += p.speed * dt;
          if (p.t > 1) p.t -= 1;
          const pt = p.path.getPointAtLength(p.t * p.path.getTotalLength());
          const rect = svg.getBoundingClientRect();
          const vb = svg.viewBox.baseVal;
          const sx = canvas.width / vb.width;
          const sy = canvas.height / vb.height;
          ctx.beginPath();
          ctx.fillStyle = p.color;
          ctx.arc(pt.x * sx, pt.y * sy, p.r, 0, Math.PI * 2);
          ctx.fill();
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

  window.VibeSchematic = { renderTopology, startParticles, roleValue };
})();