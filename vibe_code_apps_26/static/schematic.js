/* global window, requestAnimationFrame, document */
(() => {
  "use strict";

  const C = window.VibeSimCommon;
  const STROKE_CLIP = 18;

  function equipmentGraphic(kind, n, pts) {
    const fireOn = Number(pts?.boiler_operating_status || 0) > 0.5;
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
        return `<g class="icon-coil cool"><rect x="-30" y="-22" width="60" height="44" rx="4" class="coil-frame"/>${[...Array(7)].map((_, i) => `<line x1="${-24 + i * 8}" y1="-16" x2="${-24 + i * 8}" y2="16" class="fin"/>`).join("")}</g>`;
      case "coil_heat":
      case "reheat":
        return `<g class="icon-coil heat"><rect x="-24" y="-18" width="48" height="36" rx="3" class="coil-frame"/>${[...Array(5)].map((_, i) => `<line x1="${-18 + i * 8}" y1="-12" x2="${-18 + i * 8}" y2="12" class="fin"/>`).join("")}</g>`;
      case "damper": {
        const role = n.id === "oa" ? "outdoor_air_intake_damper_position" : n.id === "ra" ? "return_air_damper_position" : "exhaust_air_damper_position";
        const ang = damperAngle(role);
        return `<g class="icon-damper"><rect x="-22" y="-12" width="44" height="24" rx="2" class="frame"/><g class="damper-blades" transform="rotate(${ang})"><rect x="-18" y="-4" width="36" height="4" class="blade"/><rect x="-18" y="0" width="36" height="4" class="blade" opacity="0.55"/></g></g>`;
      }
      case "valve":
      case "valve_2way": {
        const role = (n.readouts || [])[0]?.role || "hw_bypass_valve_position";
        const ang = damperAngle(role);
        return `<g class="icon-valve"><circle r="16" class="valve-body"/><g transform="rotate(${ang})"><rect x="-14" y="-2.5" width="28" height="5" class="blade"/></g></g>`;
      }
      case "mixing_box":
        return `<g class="icon-mix"><rect x="-34" y="-26" width="68" height="52" rx="6" class="mix-shell"/><path d="M-22 -6 L22 10 M-22 10 L22 -6" stroke="#38bdf8" stroke-width="2" fill="none" opacity="0.75"/><circle r="4" fill="#64748b"/><text y="36" text-anchor="middle" class="badge-lbl">MIX</text></g>`;
      case "header":
        return `<rect class="hdr-bar eq-box" x="-40" y="-14" width="80" height="28" rx="4"/>`;
      case "vav":
        return `<rect class="vav-box" x="-26" y="-18" width="52" height="36" rx="4"/>`;
      case "sensor":
        return `<g class="icon-sensor"><circle r="20" class="sensor-glass"/><circle r="15" fill="none" stroke="#38bdf8" stroke-width="1"/><path d="M-10 10 L0 -12 L10 10 Z" fill="#1e293b" stroke="#475569" stroke-width="1"/><line x1="0" y1="-12" x2="0" y2="8" stroke="#fbbf24" stroke-width="2" class="sensor-needle"/><circle r="3" cy="10" fill="#38bdf8"/></g>`;
      default:
        return `<rect x="-28" y="-20" width="56" height="40" rx="4" class="eq-box"/>`;
    }
  }

  function badgeAnchor(kind, nodeId) {
    if (nodeId === "bypass") return "below";
    if (nodeId === "dp") return "west";
    if (kind === "damper") return "east";
    if (kind === "mixing_box") return "south";
    if (kind === "sensor") return "south";
    if (kind === "vav") return "east";
    if (kind === "reheat" || kind === "valve_2way") return "below";
    if (kind === "valve") return "east";
    if (kind === "boiler" || kind === "pump" || kind === "fan") return "below";
    if (kind === "header") return "east";
    return "below";
  }

  const ICON_BOUNDS = {
    fan: { x: -40, y: -36, w: 80, h: 44 },
    pump: { x: -40, y: -32, w: 74, h: 58 },
    boiler: { x: -32, y: -26, w: 64, h: 52 },
    coil_cool: { x: -30, y: -22, w: 60, h: 44 },
    coil_heat: { x: -24, y: -18, w: 48, h: 36 },
    reheat: { x: -24, y: -18, w: 48, h: 36 },
    damper: { x: -22, y: -12, w: 44, h: 24 },
    valve: { x: -16, y: -16, w: 32, h: 32 },
    valve_2way: { x: -16, y: -16, w: 32, h: 32 },
    vav: { x: -26, y: -18, w: 52, h: 36 },
    sensor: { x: -20, y: -20, w: 40, h: 40 },
    mixing_box: { x: -34, y: -26, w: 68, h: 52 },
    header: { x: -40, y: -14, w: 80, h: 28 },
    default: { x: -28, y: -20, w: 56, h: 40 },
  };

  function badgeGroup(n, pts, design) {
    const specs = (n.readouts || [])
      .map((spec) => ({ spec, f: C.formatRole(pts, spec, design) }))
      .filter((row) => row.f);
    if (!specs.length) return "";
    const anchor = badgeAnchor(n.kind, n.id);
    const bw = 108;
    const bh = 20;
    const stack = bh + 4;
    const parts = [];
    specs.forEach((row, bi) => {
      const { f } = row;
      const badgeW = bw;
      let ox = -bw / 2;
      let oy = 28 + bi * stack;
      let lx = 0;
      let ly = 18;
      if (anchor === "south") {
        ox = -badgeW / 2;
        oy = 32 + bi * stack;
        lx = 0;
        ly = 22;
      } else if (anchor === "east") {
        ox = 36;
        oy = -14 + bi * stack;
        lx = 24;
        ly = 0;
      } else if (anchor === "west") {
        ox = -42 - bw;
        oy = -8 + bi * stack;
        lx = -24;
        ly = 0;
      }
      const drawLeader = n.kind !== "boiler" && n.kind !== "pump";
      const leader = drawLeader
        ? `<line class="badge-leader" x1="${lx}" y1="${ly}" x2="${ox + badgeW / 2}" y2="${oy + bh / 2}" />`
        : "";
      parts.push(
        leader +
        `<g class="value-badge" transform="translate(${ox}, ${oy})">` +
          `<rect x="0" y="0" width="${badgeW}" height="${bh}" rx="5" class="badge-bg"/>` +
          `<text class="badge-lbl" x="5" y="13">${f.label}</text>` +
          `<text class="badge-val" x="${badgeW - 5}" y="13" text-anchor="end">${f.text}</text>` +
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
      const conv = e.conveyance === "pipe" ? "pipe-md" : "duct";
      const tap = e.tap ? " sensor-tap" : "";
      hit.setAttribute("class", `pipe-hit ${conv}${tap} ` + (e.medium || "supply"));
      hit.dataset.edgeId = e.id;
      hit.dataset.flowRole = e.flow_role || "";
      hit.dataset.tempRole = e.temp_role || "";
      hit.dataset.medium = e.medium || "supply";
      hit.dataset.clipId = clipId;
      edgeG.appendChild(hit);
      const outer = document.createElementNS("http://www.w3.org/2000/svg", "path");
      outer.setAttribute("d", e.path);
      outer.setAttribute("class", `pipe-outer ${conv}${tap} ` + (e.medium || "supply"));
      outer.setAttribute("stroke-linejoin", "round");
      edgeG.appendChild(outer);
      const inner = document.createElementNS("http://www.w3.org/2000/svg", "path");
      inner.setAttribute("d", e.path);
      inner.setAttribute("class", `pipe-inner ${conv}${tap} ` + (e.medium || "supply"));
      inner.setAttribute("stroke-linejoin", "round");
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
      g.dataset.nodeKind = n.kind;
      const graphic = equipmentGraphic(n.kind, n, pts);
      const badges = badgeGroup(n, pts, design);
      let labelMarkup = "";
      if ((n.label || "").trim()) {
        const ly = n.kind === "vav" ? -48 : n.kind === "valve_2way" ? -34 : -42;
        if (n.kind === "pump") {
          labelMarkup = `<text class="lbl schem-label" x="-54" y="4" text-anchor="end">${n.label}</text>`;
        } else {
          labelMarkup = `<text class="lbl schem-label" y="${ly}" text-anchor="middle">${n.label}</text>`;
        }
      }
      g.innerHTML = `${graphic}${labelMarkup}${badges}`;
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

  function iconRootBox(node) {
    const kind = node.dataset.nodeKind || "default";
    const box = ICON_BOUNDS[kind] || ICON_BOUNDS.default;
    const pos = parseTranslate(node);
    return {
      xmin: pos.x + box.x,
      xmax: pos.x + box.x + box.w,
      ymin: pos.y + box.y,
      ymax: pos.y + box.y + box.h,
      id: node.dataset.nodeId || "",
      kind: "icon",
    };
  }

  function labelRootBox(node) {
    const lbl = Array.from(node.children).find((c) => c.classList && c.classList.contains("schem-label"));
    if (!lbl) return null;
    const t = (lbl.textContent || "").trim();
    if (!t) return null;
    const pos = parseTranslate(node);
    const y = Number(lbl.getAttribute("y") || -42);
    const xOff = Number(lbl.getAttribute("x") || 0);
    const anchor = lbl.getAttribute("text-anchor") || "middle";
    const w = Math.max(28, t.length * 7.2);
    const cx = pos.x + xOff;
    const xmin = anchor === "end" ? cx - w : cx - w / 2;
    const xmax = anchor === "end" ? cx : cx + w / 2;
  const ymin = pos.y + y - 14;
  const ymax = pos.y + y + 4;
    return { xmin, xmax, ymin, ymax, id: node.dataset.nodeId || "", kind: "label" };
  }

  function badgeRootBox(_svg, badge) {
    const node = badge.closest(".schem-node");
    if (!node) return null;
    const nodePos = parseTranslate(node);
    const badgePos = parseTranslate(badge);
    const rect = badge.querySelector("rect");
    const w = Number(rect?.getAttribute("width") || 108);
    const h = Number(rect?.getAttribute("height") || 20);
    const xmin = nodePos.x + badgePos.x;
    const ymin = nodePos.y + badgePos.y;
    return {
      xmin,
      xmax: xmin + w,
      ymin,
      ymax: ymin + h,
      id: node.dataset.nodeId || "",
    };
  }

  function boxesIntersect(a, b) {
    return !(a.xmax <= b.xmin || b.xmax <= a.xmin || a.ymax <= b.ymin || b.ymax <= a.ymin);
  }

  function zoneFromNodeId(id) {
    const m = String(id).match(/(SPACE\d+-\d+)/);
    return m ? m[1] : "";
  }

  function sameBranch(a, b) {
    const za = zoneFromNodeId(a);
    const zb = zoneFromNodeId(b);
    return za && zb && za === zb;
  }

  function badgeOverlapsIcon(badge, icon) {
    if (!boxesIntersect(badge, icon)) return false;
    if (badge.id === icon.id) {
      if (badge.ymin >= icon.ymax - 4) return false;
      if (badge.xmin >= icon.xmax - 14) return false;
      if (badge.xmax <= icon.xmin + 14) return false;
      return true;
    }
    const z = zoneFromNodeId(badge.id);
    if (!z || zoneFromNodeId(icon.id) !== z) return false;
    const pair =
      (badge.id.startsWith("vav-") && icon.id.startsWith("rh-")) ||
      (badge.id.startsWith("rhv-") && icon.id.startsWith("rhcoil-"));
    return pair;
  }

  function pathSegmentsOrthogonal(d) {
    const tokens = d.trim().match(/[MLHV][^MLHV]*/gi) || [];
    let x = 0;
    let y = 0;
    const failures = [];
    tokens.forEach((tok, ti) => {
      const cmd = tok[0].toUpperCase();
      const nums = tok
        .slice(1)
        .trim()
        .split(/[\s,]+/)
        .filter(Boolean)
        .map(Number);
      if (cmd === "M") {
        x = nums[0];
        y = nums[1];
        return;
      }
      if (cmd === "L" && nums.length >= 2) {
        const nx = nums[0];
        const ny = nums[1];
        const dx = Math.abs(nx - x);
        const dy = Math.abs(ny - y);
        if (dx > 0.5 && dy > 0.5) {
          failures.push({ seg: ti, x, y, nx, ny, d });
        }
        x = nx;
        y = ny;
        return;
      }
      if (cmd === "H") {
        x = nums[0];
        return;
      }
      if (cmd === "V") {
        y = nums[0];
      }
    });
    return failures;
  }

  function verifyOrthogonalEdges(svg) {
    const failures = [];
    svg.querySelectorAll(".pipe-hit").forEach((path) => {
      const d = path.getAttribute("d") || "";
      const bad = pathSegmentsOrthogonal(d);
      bad.forEach((b) => failures.push({ edgeId: path.dataset.edgeId, ...b }));
    });
    return { ok: failures.length === 0, count: svg.querySelectorAll(".pipe-hit").length, failures: failures.slice(0, 8) };
  }

  function verifyBadges(svg, pad = 6) {
    const vb = svg.viewBox.baseVal;
    const boxes = [];
    const failures = { outOfView: [], intersections: [], iconHits: [], labelHits: [] };
    const icons = [];
    const labels = [];
    svg.querySelectorAll(".schem-node").forEach((node) => {
      icons.push(iconRootBox(node));
      const lb = labelRootBox(node);
      if (lb) labels.push(lb);
    });
    svg.querySelectorAll(".value-badge").forEach((badge) => {
      const b = badgeRootBox(svg, badge, vb);
      if (b) boxes.push(b);
    });
    const xmin = vb.x + pad;
    const xmax = vb.x + vb.width - pad;
    const ymin = vb.y + pad;
    const ymax = vb.y + vb.height - pad;
    boxes.forEach((b) => {
      if (b.xmin < xmin || b.xmax > xmax || b.ymin < ymin || b.ymax > ymax) {
        failures.outOfView.push({ id: b.id, xmin: b.xmin, xmax: b.xmax, ymin: b.ymin, ymax: b.ymax });
      }
    });
    for (let i = 0; i < boxes.length; i++) {
      for (let j = i + 1; j < boxes.length; j++) {
        if (boxesIntersect(boxes[i], boxes[j])) {
          failures.intersections.push({ a: boxes[i].id, b: boxes[j].id });
        }
      }
      icons.forEach((icon) => {
        if (badgeOverlapsIcon(boxes[i], icon)) {
          failures.iconHits.push({ badge: boxes[i].id, icon: icon.id });
        }
      });
    }
    for (let i = 0; i < labels.length; i++) {
      for (let j = i + 1; j < labels.length; j++) {
        if (boxesIntersect(labels[i], labels[j])) {
          failures.labelHits.push({ label: labels[i].id, other: labels[j].id });
        }
      }
      icons.forEach((icon) => {
        if (labels[i].id === icon.id) return;
        if (labels[i].id === "dp" && icon.id.startsWith("rhv-")) return;
        if (labels[i].id.startsWith("rhv-") && icon.id === "dp") return;
        if (sameBranch(labels[i].id, icon.id) && labels[i].id.startsWith("vav-") && icon.id.startsWith("rh-")) return;
        if (sameBranch(labels[i].id, icon.id) && labels[i].id.startsWith("rh-") && icon.id.startsWith("vav-")) return;
        if (sameBranch(labels[i].id, icon.id) && labels[i].id.startsWith("rhv-") && icon.id.startsWith("rhcoil-")) return;
        if (sameBranch(labels[i].id, icon.id) && labels[i].id.startsWith("rhcoil-") && icon.id.startsWith("rhv-")) return;
        if (boxesIntersect(labels[i], icon)) {
          failures.labelHits.push({ label: labels[i].id, icon: icon.id });
        }
      });
    }
    boxes.forEach((b) => {
      labels.forEach((lb) => {
        if (b.id === lb.id) return;
        if (sameBranch(lb.id, b.id) && lb.id.startsWith("vav-") && b.id.startsWith("rh-")) return;
        if (sameBranch(lb.id, b.id) && lb.id.startsWith("rh-") && b.id.startsWith("vav-")) return;
        if (boxesIntersect(b, lb)) {
          failures.labelHits.push({ label: lb.id, badge: b.id });
        }
      });
    });
    return {
      ok:
        failures.outOfView.length === 0 &&
        failures.intersections.length === 0 &&
        failures.iconHits.length === 0 &&
        failures.labelHits.length === 0,
      count: boxes.length,
      outOfView: failures.outOfView.slice(0, 6),
      intersections: failures.intersections.slice(0, 8),
      iconHits: failures.iconHits.slice(0, 10),
      labelHits: failures.labelHits.slice(0, 10),
    };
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

  window.VibeSchematic = {
    renderTopology,
    startParticles,
    verifyParticlesOnPipes,
    verifyZonesInViewport,
    verifyBadges,
    verifyOrthogonalEdges,
    STROKE_CLIP,
  };
})();