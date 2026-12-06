/* Copyright 2026 AshleySama
 * SPDX-License-Identifier: Apache-2.0 */
// ---------- 知识图谱 ----------
// 基于 Canvas 的轻量力导向图：节点=笔记+标签，边=标签归属+[[双链]]。
// 优化：动态分类调色板、聚类预热布局、自动适配视口、零重叠胶囊标签、悬停 1-hop 聚光灯、画布平移与详情浮卡。

const GRAPH_MIN_SCALE = 0.35;
const GRAPH_MAX_SCALE = 2.8;

const CLASSIC_CATEGORY_COLORS = {
  "技术": "#0F94A6",
  "工作": "#D97736",
  "学习": "#7C5CFA",
  "生活": "#2E9E6E",
  "灵感": "#D94E82",
  "其他": "#64748B",
};

const DYNAMIC_CATEGORY_PALETTE = [
  "#0F94A6", // 青碧
  "#4F6BED", // 靛蓝
  "#D97736", // 琥珀橙
  "#8B5CF6", // 紫罗兰
  "#D94E82", // 玫瑰红
  "#0284C7", // 天青蓝
  "#B5812B", // 鎏金褐
  "#14A38B", // 翠青
  "#6366F1", // 蓝紫
  "#C25B7C", // 绛粉
];

const graph = {
  canvas: null,
  ctx: null,
  rawNodes: [],
  rawEdges: [],
  nodes: [],
  edges: [],
  nodeMap: {},
  adjMap: new Map(),
  edgeStats: new Map(),
  categories: [],
  categoryColors: {},
  rafId: null,
  dragNode: null,
  dragStartX: 0,
  dragStartY: 0,
  dragMoved: false,
  isPanning: false,
  panStartX: 0,
  panStartY: 0,
  panOriginX: 0,
  panOriginY: 0,
  hoverNode: null,
  lockedNode: null,
  scale: 1,
  offsetX: 0,
  offsetY: 0,
  width: 0,
  height: 0,
  running: false,
  bound: false,
  alpha: 0,
  layoutSeed: 0,
  searchTerm: "",
  showIsolated: true,
  showTags: true,
  showBroken: false,
  category: "",
  toolbarBound: false,
  requestId: 0,
  userTransformed: false,
};

function graphEscapeHtml(value) {
  return String(value == null ? "" : value)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function graphNodeCategory(node) {
  const raw = String(node?.category || "").trim();
  return raw || "其他";
}

function buildCategoryPalette() {
  const counts = new Map();
  for (const node of graph.rawNodes) {
    if (node.type !== "note") continue;
    const cat = graphNodeCategory(node);
    counts.set(cat, (counts.get(cat) || 0) + 1);
  }
  const names = [...counts.keys()].sort((a, b) => {
    const aOther = a === "其他" || a === "未分类";
    const bOther = b === "其他" || b === "未分类";
    if (aOther !== bOther) return aOther ? 1 : -1;
    return a.localeCompare(b, "zh-CN", { numeric: true });
  });
  const colors = {};
  let paletteIdx = 0;
  for (const name of names) {
    if (Object.hasOwn(CLASSIC_CATEGORY_COLORS, name)) {
      colors[name] = CLASSIC_CATEGORY_COLORS[name];
    } else {
      colors[name] = DYNAMIC_CATEGORY_PALETTE[paletteIdx % DYNAMIC_CATEGORY_PALETTE.length];
      paletteIdx += 1;
    }
  }
  graph.categories = names;
  graph.categoryColors = colors;
}

function nodeColor(node, theme) {
  if (node.type === "tag") return theme?.isDark ? "#34D399" : "#10B981";
  if (node.type === "broken") return "#EF4444";
  const cat = graphNodeCategory(node);
  return graph.categoryColors[cat] || CLASSIC_CATEGORY_COLORS[cat] || "#0F94A6";
}

function parseHexColor(hex) {
  const cleaned = String(hex || "").replace("#", "");
  if (cleaned.length !== 6) return { r: 15, g: 148, b: 166 };
  return {
    r: parseInt(cleaned.slice(0, 2), 16) || 0,
    g: parseInt(cleaned.slice(2, 4), 16) || 0,
    b: parseInt(cleaned.slice(4, 6), 16) || 0,
  };
}

function mixHexColor(hex, target, ratio) {
  const a = parseHexColor(hex);
  const b = parseHexColor(target);
  const r = Math.round(a.r + (b.r - a.r) * ratio);
  const g = Math.round(a.g + (b.g - a.g) * ratio);
  const bl = Math.round(a.b + (b.b - a.b) * ratio);
  return `rgb(${r}, ${g}, ${bl})`;
}

function hexWithAlpha(hex, alpha) {
  const { r, g, b } = parseHexColor(hex);
  return `rgba(${r}, ${g}, ${b}, ${alpha})`;
}

function getGraphTheme() {
  const root = document.documentElement;
  const dialog = $("#graph-dialog");
  const rootStyle = getComputedStyle(root);
  const dialogStyle = dialog ? getComputedStyle(dialog) : rootStyle;
  const scheme = (rootStyle.colorScheme || "").toLowerCase();
  const isDark = scheme.includes("dark") || root.dataset.theme === "midnight-focus";
  const text = (dialogStyle.getPropertyValue("--text") || "").trim() || (isDark ? "#EEF2F7" : "#183039");
  const textSoft = (dialogStyle.getPropertyValue("--text-soft") || "").trim() || (isDark ? "#A9B5C7" : "#536B70");
  const accent = (dialogStyle.getPropertyValue("--accent") || "").trim() || "#1F8EA0";
  return {
    isDark,
    text,
    textSoft,
    accent,
    dotColor: isDark ? "rgba(186, 204, 224, 0.11)" : "rgba(45, 96, 108, 0.13)",
    nodeBorder: isDark ? "#171B26" : "#FFFFFF",
    pillBg: isDark ? "rgba(22, 26, 38, 0.90)" : "rgba(255, 255, 255, 0.90)",
    pillBorder: isDark ? "rgba(186, 204, 224, 0.18)" : "rgba(24, 48, 57, 0.10)",
    tagPillBg: isDark ? "rgba(16, 185, 129, 0.18)" : "rgba(236, 253, 245, 0.94)",
    tagPillBorder: isDark ? "rgba(52, 211, 153, 0.36)" : "rgba(16, 185, 129, 0.34)",
    tagPillText: isDark ? "#A7F3D0" : "#0F6D52",
    linkBase: isDark ? "rgba(96, 198, 214, 0.42)" : "rgba(31, 142, 160, 0.38)",
    linkHot: isDark ? "rgba(110, 226, 240, 0.92)" : "rgba(15, 134, 154, 0.88)",
    tagEdgeBase: isDark ? "rgba(148, 163, 184, 0.18)" : "rgba(100, 116, 139, 0.17)",
    tagEdgeHot: isDark ? "rgba(52, 211, 153, 0.68)" : "rgba(16, 185, 129, 0.60)",
    brokenBase: isDark ? "rgba(248, 113, 113, 0.44)" : "rgba(239, 68, 68, 0.40)",
    brokenHot: isDark ? "rgba(248, 113, 113, 0.92)" : "rgba(220, 38, 38, 0.88)",
    shadowColor: isDark ? "rgba(0, 0, 0, 0.38)" : "rgba(18, 52, 62, 0.16)",
  };
}

function drawRoundedRectPath(ctx, x, y, w, h, r) {
  const radius = Math.min(r, w / 2, h / 2);
  ctx.beginPath();
  ctx.moveTo(x + radius, y);
  ctx.arcTo(x + w, y, x + w, y + h, radius);
  ctx.arcTo(x + w, y + h, x, y + h, radius);
  ctx.arcTo(x, y + h, x, y, radius);
  ctx.arcTo(x, y, x + w, y, radius);
  ctx.closePath();
}

function resizeGraphCanvas() {
  const c = graph.canvas;
  if (!c) return;
  const dpr = Math.min(window.devicePixelRatio || 1, 2.5);
  const rect = c.getBoundingClientRect();
  const w = Math.max(1, rect.width);
  const h = Math.max(1, rect.height);
  c.width = Math.round(w * dpr);
  c.height = Math.round(h * dpr);
  graph.ctx.setTransform(dpr, 0, 0, dpr, 0, 0);
  graph.width = w;
  graph.height = h;
}

function rebuildGraphAdjacency() {
  const adj = new Map();
  const stats = new Map();
  for (const n of graph.nodes) {
    adj.set(n.id, new Set());
    stats.set(n.id, { links: 0, tags: 0, broken: 0, total: 0 });
  }
  for (const e of graph.edges) {
    if (!adj.has(e.source) || !adj.has(e.target)) continue;
    adj.get(e.source).add(e.target);
    adj.get(e.target).add(e.source);
    const sa = stats.get(e.source);
    const sb = stats.get(e.target);
    if (e.type === "link") {
      sa.links += 1; sb.links += 1;
    } else if (e.type === "broken") {
      sa.broken += 1; sb.broken += 1;
    } else {
      sa.tags += 1; sb.tags += 1;
    }
    sa.total += 1;
    sb.total += 1;
  }
  graph.adjMap = adj;
  graph.edgeStats = stats;
  for (const n of graph.nodes) {
    n.visibleDegree = stats.get(n.id)?.total || 0;
  }
}

function filterGraphNodes() {
  const showIsolated = graph.showIsolated;
  const showTags = graph.showTags;
  const showBroken = graph.showBroken;
  graph.nodes = graph.rawNodes.filter((n) => {
    if (n.type === "tag" && !showTags) return false;
    if (n.type === "broken" && !showBroken) return false;
    if (!showIsolated && (n.degree || 0) === 0) return false;
    return true;
  });
  if (graph.category) {
    const noteIds = new Set(
      graph.nodes
        .filter((n) => n.type === "note" && graphNodeCategory(n) === graph.category)
        .map((n) => n.id)
    );
    const attachedIds = new Set();
    for (const edge of graph.rawEdges) {
      if (noteIds.has(edge.source)) attachedIds.add(edge.target);
      if (noteIds.has(edge.target)) attachedIds.add(edge.source);
    }
    graph.nodes = graph.nodes.filter((n) => (n.type === "note" ? noteIds.has(n.id) : attachedIds.has(n.id)));
  }
  const nodeIds = new Set(graph.nodes.map((n) => n.id));
  graph.edges = graph.rawEdges.filter((e) => nodeIds.has(e.source) && nodeIds.has(e.target));
  graph.nodeMap = {};
  graph.nodes.forEach((n) => { graph.nodeMap[n.id] = n; });
  if (graph.lockedNode && !graph.nodeMap[graph.lockedNode.id]) graph.lockedNode = null;
  if (graph.hoverNode && !graph.nodeMap[graph.hoverNode.id]) graph.hoverNode = null;
  rebuildGraphAdjacency();
  renderGraphControls();
}

function initGraph(data) {
  graph.rawNodes = (data.nodes || []).map((n) => ({
    ...n,
    vx: 0,
    vy: 0,
    radius: n.type === "tag"
      ? Math.min(9.5 + Math.sqrt(n.count || 1) * 2.5, 17.5)
      : n.type === "broken"
      ? 6.5
      : Math.min(6.2 + Math.sqrt(n.degree || 0) * 3.0 + (n.pinned ? 1.4 : 0), 14.5),
  }));
  graph.rawEdges = data.edges || [];
  graph.lockedNode = null;
  graph.hoverNode = null;
  graph.dragNode = null;
  graph.userTransformed = false;
  buildCategoryPalette();
  filterGraphNodes();
  layoutStructured();
  prewarmAndFit();
}

function seededOffset(index, seed) {
  const raw = Math.sin((index + 1) * 12.9898 + seed * 78.233) * 43758.5453;
  return raw - Math.floor(raw);
}

function layoutStructured() {
  const cx = graph.width / 2;
  const cy = graph.height / 2;
  const rx = Math.max(graph.width * 0.34, 240);
  const ry = Math.max(graph.height * 0.27, 170);
  const seed = graph.layoutSeed;

  const connectedNotes = [];
  const isolatedNotes = [];
  const tagNodes = [];
  const brokenNodes = [];

  for (const n of graph.nodes) {
    if (n.type === "tag") tagNodes.push(n);
    else if (n.type === "broken") brokenNodes.push(n);
    else if ((n.visibleDegree || 0) === 0) isolatedNotes.push(n);
    else connectedNotes.push(n);
  }

  // Group connected notes by category so semantic clusters form cleanly.
  const catOrder = new Map(graph.categories.map((c, i) => [c, i]));
  connectedNotes.sort((a, b) => {
    const ca = catOrder.get(graphNodeCategory(a)) ?? 99;
    const cb = catOrder.get(graphNodeCategory(b)) ?? 99;
    if (ca !== cb) return ca - cb;
    return (b.visibleDegree || 0) - (a.visibleDegree || 0);
  });

  const nConn = connectedNotes.length;
  connectedNotes.forEach((node, idx) => {
    const baseAngle = ((idx / Math.max(nConn, 1)) * Math.PI * 2) + seed * 0.65;
    const radialTier = 0.56 + 0.40 * ((idx % 3) / 2) + (seededOffset(idx, seed) - 0.5) * 0.14;
    node.x = cx + Math.cos(baseAngle) * rx * radialTier;
    node.y = cy + Math.sin(baseAngle) * ry * radialTier;
    node.vx = 0;
    node.vy = 0;
  });

  // Place tag hubs at the barycenter of their connected notes.
  tagNodes.forEach((tag, idx) => {
    const neighbors = graph.adjMap.get(tag.id);
    let sx = 0, sy = 0, count = 0;
    if (neighbors) {
      for (const nid of neighbors) {
        const nb = graph.nodeMap[nid];
        if (nb && nb.type === "note") {
          sx += nb.x; sy += nb.y; count += 1;
        }
      }
    }
    if (count > 0) {
      const jitterAngle = (idx * 2.39996) + seed;
      tag.x = sx / count + Math.cos(jitterAngle) * 26;
      tag.y = sy / count + Math.sin(jitterAngle) * 20;
    } else {
      const angle = (idx / Math.max(tagNodes.length, 1)) * Math.PI * 2 + seed;
      tag.x = cx + Math.cos(angle) * rx * 0.45;
      tag.y = cy + Math.sin(angle) * ry * 0.45;
    }
    tag.vx = 0;
    tag.vy = 0;
  });

  // Place broken targets near their referencing notes.
  brokenNodes.forEach((bn, idx) => {
    const neighbors = graph.adjMap.get(bn.id);
    let sx = 0, sy = 0, count = 0;
    if (neighbors) {
      for (const nid of neighbors) {
        const nb = graph.nodeMap[nid];
        if (nb) { sx += nb.x; sy += nb.y; count += 1; }
      }
    }
    const angle = idx * 1.9 + seed;
    bn.x = (count ? sx / count : cx) + Math.cos(angle) * 70;
    bn.y = (count ? sy / count : cy) + Math.sin(angle) * 55;
    bn.vx = 0;
    bn.vy = 0;
  });

  // Place isolated notes in a tidy outer crescent so they never crowd the main network.
  const nIso = isolatedNotes.length;
  isolatedNotes.forEach((node, idx) => {
    const spread = Math.min(Math.PI * 0.85, Math.max(Math.PI * 0.25, nIso * 0.22));
    const startAngle = Math.PI * 0.5 - spread / 2;
    const t = nIso <= 1 ? 0.5 : idx / (nIso - 1);
    const angle = startAngle + spread * t;
    const band = nConn > 0 ? 1.18 : 0.72;
    node.x = cx + Math.cos(angle) * rx * band;
    node.y = cy + Math.sin(angle) * ry * band;
    node.vx = 0;
    node.vy = 0;
  });
}

function tickGraph(alphaStep = 0.006) {
  const nodes = graph.nodes;
  if (!nodes.length) return;
  const cx = graph.width / 2;
  const cy = graph.height / 2;
  const alpha = graph.alpha;
  const countScale = nodes.length > 45 ? 1.18 : 1.0;
  const repulsion = 6400 * countScale * alpha;
  const centerXStrength = 0.0075 * alpha;
  const centerYStrength = 0.0135 * alpha;
  const damping = 0.80;

  for (let i = 0; i < nodes.length; i += 1) {
    const a = nodes[i];
    for (let j = i + 1; j < nodes.length; j += 1) {
      const b = nodes[j];
      let dx = b.x - a.x;
      let dy = b.y - a.y;
      let dist2 = dx * dx + dy * dy;
      if (dist2 < 1) {
        dx = ((i + j) % 2 ? 1 : -1) * 1.2;
        dy = ((i * 3 + j) % 2 ? 1 : -1) * 1.2;
        dist2 = dx * dx + dy * dy;
      }
      const dist = Math.sqrt(dist2);
      const minDist = a.radius + b.radius + 24;
      let force = dist < minDist
        ? (repulsion * 1.45) / Math.max(dist2, minDist * minDist * 0.35)
        : repulsion / dist2;

      // Label-breathing elliptical push so neighboring titles have space.
      const ellX = dx / 106;
      const ellY = dy / 46;
      const ellD2 = ellX * ellX + ellY * ellY;
      if (ellD2 < 1.0) {
        force += (1.0 - ellD2) * 3.8 * alpha;
      }

      const fx = (dx / dist) * force;
      const fy = (dy / dist) * force;
      a.vx -= fx; a.vy -= fy;
      b.vx += fx; b.vy += fy;
    }
  }

  for (const edge of graph.edges) {
    const a = graph.nodeMap[edge.source];
    const b = graph.nodeMap[edge.target];
    if (!a || !b) continue;
    const dx = b.x - a.x;
    const dy = b.y - a.y;
    const dist = Math.sqrt(dx * dx + dy * dy) || 0.01;
    const targetDist = edge.type === "link" ? 122 : edge.type === "broken" ? 105 : 150;
    const strength = (edge.type === "link" ? 0.072 : 0.044) * alpha;
    const diff = dist - targetDist;
    const fx = (dx / dist) * diff * strength;
    const fy = (dy / dist) * diff * strength;
    a.vx += fx; a.vy += fy;
    b.vx -= fx; b.vy -= fy;
  }

  for (const n of nodes) {
    if (n === graph.dragNode) {
      n.vx = 0; n.vy = 0;
      continue;
    }
    const isoFactor = (n.visibleDegree || 0) === 0 ? 0.32 : 1.0;
    n.vx += (cx - n.x) * centerXStrength * isoFactor;
    n.vy += (cy - n.y) * centerYStrength * isoFactor;
    n.vx *= damping;
    n.vy *= damping;
    // Clamp velocity spikes so prewarmed frames stay silky.
    const speed = Math.hypot(n.vx, n.vy);
    if (speed > 26) {
      n.vx = (n.vx / speed) * 26;
      n.vy = (n.vy / speed) * 26;
    }
    n.x += n.vx;
    n.y += n.vy;
  }

  graph.alpha = Math.max(0, graph.alpha - alphaStep);
  if (graph.alpha <= 0.008) {
    graph.running = false;
  }
}

function fitGraphToView() {
  const nodes = graph.nodes;
  if (!nodes.length || !graph.width || !graph.height) {
    graph.scale = 1;
    graph.offsetX = 0;
    graph.offsetY = 0;
    updateGraphZoom();
    return;
  }
  let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
  for (const n of nodes) {
    const padX = n.radius + 78;
    const padY = n.radius + 42;
    if (n.x - padX < minX) minX = n.x - padX;
    if (n.x + padX > maxX) maxX = n.x + padX;
    if (n.y - padY < minY) minY = n.y - padY;
    if (n.y + padY > maxY) maxY = n.y + padY;
  }
  const spanX = Math.max(maxX - minX, 180);
  const spanY = Math.max(maxY - minY, 140);
  const marginX = Math.min(48, graph.width * 0.05);
  const marginY = Math.min(40, graph.height * 0.06);
  const availW = Math.max(120, graph.width - marginX * 2);
  const availH = Math.max(100, graph.height - marginY * 2);
  const rawScale = Math.min(availW / spanX, availH / spanY);
  const scale = Math.max(0.45, Math.min(1.28, rawScale));
  const midX = (minX + maxX) / 2;
  const midY = (minY + maxY) / 2;
  graph.scale = scale;
  graph.offsetX = graph.width / 2 - midX * scale;
  graph.offsetY = graph.height / 2 - midY * scale;
  graph.userTransformed = false;
  updateGraphZoom();
}

function prewarmAndFit() {
  stopGraphSimulation();
  if (!graph.nodes.length) {
    fitGraphToView();
    drawGraph();
    return;
  }
  graph.alpha = 1;
  const prewarmTicks = graph.nodes.length > 90 ? 110 : 155;
  for (let i = 0; i < prewarmTicks; i += 1) {
    tickGraph(0.0055);
  }
  fitGraphToView();
  // Gentle tail settle so the opening feels alive without chaos.
  graph.alpha = 0.14;
  startGraphSimulation(true);
}

function isNodeMatched(node) {
  if (!graph.searchTerm) return false;
  const q = graph.searchTerm.toLowerCase();
  return (node.label || "").toLowerCase().includes(q)
    || (node.type === "note" && graphNodeCategory(node).toLowerCase().includes(q));
}

function drawDotGrid(ctx, theme) {
  const baseStep = graph.scale < 0.65 ? 56 : 28;
  const stepPx = baseStep * graph.scale;
  if (stepPx < 14) return;
  const startX = ((graph.offsetX % stepPx) + stepPx) % stepPx;
  const startY = ((graph.offsetY % stepPx) + stepPx) % stepPx;
  ctx.fillStyle = theme.dotColor;
  for (let x = startX; x < graph.width; x += stepPx) {
    for (let y = startY; y < graph.height; y += stepPx) {
      ctx.fillRect(Math.round(x) - 0.5, Math.round(y) - 0.5, 1.4, 1.4);
    }
  }
}

function edgeControlPoint(a, b, edgeIndex) {
  const mx = (a.x + b.x) / 2;
  const my = (a.y + b.y) / 2;
  const dx = b.x - a.x;
  const dy = b.y - a.y;
  const dist = Math.hypot(dx, dy) || 1;
  const bend = Math.min(22, dist * 0.11) * (edgeIndex % 2 === 0 ? 1 : -1);
  return {
    cx: mx - (dy / dist) * bend,
    cy: my + (dx / dist) * bend,
  };
}

function drawCurvedEdge(ctx, a, b, cp) {
  ctx.beginPath();
  ctx.moveTo(a.x, a.y);
  ctx.quadraticCurveTo(cp.cx, cp.cy, b.x, b.y);
  ctx.stroke();
}

function drawEdgeChevron(ctx, a, b, cp, color) {
  // Midpoint t=0.5 of quadratic bezier & tangent direction a -> b.
  const px = 0.25 * a.x + 0.5 * cp.cx + 0.25 * b.x;
  const py = 0.25 * a.y + 0.5 * cp.cy + 0.25 * b.y;
  const tx = b.x - a.x;
  const ty = b.y - a.y;
  const angle = Math.atan2(ty, tx);
  const size = 4.6;
  ctx.save();
  ctx.translate(px, py);
  ctx.rotate(angle);
  ctx.beginPath();
  ctx.moveTo(size, 0);
  ctx.lineTo(-size * 0.75, -size * 0.58);
  ctx.lineTo(-size * 0.35, 0);
  ctx.lineTo(-size * 0.75, size * 0.58);
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();
  ctx.restore();
}

function truncateLabel(text, maxLen) {
  const str = String(text || "");
  if (str.length <= maxLen) return str;
  return str.slice(0, Math.max(1, maxLen - 1)) + "…";
}

function rectsOverlap(a, b, gap = 4) {
  return !(a.x2 + gap < b.x1 || b.x2 + gap < a.x1 || a.y2 + gap < b.y1 || b.y2 + gap < a.y1);
}

function drawGraph() {
  const ctx = graph.ctx;
  if (!ctx || !graph.width || !graph.height) return;
  const theme = getGraphTheme();
  ctx.clearRect(0, 0, graph.width, graph.height);
  drawDotGrid(ctx, theme);

  const hasSearch = !!graph.searchTerm;
  const activeNode = graph.hoverNode || graph.lockedNode;
  const activeNeighbors = activeNode ? (graph.adjMap.get(activeNode.id) || new Set()) : null;
  const hasSpotlight = !!activeNode;

  const isNodeFocused = (n) => {
    if (hasSpotlight) return n === activeNode || activeNeighbors.has(n.id);
    if (hasSearch) return isNodeMatched(n);
    return true;
  };

  ctx.save();
  ctx.translate(graph.offsetX, graph.offsetY);
  ctx.scale(graph.scale, graph.scale);

  // 1. Draw edges (dimmed pass first, highlighted pass on top).
  const normalEdges = [];
  const hotEdges = [];
  graph.edges.forEach((edge, idx) => {
    const a = graph.nodeMap[edge.source];
    const b = graph.nodeMap[edge.target];
    if (!a || !b) return;
    const hot = hasSpotlight
      ? (a === activeNode || b === activeNode)
      : (hasSearch && (isNodeMatched(a) || isNodeMatched(b)));
    (hot ? hotEdges : normalEdges).push({ edge, a, b, idx, hot });
  });

  const renderEdgeBatch = (batch) => {
    for (const item of batch) {
      const { edge, a, b, idx, hot } = item;
      const cp = edgeControlPoint(a, b, idx);
      const dimmed = (hasSpotlight || hasSearch) && !hot;
      ctx.save();
      ctx.globalAlpha = dimmed ? 0.14 : 1;
      if (edge.type === "link") {
        ctx.strokeStyle = hot ? theme.linkHot : theme.linkBase;
        ctx.lineWidth = hot ? 2.1 / Math.sqrt(Math.max(graph.scale, 0.5)) : 1.45;
        ctx.setLineDash([]);
        drawCurvedEdge(ctx, a, b, cp);
        if (hot || (!dimmed && graph.scale >= 0.72)) {
          drawEdgeChevron(ctx, a, b, cp, hot ? theme.linkHot : theme.linkBase);
        }
      } else if (edge.type === "broken") {
        ctx.strokeStyle = hot ? theme.brokenHot : theme.brokenBase;
        ctx.lineWidth = hot ? 1.9 : 1.25;
        ctx.setLineDash([5, 4]);
        drawCurvedEdge(ctx, a, b, cp);
      } else {
        ctx.strokeStyle = hot ? theme.tagEdgeHot : theme.tagEdgeBase;
        ctx.lineWidth = hot ? 1.65 : 1.0;
        ctx.setLineDash([]);
        drawCurvedEdge(ctx, a, b, cp);
      }
      ctx.restore();
    }
  };
  renderEdgeBatch(normalEdges);
  renderEdgeBatch(hotEdges);

  // 2. Draw nodes (dimmed first, focused next, active node last).
  const sortedNodes = [...graph.nodes].sort((a, b) => {
    const rank = (n) => {
      if (n === activeNode) return 4;
      if (hasSearch && isNodeMatched(n)) return 3;
      if (isNodeFocused(n)) return n.type === "tag" ? 2 : 1;
      return 0;
    };
    return rank(a) - rank(b);
  });

  for (const n of sortedNodes) {
    const color = nodeColor(n, theme);
    const focused = isNodeFocused(n);
    const isActive = n === activeNode;
    const isMatched = hasSearch && isNodeMatched(n);
    const nodeAlpha = isActive || isMatched ? 1 : focused ? 0.96 : 0.20;
    const r = isActive ? n.radius * 1.14 : n.radius;

    ctx.save();
    ctx.globalAlpha = nodeAlpha;

    if (n.type === "broken") {
      ctx.beginPath();
      ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(239, 68, 68, 0.12)";
      ctx.fill();
      ctx.strokeStyle = "#EF4444";
      ctx.lineWidth = isActive ? 2.4 : 1.6;
      ctx.setLineDash([3.5, 2.5]);
      ctx.stroke();
      ctx.setLineDash([]);
    } else if (n.type === "tag") {
      // Soft translucent outer halo ring distinguishes tag hubs cleanly.
      ctx.beginPath();
      ctx.arc(n.x, n.y, r + (isActive ? 5.5 : 3.6), 0, Math.PI * 2);
      ctx.fillStyle = hexWithAlpha(color, isActive ? 0.28 : 0.16);
      ctx.fill();

      ctx.shadowColor = theme.shadowColor;
      ctx.shadowBlur = isActive ? 14 : 7;
      ctx.shadowOffsetY = 2;

      const grad = ctx.createRadialGradient(n.x - r * 0.3, n.y - r * 0.3, r * 0.1, n.x, n.y, r);
      grad.addColorStop(0, mixHexColor(color, "#FFFFFF", 0.24));
      grad.addColorStop(1, color);
      ctx.beginPath();
      ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
      ctx.fillStyle = grad;
      ctx.fill();

      ctx.shadowColor = "transparent";
      ctx.strokeStyle = theme.nodeBorder;
      ctx.lineWidth = isActive ? 2.4 : 1.8;
      ctx.stroke();

      ctx.fillStyle = "#FFFFFF";
      ctx.font = `700 ${Math.max(9, Math.min(11, Math.round(r * 0.72)))}px Inter, "Segoe UI", sans-serif`;
      ctx.textBaseline = "middle";
      ctx.textAlign = "center";
      ctx.fillText(String(n.count || 0), n.x, n.y + 0.5);
    } else {
      // High-degree / pinned / active outer glow ring.
      if (isActive || isMatched || n.pinned || (n.visibleDegree || 0) >= 4) {
        ctx.beginPath();
        ctx.arc(n.x, n.y, r + (isActive || isMatched ? 5.2 : 3.2), 0, Math.PI * 2);
        ctx.fillStyle = hexWithAlpha(color, isActive || isMatched ? 0.25 : 0.14);
        ctx.fill();
      }

      ctx.shadowColor = theme.shadowColor;
      ctx.shadowBlur = isActive ? 14 : 6;
      ctx.shadowOffsetY = 2;

      const grad = ctx.createRadialGradient(n.x - r * 0.32, n.y - r * 0.32, r * 0.12, n.x, n.y, r);
      grad.addColorStop(0, mixHexColor(color, "#FFFFFF", 0.32));
      grad.addColorStop(0.75, color);
      grad.addColorStop(1, mixHexColor(color, "#0F172A", 0.14));
      ctx.beginPath();
      ctx.arc(n.x, n.y, r, 0, Math.PI * 2);
      ctx.fillStyle = grad;
      ctx.fill();

      ctx.shadowColor = "transparent";
      ctx.strokeStyle = theme.nodeBorder;
      ctx.lineWidth = isActive ? 2.4 : 1.7;
      ctx.stroke();

      if (n.pinned) {
        ctx.beginPath();
        ctx.arc(n.x, n.y, Math.max(2.1, r * 0.28), 0, Math.PI * 2);
        ctx.fillStyle = "rgba(255, 255, 255, 0.85)";
        ctx.fill();
      }
    }

    ctx.restore();
  }

  ctx.restore();

  // 3. Screen-space crisp pill labels with 2D collision avoidance (ZERO overlap!).
  const labelCandidates = graph.nodes.map((n) => {
    const isActive = n === activeNode;
    const isMatched = hasSearch && isNodeMatched(n);
    const isNeighbor = hasSpotlight && activeNeighbors.has(n.id);
    const focused = isNodeFocused(n);
    let priority = 0;
    if (isActive) priority = 10000;
    else if (isMatched) priority = 8000;
    else if (isNeighbor) priority = 6000 + (n.type === "tag" ? 300 : (n.visibleDegree || 0) * 10);
    else if (!focused) priority = -1;
    else if (n.type === "tag") priority = 4000 + (n.count || 0) * 15;
    else priority = 1000 + (n.pinned ? 400 : 0) + (n.visibleDegree || 0) * 35;

    return {
      node: n,
      isActive,
      isMatched,
      isNeighbor,
      priority,
      sx: n.x * graph.scale + graph.offsetX,
      sy: n.y * graph.scale + graph.offsetY,
      sr: n.radius * graph.scale,
    };
  }).filter((item) => {
    if (item.priority < 0) return false;
    return item.sx >= -60 && item.sx <= graph.width + 60 && item.sy >= -40 && item.sy <= graph.height + 40;
  }).sort((a, b) => b.priority - a.priority);

  const placedBoxes = [];
  // Register visible node circles as subtle keep-out zones so labels avoid covering neighbor dots.
  const nodeKeepOuts = graph.nodes.map((n) => {
    const sx = n.x * graph.scale + graph.offsetX;
    const sy = n.y * graph.scale + graph.offsetY;
    const sr = Math.max(5, n.radius * graph.scale);
    return { id: n.id, x1: sx - sr - 2, y1: sy - sr - 2, x2: sx + sr + 2, y2: sy + sr + 2 };
  });

  const drawList = [];
  for (const item of labelCandidates) {
    const n = item.node;
    const maxLen = item.isActive ? 28
      : item.isMatched ? 20
      : item.isNeighbor ? 16
      : n.type === "tag" ? 12
      : graph.scale >= 1.15 ? 16 : 12;
    const rawLabel = n.type === "tag" ? `# ${n.label}` : n.label;
    const text = truncateLabel(rawLabel, maxLen);
    if (!text) continue;

    const fontSize = item.isActive ? 12.5 : n.type === "tag" ? 11.5 : 11;
    const fontWeight = item.isActive || n.type === "tag" || item.isMatched ? 600 : 500;
    ctx.font = `${fontWeight} ${fontSize}px Inter, "Microsoft YaHei UI", "Segoe UI", sans-serif`;
    const textW = ctx.measureText(text).width;
    const padX = item.isActive ? 9 : n.type === "tag" ? 7 : 6;
    const pillW = Math.ceil(textW + padX * 2);
    const pillH = item.isActive ? 23 : 20;

    // Try 3 candidate anchor positions around the orb: below -> above -> right.
    const gap = Math.max(5, item.sr + 5);
    const candidates = [
      { x: item.sx - pillW / 2, y: item.sy + gap },
      { x: item.sx - pillW / 2, y: item.sy - gap - pillH },
      { x: item.sx + gap + 2, y: item.sy - pillH / 2 },
    ];

    let chosen = null;
    for (const pos of candidates) {
      let x = pos.x;
      let y = pos.y;
      if (item.isActive || item.isMatched) {
        x = Math.max(8, Math.min(graph.width - pillW - 8, x));
        y = Math.max(8, Math.min(graph.height - pillH - 8, y));
      } else if (x < 4 || x + pillW > graph.width - 4 || y < 4 || y + pillH > graph.height - 4) {
        continue;
      }
      const box = { x1: x, y1: y, x2: x + pillW, y2: y + pillH };
      if (item.isActive) {
        chosen = box;
        break;
      }
      const hitsLabel = placedBoxes.some((b) => rectsOverlap(box, b, 5));
      if (hitsLabel) continue;
      const hitsOtherNode = !item.isMatched && nodeKeepOuts.some((k) => k.id !== n.id && rectsOverlap(box, k, 2));
      if (hitsOtherNode) continue;
      chosen = box;
      break;
    }

    if (!chosen) continue;
    placedBoxes.push(chosen);
    drawList.push({ item, text, fontSize, fontWeight, box: chosen, pillW, pillH });
  }

  // Paint lower-priority labels first, active/focused labels last.
  for (let i = drawList.length - 1; i >= 0; i -= 1) {
    const { item, text, fontSize, fontWeight, box, pillW, pillH } = drawList[i];
    const n = item.node;
    const accentColor = nodeColor(n, theme);

    ctx.save();
    if (item.isActive) {
      ctx.shadowColor = theme.shadowColor;
      ctx.shadowBlur = 12;
      ctx.shadowOffsetY = 3;
    }
    drawRoundedRectPath(ctx, box.x1, box.y1, pillW, pillH, pillH / 2);
    if (n.type === "tag") {
      ctx.fillStyle = theme.tagPillBg;
      ctx.fill();
      ctx.shadowColor = "transparent";
      ctx.strokeStyle = item.isActive ? accentColor : theme.tagPillBorder;
      ctx.lineWidth = item.isActive ? 1.5 : 1;
      ctx.stroke();
    } else {
      ctx.fillStyle = theme.pillBg;
      ctx.fill();
      ctx.shadowColor = "transparent";
      ctx.strokeStyle = item.isActive || item.isMatched ? hexWithAlpha(accentColor, 0.72) : theme.pillBorder;
      ctx.lineWidth = item.isActive || item.isMatched ? 1.4 : 0.9;
      ctx.stroke();
    }

    ctx.font = `${fontWeight} ${fontSize}px Inter, "Microsoft YaHei UI", "Segoe UI", sans-serif`;
    ctx.fillStyle = n.type === "tag" ? theme.tagPillText : theme.text;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(text, box.x1 + pillW / 2, box.y1 + pillH / 2 + 0.5);
    ctx.restore();
  }
}

function startGraphSimulation(preserveAlpha = false) {
  stopGraphSimulation();
  if (!preserveAlpha) graph.alpha = 0.75;
  graph.running = true;
  const step = () => {
    if (!graph.running) { drawGraph(); return; }
    tickGraph();
    drawGraph();
    if (graph.running) {
      graph.rafId = requestAnimationFrame(step);
    } else {
      graph.rafId = requestAnimationFrame(() => drawGraph());
    }
  };
  graph.rafId = requestAnimationFrame(step);
}

function stopGraphSimulation() {
  graph.running = false;
  if (graph.rafId) cancelAnimationFrame(graph.rafId);
  graph.rafId = null;
}

function restartGraphSimulation(alpha = 0.28) {
  graph.alpha = Math.max(graph.alpha, alpha);
  if (!graph.running) startGraphSimulation(true);
}

function screenToGraph(sx, sy) {
  return { x: (sx - graph.offsetX) / graph.scale, y: (sy - graph.offsetY) / graph.scale };
}

function nodeAtScreen(sx, sy) {
  const p = screenToGraph(sx, sy);
  const hitPad = Math.max(4, 6 / Math.max(graph.scale, 0.5));
  for (let i = graph.nodes.length - 1; i >= 0; i -= 1) {
    const n = graph.nodes[i];
    const dx = p.x - n.x;
    const dy = p.y - n.y;
    const rr = n.radius + hitPad;
    if (dx * dx + dy * dy <= rr * rr) return n;
  }
  return null;
}

function renderHoverCard() {
  const card = $("#graph-hover-card");
  if (!card) return;
  const node = graph.hoverNode || graph.lockedNode;
  if (!node) {
    card.classList.add("hidden");
    card.setAttribute("aria-hidden", "true");
    return;
  }
  const theme = getGraphTheme();
  const color = nodeColor(node, theme);
  const stat = graph.edgeStats.get(node.id) || { links: 0, tags: 0, broken: 0, total: 0 };
  const badgeText = node.type === "note"
    ? graphNodeCategory(node)
    : node.type === "tag"
    ? "标签枢纽"
    : "失效双链";
  const metaParts = [];
  if (node.type === "note") {
    if (stat.links) metaParts.push(`${stat.links} 条双链`);
    if (stat.tags) metaParts.push(`${stat.tags} 个标签`);
    if (stat.broken) metaParts.push(`${stat.broken} 条失效`);
    if (!metaParts.length) metaParts.push("暂无关联关系");
  } else if (node.type === "tag") {
    metaParts.push(`关联 ${node.count || stat.total || 0} 篇笔记`);
    if (graph.lockedNode === node) metaParts.push("已锁定聚焦");
  } else {
    metaParts.push(`被 ${stat.total || 1} 篇笔记引用`);
  }
  const hint = node.type === "note"
    ? "点击打开原文 · 拖动调整位置"
    : node.type === "tag"
    ? (graph.lockedNode === node ? "点击空白画布取消锁定聚焦" : "点击锁定聚焦该标签下的关联网络")
    : "目标笔记不存在或已删除";

  card.innerHTML = `<div class="graph-hover-badge">`
    + `<span class="graph-hover-dot" style="background:${graphEscapeHtml(color)}"></span>`
    + `<span>${graphEscapeHtml(badgeText)}</span>`
    + `${node.pinned ? `<span class="graph-hover-pin">置顶</span>` : ""}`
    + `</div>`
    + `<p class="graph-hover-title">${graphEscapeHtml(node.label)}</p>`
    + `<div class="graph-hover-meta">${metaParts.map((m) => `<span>${graphEscapeHtml(m)}</span>`).join("")}</div>`
    + `<p class="graph-hover-hint">${graphEscapeHtml(hint)}</p>`;
  card.classList.remove("hidden");
  card.setAttribute("aria-hidden", "false");
}

function bindGraphEvents() {
  if (graph.bound) return;
  graph.bound = true;
  const c = graph.canvas;

  c.addEventListener("mousedown", (e) => {
    if (e.button !== 0) return;
    const rect = c.getBoundingClientRect();
    const sx = e.clientX - rect.left;
    const sy = e.clientY - rect.top;
    const hit = nodeAtScreen(sx, sy);
    graph.dragStartX = sx;
    graph.dragStartY = sy;
    graph.dragMoved = false;
    if (hit) {
      graph.dragNode = hit;
      graph.isPanning = false;
    } else {
      graph.dragNode = null;
      graph.isPanning = true;
      graph.panStartX = e.clientX;
      graph.panStartY = e.clientY;
      graph.panOriginX = graph.offsetX;
      graph.panOriginY = graph.offsetY;
      c.style.cursor = "grabbing";
    }
  });

  window.addEventListener("mousemove", (e) => {
    if (!$("#graph-dialog")?.open) return;
    const rect = c.getBoundingClientRect();
    const x = e.clientX - rect.left;
    const y = e.clientY - rect.top;

    if (graph.dragNode) {
      if (Math.hypot(x - graph.dragStartX, y - graph.dragStartY) > 4) {
        graph.dragMoved = true;
      }
      if (graph.dragMoved) {
        const p = screenToGraph(x, y);
        graph.dragNode.x = p.x;
        graph.dragNode.y = p.y;
        restartGraphSimulation(0.22);
      }
      return;
    }

    if (graph.isPanning) {
      const dx = e.clientX - graph.panStartX;
      const dy = e.clientY - graph.panStartY;
      if (Math.hypot(dx, dy) > 3) {
        graph.dragMoved = true;
        graph.userTransformed = true;
      }
      graph.offsetX = graph.panOriginX + dx;
      graph.offsetY = graph.panOriginY + dy;
      drawGraph();
      return;
    }

    if (x < 0 || y < 0 || x > rect.width || y > rect.height) return;
    const prev = graph.hoverNode;
    graph.hoverNode = nodeAtScreen(x, y);
    if (prev !== graph.hoverNode) {
      drawGraph();
      graphNodeStatus();
      renderHoverCard();
    }
    c.style.cursor = graph.hoverNode ? "pointer" : "grab";
  });

  window.addEventListener("mouseup", () => {
    if (!$("#graph-dialog")?.open) return;
    if (graph.dragNode) {
      const clicked = graph.dragNode;
      const moved = graph.dragMoved;
      graph.dragNode = null;
      if (!moved) {
        if (clicked.type === "note") {
          const noteId = clicked.noteId;
          closeGraph();
          $("#search").value = "";
          $("#search-clear").classList.add("hidden");
          state.filter = {};
          state.pendingScrollId = noteId;
          refresh();
        } else if (clicked.type === "tag") {
          graph.lockedNode = graph.lockedNode === clicked ? null : clicked;
          drawGraph();
          graphNodeStatus();
          renderHoverCard();
        } else if (clicked.type === "broken") {
          showToast("失效双链", `失效链接：目标笔记「${clicked.label}」不存在或已删除`);
        }
      }
    } else if (graph.isPanning) {
      const moved = graph.dragMoved;
      graph.isPanning = false;
      c.style.cursor = graph.hoverNode ? "pointer" : "grab";
      if (!moved && graph.lockedNode) {
        graph.lockedNode = null;
        drawGraph();
        graphNodeStatus();
        renderHoverCard();
      }
    }
  });

  c.addEventListener("dblclick", (e) => {
    const rect = c.getBoundingClientRect();
    if (!nodeAtScreen(e.clientX - rect.left, e.clientY - rect.top)) {
      fitGraphToView();
      drawGraph();
    }
  });

  c.addEventListener("mouseleave", () => {
    if (!graph.dragNode && !graph.isPanning && graph.hoverNode) {
      graph.hoverNode = null;
      drawGraph();
      graphNodeStatus();
      renderHoverCard();
    }
  });

  c.addEventListener("wheel", (e) => {
    e.preventDefault();
    const rect = c.getBoundingClientRect();
    const mx = e.clientX - rect.left;
    const my = e.clientY - rect.top;
    const factor = e.deltaY < 0 ? 1.12 : 0.89;
    const newScale = Math.max(GRAPH_MIN_SCALE, Math.min(GRAPH_MAX_SCALE, graph.scale * factor));
    graph.offsetX = mx - (mx - graph.offsetX) * (newScale / graph.scale);
    graph.offsetY = my - (my - graph.offsetY) * (newScale / graph.scale);
    graph.scale = newScale;
    graph.userTransformed = true;
    updateGraphZoom();
    drawGraph();
  }, { passive: false });

  $("#graph-search").addEventListener("input", (e) => {
    graph.searchTerm = e.target.value.trim();
    drawGraph();
  });
  $("#graph-show-isolated").addEventListener("change", (e) => {
    graph.showIsolated = e.target.checked;
    filterGraphNodes();
    layoutStructured();
    prewarmAndFit();
    renderHoverCard();
  });
  $("#graph-show-tags").addEventListener("change", (e) => {
    graph.showTags = e.target.checked;
    filterGraphNodes();
    layoutStructured();
    prewarmAndFit();
    renderHoverCard();
  });
  $("#graph-show-broken").addEventListener("change", (e) => {
    graph.showBroken = e.target.checked;
    filterGraphNodes();
    layoutStructured();
    prewarmAndFit();
    renderHoverCard();
  });
  $("#graph-relayout").addEventListener("click", () => {
    graph.layoutSeed += 1;
    layoutStructured();
    prewarmAndFit();
  });
}

async function openGraph() {
  const dialog = $("#graph-dialog");
  if (dialog.open) return;
  dialog.showModal();
  graph.canvas = $("#graph-canvas");
  graph.ctx = graph.canvas.getContext("2d");
  $("#graph-search").value = "";
  graph.searchTerm = "";
  graph.showIsolated = true;
  graph.showTags = true;
  graph.showBroken = false;
  graph.category = "";
  graph.rawNodes = []; graph.rawEdges = []; graph.nodes = []; graph.edges = []; graph.nodeMap = {};
  graph.categories = []; graph.categoryColors = {};
  graph.hoverNode = null; graph.lockedNode = null; graph.dragNode = null; graph.isPanning = false;
  $("#graph-show-isolated").checked = true;
  $("#graph-show-tags").checked = true;
  $("#graph-show-broken").checked = false;
  resizeGraphCanvas();
  bindGraphEvents();
  bindGraphControls();
  renderGraphControls();
  renderHoverCard();
  graphNodeStatus();
  $("#graph-count").textContent = "正在读取关系…";
  $("#graph-empty").classList.add("hidden");
  $("#graph-empty").textContent = "暂无足够数据生成图谱（至少需要 2 篇笔记或 1 条双链）。";
  const requestId = ++graph.requestId;
  try {
    const data = await request("/api/graph");
    if (requestId !== graph.requestId || !dialog.open) return;
    initGraph(data);
    updateGraphZoom();
    if (!graph.nodes.length) {
      $("#graph-empty").classList.remove("hidden");
      stopGraphSimulation();
      drawGraph();
      return;
    }
  } catch (err) {
    if (requestId !== graph.requestId || !dialog.open) return;
    $("#graph-count").textContent = "暂时无法读取";
    $("#graph-empty").textContent = "加载图谱失败：" + err.message;
    $("#graph-empty").classList.remove("hidden");
    stopGraphSimulation();
  }
}

function closeGraph() {
  stopGraphSimulation();
  graph.hoverNode = null;
  graph.lockedNode = null;
  graph.dragNode = null;
  graph.isPanning = false;
  renderHoverCard();
  const dialog = $("#graph-dialog");
  if (dialog.open) dialog.close();
}

function renderGraphControls() {
  const counts = new Map();
  for (const node of graph.rawNodes) {
    if (node.type === "note") {
      const cat = graphNodeCategory(node);
      counts.set(cat, (counts.get(cat) || 0) + 1);
    }
  }
  const total = [...counts.values()].reduce((sum, value) => sum + value, 0);
  const categoryHtml = graph.categories
    .filter((category) => counts.has(category))
    .map((category) => {
      const safeCat = graphEscapeHtml(category);
      const color = graph.categoryColors[category] || "#0F94A6";
      return `<button class="graph-category" type="button" data-graph-category="${safeCat}" aria-pressed="${graph.category === category}" style="--category-color:${graphEscapeHtml(color)}"><i aria-hidden="true"></i>${safeCat} <span>${counts.get(category)}</span></button>`;
    })
    .join("");
  $("#graph-categories").innerHTML =
    `<button class="graph-category" type="button" data-graph-category="" aria-pressed="${!graph.category}">全部 <span>${total}</span></button>`
    + categoryHtml;
  $("#graph-count").textContent = `${graph.nodes.filter((n) => n.type === "note").length} 篇笔记 · ${graph.edges.length} 条关系`;
  $("#graph-empty").textContent = graph.rawNodes.length
    ? "当前筛选下暂无节点，试试其他分类或显示孤立笔记。"
    : "暂无足够数据生成图谱（至少需要 2 篇笔记或 1 条双链）。";
  $("#graph-empty").classList.toggle("hidden", graph.nodes.length > 0);
}

function updateGraphZoom() {
  $("#graph-zoom-value").textContent = `${Math.round(graph.scale * 100)}%`;
  $("#graph-zoom-out").disabled = graph.scale <= GRAPH_MIN_SCALE + 0.001;
  $("#graph-zoom-in").disabled = graph.scale >= GRAPH_MAX_SCALE - 0.001;
}

function zoomGraph(delta) {
  const mx = graph.width / 2;
  const my = graph.height / 2;
  const newScale = Math.max(GRAPH_MIN_SCALE, Math.min(GRAPH_MAX_SCALE, graph.scale * delta));
  graph.offsetX = mx - (mx - graph.offsetX) * (newScale / graph.scale);
  graph.offsetY = my - (my - graph.offsetY) * (newScale / graph.scale);
  graph.scale = newScale;
  graph.userTransformed = true;
  updateGraphZoom();
  drawGraph();
}

function resetGraphView() {
  fitGraphToView();
  drawGraph();
}

function graphNodeStatus() {
  const node = graph.hoverNode || graph.lockedNode;
  const status = $("#graph-node-status");
  if (!status) return;
  status.textContent = node
    ? `${node.label} · ${node.type === "note" ? `${graphNodeCategory(node)} · 点击打开原文` : node.type === "tag" ? `关联 ${node.count || 0} 篇笔记 · 点击锁定聚焦` : "失效目标"}`
    : "拖动画布平移 · 滚轮缩放 · 悬停聚焦 · 双击空白适配视图";
  status.title = node ? node.label : "";
}

function bindGraphControls() {
  if (graph.toolbarBound) return;
  graph.toolbarBound = true;
  $("#graph-categories").addEventListener("click", (event) => {
    const button = event.target.closest("[data-graph-category]");
    if (!button) return;
    graph.category = button.dataset.graphCategory || "";
    graph.hoverNode = null;
    graph.lockedNode = null;
    filterGraphNodes();
    layoutStructured();
    prewarmAndFit();
    graphNodeStatus();
    renderHoverCard();
  });
  $("#graph-zoom-out").addEventListener("click", () => zoomGraph(0.88));
  $("#graph-zoom-in").addEventListener("click", () => zoomGraph(1.14));
  $("#graph-reset-view").addEventListener("click", resetGraphView);
  $("#graph-dialog").addEventListener("close", () => {
    stopGraphSimulation();
    graph.requestId += 1;
  });
  let width = graph.width;
  let height = graph.height;
  graph.resizeObserver = new ResizeObserver(() => {
    if (!$("#graph-dialog").open) return;
    const rect = graph.canvas.getBoundingClientRect();
    if (Math.abs(rect.width - width) < 1 && Math.abs(rect.height - height) < 1) return;
    width = rect.width;
    height = rect.height;
    resizeGraphCanvas();
    if (graph.nodes.length) {
      if (!graph.userTransformed) fitGraphToView();
      drawGraph();
    } else {
      drawGraph();
    }
  });
  graph.resizeObserver.observe(graph.canvas);
}

$("#graph-button")?.addEventListener("click", openGraph);
$("#graph-close")?.addEventListener("click", closeGraph);
