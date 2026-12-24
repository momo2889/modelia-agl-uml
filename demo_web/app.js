/* Client interactif de l'AGL UML — zéro dépendance externe.
 * Gère :
 * - UC1 : génération IA depuis un texte
 * - UC2 : analyse des incohérences
 * - UC3 : validation UML en direct
 * - UC4 : correction par dialogue avec l'IA
 * - UC5 : édition directe à la souris (drag & drop SVG + inspecteur)
 * - UC8 : historique des versions en session + restauration
 * - UC10 : export PlantUML (.puml), SVG et JSON
 */

const SVG_NS = "http://www.w3.org/2000/svg";
const NODE_MIN_WIDTH = 195;
const HEADER_HEIGHT = 44;
const ROW_HEIGHT = 18;

const state = {
  diagram: null,
  validation: null,
  plantuml: "",
  versions: [],
  currentVersion: 1,
  selected: null, // { type: 'element' | 'relation', id: string }
  dragging: null, // { id, offsetX, offsetY }
  availableProviders: ["mock"],
};

const els = {
  providerSelect: document.getElementById("providerSelect"),
  validationBadge: document.getElementById("validationBadge"),
  presetsContainer: document.getElementById("presetsContainer"),
  inputText: document.getElementById("inputText"),
  btnAnalyze: document.getElementById("btnAnalyze"),
  btnGenerate: document.getElementById("btnGenerate"),
  statusBar: document.getElementById("statusBar"),
  inconsistencyCount: document.getElementById("inconsistencyCount"),
  inconsistencyList: document.getElementById("inconsistencyList"),
  chatHistory: document.getElementById("chatHistory"),
  chatInput: document.getElementById("chatInput"),
  btnChatSend: document.getElementById("btnChatSend"),
  diagramTitle: document.getElementById("diagramTitle"),
  versionLabel: document.getElementById("versionLabel"),
  diagramTypeSelect: document.getElementById("diagramTypeSelect"),
  btnExplain: document.getElementById("btnExplain"),
  btnEvaluate: document.getElementById("btnEvaluate"),
  btnExportJava: document.getElementById("btnExportJava"),
  modalTitle: document.getElementById("modalTitle"),
  btnAddClass: document.getElementById("btnAddClass"),
  btnAddRelation: document.getElementById("btnAddRelation"),
  btnAutoLayout: document.getElementById("btnAutoLayout"),
  btnToggleHistory: document.getElementById("btnToggleHistory"),
  btnExportPuml: document.getElementById("btnExportPuml"),
  btnExportSvg: document.getElementById("btnExportSvg"),
  btnExportJson: document.getElementById("btnExportJson"),
  svg: document.getElementById("umlCanvas"),
  layerRelations: document.getElementById("layerRelations"),
  layerElements: document.getElementById("layerElements"),
  inspectorBody: document.getElementById("inspectorBody"),
  validationDetails: document.getElementById("validationDetails"),
  historyCard: document.getElementById("historyCard"),
  historyList: document.getElementById("historyList"),
  relationModal: document.getElementById("relationModal"),
  relSource: document.getElementById("relSource"),
  relKind: document.getElementById("relKind"),
  relTarget: document.getElementById("relTarget"),
  relSrcMult: document.getElementById("relSrcMult"),
  relTgtMult: document.getElementById("relTgtMult"),
  relLabel: document.getElementById("relLabel"),
  btnRelCancel: document.getElementById("btnRelCancel"),
  btnRelConfirm: document.getElementById("btnRelConfirm"),
  pumlModal: document.getElementById("pumlModal"),
  pumlCode: document.getElementById("pumlCode"),
  btnPumlClose: document.getElementById("btnPumlClose"),
  btnPumlCopy: document.getElementById("btnPumlCopy"),
  btnPumlDownload: document.getElementById("btnPumlDownload"),
};

function svgEl(tag, attrs = {}) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) {
    node.setAttribute(k, String(v));
  }
  return node;
}

function escapeHtml(str) {
  return String(str ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function clone(obj) {
  return JSON.parse(JSON.stringify(obj));
}

function showStatus(message, kind = "info") {
  els.statusBar.textContent = message;
  els.statusBar.className = "status-bar" + (kind === "error" ? " error" : kind === "success" ? " success" : "");
}

function clearStatus() {
  els.statusBar.className = "status-bar hidden";
}

function appendChat(role, text) {
  const hint = els.chatHistory.querySelector(".empty-hint");
  if (hint) hint.remove();
  const div = document.createElement("div");
  div.className = `chat-msg ${role}`;
  div.textContent = text;
  els.chatHistory.appendChild(div);
  els.chatHistory.scrollTop = els.chatHistory.scrollHeight;
}

async function apiJson(url, method = "GET", body = null) {
  const options = { method, headers: {} };
  if (body !== null) {
    options.headers["Content-Type"] = "application/json";
    options.body = JSON.stringify(body);
  }
  const resp = await fetch(url, options);
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    const err = new Error(data.error || `Erreur HTTP ${resp.status}`);
    err.payload = data;
    throw err;
  }
  return data;
}

// Mesure réelle du texte SVG via un canvas 2D hors écran (évite tout débordement)
const _measureCtx = document.createElement("canvas").getContext("2d");
function measureTextWidth(text, font) {
  if (!_measureCtx) return String(text || "").length * 7.2;
  _measureCtx.font = font;
  return _measureCtx.measureText(String(text || "")).width;
}

function computeNodeSize(el) {
  const attrs = el.attributes || [];
  const methods = el.methods || [];
  const attrLines = el.kind === "enum"
    ? attrs.map((a) => a.name)
    : attrs.map((a) => `${a.visibility || "-"}${a.name} : ${a.type || "String"}`);
  const methodLines = methods.map((m) => {
    const params = (m.params || []).map((p) => `${p.name}:${p.type}`).join(", ");
    return `${m.visibility || "+"}${m.name}(${params}) : ${m.return_type || "void"}`;
  });

  const monoFont = '11.2px ui-monospace, SFMono-Regular, Menlo, monospace';
  const titleFont = '700 13px Inter, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif';
  const titleW = measureTextWidth(el.name || "(sans nom)", titleFont);
  const bodyW = Math.max(
    0,
    ...attrLines.map((s) => measureTextWidth(s, monoFont)),
    ...methodLines.map((s) => measureTextWidth(s, monoFont))
  );
  const width = Math.max(NODE_MIN_WIDTH, Math.ceil(Math.max(titleW + 44, bodyW + 26)));
  const attrHeight = attrLines.length > 0 ? attrLines.length * ROW_HEIGHT + 12 : 16;
  const methodHeight = el.kind === "enum" ? 0 : methodLines.length > 0 ? methodLines.length * ROW_HEIGHT + 12 : 16;
  const height = HEADER_HEIGHT + attrHeight + methodHeight;
  return { width, height, attrLines, methodLines, attrHeight, methodHeight };
}

function layoutDiagramDynamic(diagram) {
  const elements = diagram.elements || [];
  if (elements.length === 0) return;
  const gapX = 95;
  const gapY = 85;
  const marginX = 55;
  const marginY = 55;
  const cols = elements.length <= 2 ? elements.length : elements.length <= 4 ? 2 : Math.min(3, Math.ceil(Math.sqrt(elements.length)));

  const sizes = elements.map((el) => computeNodeSize(el));
  const colWidths = new Array(cols).fill(0);
  const numRows = Math.ceil(elements.length / cols);
  const rowHeights = new Array(numRows).fill(0);

  elements.forEach((_, idx) => {
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    colWidths[col] = Math.max(colWidths[col], sizes[idx].width);
    rowHeights[row] = Math.max(rowHeights[row], sizes[idx].height);
  });

  const colX = [];
  let cx = marginX;
  for (let c = 0; c < cols; c++) {
    colX.push(cx);
    cx += colWidths[c] + gapX;
  }

  const rowY = [];
  let cy = marginY;
  for (let r = 0; r < numRows; r++) {
    rowY.push(cy);
    cy += rowHeights[r] + gapY;
  }

  elements.forEach((el, idx) => {
    const col = idx % cols;
    const row = Math.floor(idx / cols);
    el.position = {
      x: Math.round(colX[col] + (colWidths[col] - sizes[idx].width) / 2),
      y: Math.round(rowY[row]),
    };
  });
}

function hasOverlaps(elements) {
  const boxes = elements.map((el) => {
    const s = computeNodeSize(el);
    return { x: el.position.x, y: el.position.y, w: s.width, h: s.height };
  });
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i];
      const b = boxes[j];
      const pad = 24;
      if (a.x < b.x + b.w + pad && a.x + a.w + pad > b.x && a.y < b.y + b.h + pad && a.y + a.h + pad > b.y) {
        return true;
      }
    }
  }
  return false;
}

function ensurePositions(diagram) {
  const elements = diagram.elements || [];
  const missing = elements.some(
    (el) => !el.position || typeof el.position.x !== "number" || typeof el.position.y !== "number"
  );
  if (missing || hasOverlaps(elements)) {
    layoutDiagramDynamic(diagram);
  }
}

function applyAutoLayout() {
  if (!state.diagram) return;
  layoutDiagramDynamic(state.diagram);
  renderCanvas();
}

function pushVersion(summary) {
  if (!state.diagram) return;
  state.currentVersion = state.versions.length + 1;
  state.diagram.version = state.currentVersion;
  state.versions.push({
    version: state.currentVersion,
    summary,
    time: new Date().toLocaleTimeString("fr-FR", { hour: "2-digit", minute: "2-digit", second: "2-digit" }),
    diagram: clone(state.diagram),
  });
  els.versionLabel.textContent = `v${state.currentVersion}`;
  renderHistory();
}

function renderHistory() {
  if (state.versions.length === 0) {
    els.historyList.innerHTML = `<p class="empty-hint">Aucune version enregistrée.</p>`;
    return;
  }
  els.historyList.innerHTML = state.versions
    .slice()
    .reverse()
    .map(
      (v) => `
      <div class="history-item">
        <div>
          <strong>v${v.version}</strong> · ${escapeHtml(v.summary)}
          <div style="color:#64748b;font-size:10px">${v.time}</div>
        </div>
        ${
          v.version === state.currentVersion
            ? `<span class="chip">active</span>`
            : `<button class="btn btn-ghost btn-sm" data-restore="${v.version}">Restaurer</button>`
        }
      </div>`
    )
    .join("");
  els.historyList.querySelectorAll("[data-restore]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const targetV = Number(btn.getAttribute("data-restore"));
      const snap = state.versions.find((x) => x.version === targetV);
      if (!snap) return;
      state.diagram = clone(snap.diagram);
      state.selected = null;
      pushVersion(`Restauration v${targetV}`);
      renderAll();
      validateCurrentDiagram();
    });
  });
}

function renderValidation(val) {
  state.validation = val;
  if (!val) {
    els.validationBadge.className = "badge badge-neutral";
    els.validationBadge.textContent = "Aucun diagramme";
    els.validationDetails.innerHTML = `<p class="empty-hint">En attente d’un diagramme.</p>`;
    return;
  }
  if (val.is_valid && val.warning_count === 0) {
    els.validationBadge.className = "badge badge-ok";
    els.validationBadge.textContent = "UML Valide ✓";
    els.validationDetails.innerHTML = `<p class="empty-hint" style="color:#166534">Aucune erreur ni avertissement UML.</p>`;
    return;
  }
  if (val.is_valid) {
    els.validationBadge.className = "badge badge-warn";
    els.validationBadge.textContent = `Valide (${val.warning_count} avert.)`;
  } else {
    els.validationBadge.className = "badge badge-err";
    els.validationBadge.textContent = `${val.error_count} erreur(s) UML`;
  }
  const items = [
    ...(val.errors || []).map(
      (e) => `<div class="val-issue error"><strong>[${escapeHtml(e.code)}]</strong> ${escapeHtml(e.message)}</div>`
    ),
    ...(val.warnings || []).map(
      (w) => `<div class="val-issue warning"><strong>[${escapeHtml(w.code)}]</strong> ${escapeHtml(w.message)}</div>`
    ),
  ];
  els.validationDetails.innerHTML = items.join("");
}

function getBoxAnchor(cx, cy, w, h, tx, ty) {
  const dx = tx - cx;
  const dy = ty - cy;
  if (dx === 0 && dy === 0) return { x: cx, y: cy };
  const scaleX = (w / 2) / Math.abs(dx || 0.0001);
  const scaleY = (h / 2) / Math.abs(dy || 0.0001);
  const t = Math.min(scaleX, scaleY);
  return { x: cx + dx * t, y: cy + dy * t };
}

let _modalDownloadName = "diagramme.puml";
let _modalDownloadMime = "text/plain;charset=utf-8";

function openTextModal(title, content, filename = "resultat.txt", mime = "text/plain;charset=utf-8") {
  els.modalTitle.textContent = title;
  els.pumlCode.textContent = content;
  _modalDownloadName = filename;
  _modalDownloadMime = mime;
  els.pumlModal.classList.remove("hidden");
}

function renderUseCaseDiagram() {
  const elements = state.diagram.elements || [];
  const relations = state.diagram.relations || [];
  const actors = elements.filter((e) => e.kind === "actor");
  const ucs = elements.filter((e) => e.kind === "use_case");

  const posMap = new Map();
  const sysX = 270;
  const sysY = 40;
  const sysW = 460;
  const sysH = Math.max(260, ucs.length * 88 + 60);

  // Boîte système
  els.layerRelations.appendChild(svgEl("rect", {
    x: sysX, y: sysY, width: sysW, height: sysH, rx: 10,
    fill: "#f8fafc", stroke: "#475569", "stroke-width": 1.6,
  }));
  const sysTitle = svgEl("text", {
    x: sysX + sysW / 2, y: sysY + 24, "text-anchor": "middle",
    "font-size": 13, "font-weight": 700, fill: "#0f172a",
  });
  sysTitle.textContent = state.diagram.title || "Système";
  els.layerRelations.appendChild(sysTitle);

  actors.forEach((a, i) => {
    const x = 110;
    const y = 110 + i * Math.max(120, Math.floor((sysH - 40) / Math.max(1, actors.length)));
    posMap.set(a.id, { x, y, kind: "actor", w: 60, h: 72 });
  });
  ucs.forEach((u, i) => {
    const x = sysX + sysW / 2;
    const y = sysY + 82 + i * 82;
    posMap.set(u.id, { x, y, kind: "use_case", rx: 145, ry: 27 });
  });

  const maxH = Math.max(520, sysY + sysH + 60);
  els.svg.setAttribute("width", "900");
  els.svg.setAttribute("height", String(maxH));
  els.svg.style.width = "900px";
  els.svg.style.height = `${maxH}px`;

  relations.forEach((rel) => {
    const s = posMap.get(rel.source);
    const t = posMap.get(rel.target);
    if (!s || !t) return;
    const isStereo = rel.kind === "include" || rel.kind === "extend";
    const attrs = {
      x1: s.kind === "actor" ? s.x + 24 : s.x + (t.x > s.x ? 90 : -90),
      y1: s.y,
      x2: t.kind === "use_case" ? (s.x < t.x ? t.x - t.rx : t.x + t.rx) : t.x,
      y2: t.y,
      stroke: isStereo ? "#2563eb" : "#334155",
      "stroke-width": 1.6,
    };
    if (isStereo) {
      attrs["stroke-dasharray"] = "5 4";
      attrs["marker-end"] = "url(#arrow-open)";
    } else if (rel.kind === "inheritance") {
      attrs["marker-end"] = "url(#arrow-triangle)";
    }
    els.layerRelations.appendChild(svgEl("line", attrs));
    if (isStereo || rel.label) {
      const mx = (attrs.x1 + attrs.x2) / 2;
      const my = (attrs.y1 + attrs.y2) / 2 - 5;
      const lbl = svgEl("text", { x: mx, y: my, "text-anchor": "middle", "font-size": 10.5, fill: "#1d4ed8", "font-style": "italic" });
      lbl.textContent = isStereo ? `«${rel.kind}»` : rel.label;
      els.layerRelations.appendChild(lbl);
    }
  });

  actors.forEach((a) => {
    const p = posMap.get(a.id);
    const g = svgEl("g", { transform: `translate(${p.x}, ${p.y})` });
    g.appendChild(svgEl("circle", { cx: 0, cy: -22, r: 10, fill: "#fff", stroke: "#0f172a", "stroke-width": 1.8 }));
    g.appendChild(svgEl("line", { x1: 0, y1: -12, x2: 0, y2: 14, stroke: "#0f172a", "stroke-width": 1.8 }));
    g.appendChild(svgEl("line", { x1: -16, y1: -2, x2: 16, y2: -2, stroke: "#0f172a", "stroke-width": 1.8 }));
    g.appendChild(svgEl("line", { x1: 0, y1: 14, x2: -13, y2: 32, stroke: "#0f172a", "stroke-width": 1.8 }));
    g.appendChild(svgEl("line", { x1: 0, y1: 14, x2: 13, y2: 32, stroke: "#0f172a", "stroke-width": 1.8 }));
    const t = svgEl("text", { x: 0, y: 49, "text-anchor": "middle", "font-size": 12, "font-weight": 600, fill: "#0f172a" });
    t.textContent = a.name;
    g.appendChild(t);
    els.layerElements.appendChild(g);
  });

  ucs.forEach((u) => {
    const p = posMap.get(u.id);
    const g = svgEl("g", { transform: `translate(${p.x}, ${p.y})` });
    g.appendChild(svgEl("ellipse", { cx: 0, cy: 0, rx: p.rx, ry: p.ry, fill: "#eff6ff", stroke: "#1d4ed8", "stroke-width": 1.6 }));
    const t = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 11.5, "font-weight": 600, fill: "#0f172a" });
    t.textContent = u.name;
    g.appendChild(t);
    els.layerElements.appendChild(g);
  });
}

function renderSequenceDiagram() {
  const parts = state.diagram.elements || [];
  const msgs = (state.diagram.relations || []).slice().sort((a, b) => (a.order || 999) - (b.order || 999));
  const spacingX = Math.max(180, Math.min(240, 1000 / Math.max(1, parts.length)));
  const startX = 110;
  const topY = 48;
  const msgStartY = 128;
  const stepY = 58;
  const bottomY = msgStartY + msgs.length * stepY + 40;
  const totalW = Math.max(820, startX + parts.length * spacingX + 40);

  els.svg.setAttribute("width", String(totalW));
  els.svg.setAttribute("height", String(bottomY + 40));
  els.svg.style.width = `${totalW}px`;
  els.svg.style.height = `${bottomY + 40}px`;

  const xById = new Map();
  parts.forEach((p, i) => {
    const cx = startX + i * spacingX;
    xById.set(p.id, cx);
    // Ligne de vie en pointillés
    els.layerRelations.appendChild(svgEl("line", {
      x1: cx, y1: topY + 42, x2: cx, y2: bottomY,
      stroke: "#94a3b8", "stroke-width": 1.4, "stroke-dasharray": "6 5",
    }));
    // Boîte participant
    const bw = Math.max(116, Math.ceil(measureTextWidth(p.name, "600 12px Inter, sans-serif") + 28));
    const g = svgEl("g", { transform: `translate(${cx - bw / 2}, ${topY})` });
    g.appendChild(svgEl("rect", {
      x: 0, y: 0, width: bw, height: 42, rx: 6,
      fill: p.kind === "actor" ? "#fef3c7" : "#dbeafe", stroke: "#1e293b", "stroke-width": 1.5,
    }));
    const lbl = svgEl("text", { x: bw / 2, y: 25, "text-anchor": "middle", "font-size": 12, "font-weight": 650, fill: "#0f172a" });
    lbl.textContent = p.name;
    g.appendChild(lbl);
    els.layerElements.appendChild(g);
  });

  msgs.forEach((m, i) => {
    const x1 = xById.get(m.source);
    const x2 = xById.get(m.target);
    if (x1 === undefined || x2 === undefined) return;
    const y = msgStartY + i * stepY;
    const attrs = {
      x1, y1: y, x2, y2: y,
      stroke: m.kind === "return" ? "#475569" : "#0f172a",
      "stroke-width": 1.6,
      "marker-end": "url(#arrow-open)",
    };
    if (m.kind === "return") attrs["stroke-dasharray"] = "5 4";
    els.layerRelations.appendChild(svgEl("line", attrs));

    const num = m.order ? `${m.order}. ` : "";
    const txt = svgEl("text", {
      x: (x1 + x2) / 2, y: y - 8, "text-anchor": "middle",
      "font-size": 11.2, "font-weight": 500, fill: "#0f172a",
      "font-family": "ui-monospace, SFMono-Regular, Menlo, monospace",
    });
    txt.textContent = `${num}${m.label || ""}`;
    els.layerElements.appendChild(txt);
  });
}

function renderActivityOrStateDiagram() {
  const isState = state.diagram.diagram_type === "state";
  const nodes = state.diagram.elements || [];
  const edges = state.diagram.relations || [];

  // Placement topologique simple (BFS en couches)
  const adj = new Map();
  const indeg = new Map();
  nodes.forEach((n) => { adj.set(n.id, []); indeg.set(n.id, 0); });
  edges.forEach((e) => {
    if (adj.has(e.source) && indeg.has(e.target)) {
      adj.get(e.source).push(e.target);
      indeg.set(e.target, indeg.get(e.target) + 1);
    }
  });
  const layer = new Map();
  const roots = nodes.filter((n) => n.kind === "initial" || indeg.get(n.id) === 0);
  const queue = roots.map((n) => n.id);
  roots.forEach((n) => layer.set(n.id, 0));
  while (queue.length > 0) {
    const u = queue.shift();
    const lu = layer.get(u);
    for (const v of adj.get(u) || []) {
      if (!layer.has(v)) {
        layer.set(v, lu + 1);
        queue.push(v);
      }
    }
  }
  nodes.forEach((n, i) => { if (!layer.has(n.id)) layer.set(n.id, i); });

  const buckets = new Map();
  nodes.forEach((n) => {
    const lv = layer.get(n.id);
    if (!buckets.has(lv)) buckets.set(lv, []);
    buckets.get(lv).push(n);
  });

  const posMap = new Map();
  let maxRow = 0;
  let maxW = 860;
  for (const [lv, items] of buckets.entries()) {
    maxRow = Math.max(maxRow, lv);
    const totalSpan = (items.length - 1) * 260;
    const baseX = Math.max(460, totalSpan / 2 + 180);
    maxW = Math.max(maxW, baseX + totalSpan / 2 + 180);
    items.forEach((n, i) => {
      const cx = baseX - totalSpan / 2 + i * 260;
      const cy = 70 + lv * 120;
      const w = n.kind === "initial" || n.kind === "final" ? 30 : Math.max(130, Math.ceil(measureTextWidth(n.name || "", "600 12px Inter, sans-serif") + 38));
      const h = n.kind === "initial" || n.kind === "final" ? 30 : n.kind === "decision" || n.kind === "choice" ? 56 : 44;
      posMap.set(n.id, { cx, cy, w, h, node: n });
    });
  }
  const maxH = Math.max(520, (maxRow + 1) * 125 + 100);
  els.svg.setAttribute("width", String(maxW));
  els.svg.setAttribute("height", String(maxH));
  els.svg.style.width = `${maxW}px`;
  els.svg.style.height = `${maxH}px`;

  edges.forEach((rel) => {
    const s = posMap.get(rel.source);
    const t = posMap.get(rel.target);
    if (!s || !t) return;
    const p1 = getBoxAnchor(s.cx, s.cy, s.w, s.h, t.cx, t.cy);
    const p2 = getBoxAnchor(t.cx, t.cy, t.w, t.h, s.cx, s.cy);
    els.layerRelations.appendChild(svgEl("line", {
      x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y,
      stroke: "#334155", "stroke-width": 1.6, "marker-end": "url(#arrow-open)",
    }));
    const parts = [];
    if (isState) {
      if (rel.event) parts.push(rel.event);
      else if (rel.label) parts.push(rel.label);
      if (rel.guard) parts.push(`[${rel.guard}]`);
      if (rel.action) parts.push(`/ ${rel.action}`);
    } else {
      if (rel.guard) parts.push(`[${rel.guard}]`);
      else if (rel.label) parts.push(rel.label);
    }
    if (parts.length > 0) {
      const mx = (p1.x + p2.x) / 2;
      const my = (p1.y + p2.y) / 2 - 6;
      const lbl = svgEl("text", { x: mx, y: my, "text-anchor": "middle", "font-size": 10.5, fill: "#1d4ed8", "font-weight": 600 });
      lbl.textContent = parts.join(" ");
      els.layerElements.appendChild(lbl);
    }
  });

  nodes.forEach((n) => {
    const p = posMap.get(n.id);
    const g = svgEl("g", { transform: `translate(${p.cx}, ${p.cy})` });
    if (n.kind === "initial") {
      g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 12, fill: "#0f172a" }));
    } else if (n.kind === "final" || n.kind === "flow_final") {
      g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 14, fill: "#fff", stroke: "#0f172a", "stroke-width": 2 }));
      g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 8, fill: "#dc2626" }));
    } else if (n.kind === "decision" || n.kind === "choice" || n.kind === "merge") {
      const hw = p.w / 2;
      const hh = p.h / 2;
      g.appendChild(svgEl("polygon", {
        points: `0,${-hh} ${hw},0 0,${hh} ${-hw},0`,
        fill: "#fef3c7", stroke: "#b45309", "stroke-width": 1.6,
      }));
      const txt = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 10.8, "font-weight": 600, fill: "#78350f" });
      txt.textContent = n.name || "";
      g.appendChild(txt);
    } else if (n.kind === "fork" || n.kind === "join") {
      g.appendChild(svgEl("rect", { x: -75, y: -4, width: 150, height: 8, rx: 3, fill: "#0f172a" }));
    } else {
      g.appendChild(svgEl("rect", {
        x: -p.w / 2, y: -p.h / 2, width: p.w, height: p.h, rx: isState ? 10 : 20,
        fill: isState ? "#dcfce7" : "#dbeafe", stroke: isState ? "#166534" : "#1d4ed8", "stroke-width": 1.6,
      }));
      const txt = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 11.8, "font-weight": 600, fill: "#0f172a" });
      txt.textContent = n.name || n.id;
      g.appendChild(txt);
    }
    els.layerElements.appendChild(g);
  });
}

function renderCanvas() {
  els.layerRelations.innerHTML = "";
  els.layerElements.innerHTML = "";
  if (!state.diagram) return;
  els.diagramTitle.textContent = state.diagram.title || "Diagramme UML";

  const dtype = state.diagram.diagram_type || "class";
  if (dtype === "use_case") return renderUseCaseDiagram();
  if (dtype === "sequence") return renderSequenceDiagram();
  if (dtype === "activity" || dtype === "state") return renderActivityOrStateDiagram();

  ensurePositions(state.diagram);

  const metrics = new Map();
  let maxX = 1200;
  let maxY = 800;

  for (const el of state.diagram.elements || []) {
    const size = computeNodeSize(el);
    metrics.set(el.id, { ...size, x: el.position.x, y: el.position.y });
    maxX = Math.max(maxX, el.position.x + size.width + 120);
    maxY = Math.max(maxY, el.position.y + size.height + 120);
  }
  els.svg.setAttribute("width", String(maxX));
  els.svg.setAttribute("height", String(maxY));
  els.svg.style.width = `${maxX}px`;
  els.svg.style.height = `${maxY}px`;

  // 1. Relations
  for (const rel of state.diagram.relations || []) {
    const srcM = metrics.get(rel.source);
    const tgtM = metrics.get(rel.target);
    if (!srcM || !tgtM) continue;

    const scx = srcM.x + srcM.width / 2;
    const scy = srcM.y + srcM.height / 2;
    const tcx = tgtM.x + tgtM.width / 2;
    const tcy = tgtM.y + tgtM.height / 2;
    const p1 = getBoxAnchor(scx, scy, srcM.width, srcM.height, tcx, tcy);
    const p2 = getBoxAnchor(tcx, tcy, tgtM.width, tgtM.height, scx, scy);

    const isSelected = state.selected?.type === "relation" && state.selected.id === rel.id;
    const lineAttrs = {
      x1: p1.x,
      y1: p1.y,
      x2: p2.x,
      y2: p2.y,
      stroke: isSelected ? "#2563eb" : "#334155",
      "stroke-width": isSelected ? 2.6 : 1.6,
    };
    if (rel.kind === "realization" || rel.kind === "dependency") {
      lineAttrs["stroke-dasharray"] = "6 4";
    }
    if (rel.kind === "inheritance" || rel.kind === "realization") {
      lineAttrs["marker-end"] = "url(#arrow-triangle)";
    } else if (rel.kind === "composition") {
      lineAttrs["marker-start"] = "url(#diamond-filled)";
    } else if (rel.kind === "aggregation") {
      lineAttrs["marker-start"] = "url(#diamond-empty)";
    } else if (rel.kind === "dependency") {
      lineAttrs["marker-end"] = "url(#arrow-open)";
    }

    const g = svgEl("g");
    const hit = svgEl("line", {
      x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y,
      stroke: "transparent", "stroke-width": 14, class: "uml-rel-hit",
    });
    hit.addEventListener("click", (ev) => {
      ev.stopPropagation();
      state.selected = { type: "relation", id: rel.id };
      renderAll();
    });
    g.appendChild(svgEl("line", lineAttrs));
    g.appendChild(hit);

    if (rel.label) {
      const mx = (p1.x + p2.x) / 2;
      const my = (p1.y + p2.y) / 2 - 7;
      const lbl = svgEl("text", {
        x: mx, y: my, "text-anchor": "middle",
        "font-size": 11, fill: "#334155", "font-weight": 500,
      });
      lbl.textContent = rel.label;
      g.appendChild(lbl);
    }

    const dist = Math.hypot(p2.x - p1.x, p2.y - p1.y) || 1;
    const ux = (p2.x - p1.x) / dist;
    const uy = (p2.y - p1.y) / dist;
    if (rel.source_multiplicity) {
      const sm = svgEl("text", {
        x: p1.x + ux * 20 - uy * 12,
        y: p1.y + uy * 20 + ux * 12,
        "text-anchor": "middle", "font-size": 10.5, fill: "#475569", "font-weight": 600,
      });
      sm.textContent = rel.source_multiplicity;
      g.appendChild(sm);
    }
    if (rel.target_multiplicity) {
      const tm = svgEl("text", {
        x: p2.x - ux * 20 - uy * 12,
        y: p2.y - uy * 20 + ux * 12,
        "text-anchor": "middle", "font-size": 10.5, fill: "#475569", "font-weight": 600,
      });
      tm.textContent = rel.target_multiplicity;
      g.appendChild(tm);
    }

    els.layerRelations.appendChild(g);
  }

  // 2. Classes / Interfaces / Enums
  for (const el of state.diagram.elements || []) {
    const m = metrics.get(el.id);
    const isSelected = state.selected?.type === "element" && state.selected.id === el.id;

    const headerColor =
      el.kind === "interface" ? "#ede9fe" :
      el.kind === "abstract" ? "#fef3c7" :
      el.kind === "enum" ? "#dcfce7" : "#dbeafe";
    const borderColor = isSelected ? "#2563eb" : "#334155";

    const g = svgEl("g", {
      class: "uml-node",
      transform: `translate(${m.x}, ${m.y})`,
      "data-id": el.id,
    });

    // Ombre discrète + fond
    g.appendChild(svgEl("rect", {
      x: 2, y: 3, width: m.width, height: m.height, rx: 7, fill: "rgba(15,23,42,0.08)",
    }));
    g.appendChild(svgEl("rect", {
      x: 0, y: 0, width: m.width, height: m.height, rx: 7,
      fill: "#ffffff", stroke: borderColor, "stroke-width": isSelected ? 2.4 : 1.4,
    }));
    g.appendChild(svgEl("rect", {
      x: 0, y: 0, width: m.width, height: HEADER_HEIGHT, rx: 7,
      fill: headerColor, stroke: borderColor, "stroke-width": isSelected ? 2.4 : 1.4,
    }));
    g.appendChild(svgEl("rect", {
      x: 1, y: HEADER_HEIGHT - 8, width: m.width - 2, height: 8, fill: headerColor,
    }));

    const stereoText =
      el.kind === "interface" ? "«interface»" :
      el.kind === "abstract" ? "«abstract»" :
      el.kind === "enum" ? "«enum»" : "";
    if (stereoText) {
      const st = svgEl("text", {
        x: m.width / 2, y: 15, "text-anchor": "middle",
        "font-size": 10, fill: "#475569", "font-style": "italic",
      });
      st.textContent = stereoText;
      g.appendChild(st);
    }

    const titleEl = svgEl("text", {
      x: m.width / 2,
      y: stereoText ? 33 : 27,
      "text-anchor": "middle",
      "font-size": 13,
      "font-weight": 700,
      "font-style": el.kind === "abstract" ? "italic" : "normal",
      fill: "#0f172a",
    });
    titleEl.textContent = el.name || "(sans nom)";
    g.appendChild(titleEl);

    // Ligne séparatrice attributs / méthodes
    let curY = HEADER_HEIGHT;
    g.appendChild(svgEl("line", {
      x1: 0, y1: curY, x2: m.width, y2: curY, stroke: "#94a3b8", "stroke-width": 1,
    }));

    m.attrLines.forEach((line, i) => {
      const t = svgEl("text", {
        x: 10, y: curY + 17 + i * ROW_HEIGHT,
        "font-size": 11.2, fill: "#1e293b",
        "font-family": "ui-monospace, SFMono-Regular, Menlo, monospace",
      });
      t.textContent = line;
      g.appendChild(t);
    });
    curY += m.attrHeight;

    if (el.kind !== "enum") {
      g.appendChild(svgEl("line", {
        x1: 0, y1: curY, x2: m.width, y2: curY, stroke: "#cbd5e1", "stroke-width": 1,
      }));
      m.methodLines.forEach((line, i) => {
        const t = svgEl("text", {
          x: 10, y: curY + 17 + i * ROW_HEIGHT,
          "font-size": 11.2, fill: "#1e293b",
          "font-family": "ui-monospace, SFMono-Regular, Menlo, monospace",
        });
        t.textContent = line;
        g.appendChild(t);
      });
    }

    // Drag & drop souris
    g.addEventListener("pointerdown", (ev) => {
      ev.stopPropagation();
      const pt = clientToSvgPoint(ev);
      state.selected = { type: "element", id: el.id };
      state.dragging = {
        id: el.id,
        offsetX: pt.x - el.position.x,
        offsetY: pt.y - el.position.y,
      };
      renderCanvas();
      renderInspector();
    });

    els.layerElements.appendChild(g);
  }
}

function clientToSvgPoint(ev) {
  const rect = els.svg.getBoundingClientRect();
  return { x: ev.clientX - rect.left, y: ev.clientY - rect.top };
}

window.addEventListener("pointermove", (ev) => {
  if (!state.dragging || !state.diagram) return;
  const el = state.diagram.elements.find((x) => x.id === state.dragging.id);
  if (!el) return;
  const pt = clientToSvgPoint(ev);
  el.position.x = Math.max(10, Math.round(pt.x - state.dragging.offsetX));
  el.position.y = Math.max(10, Math.round(pt.y - state.dragging.offsetY));
  renderCanvas();
});

window.addEventListener("pointerup", () => {
  state.dragging = null;
});

els.svg.addEventListener("click", () => {
  if (state.selected) {
    state.selected = null;
    renderAll();
  }
});

function renderInspector() {
  if (!state.diagram || !state.selected) {
    els.inspectorBody.innerHTML = `<p class="empty-hint">Clique sur une classe ou une relation sur le diagramme pour l’éditer ou la supprimer.</p>`;
    return;
  }

  if (state.selected.type === "element") {
    const el = state.diagram.elements.find((x) => x.id === state.selected.id);
    if (!el) {
      state.selected = null;
      renderInspector();
      return;
    }
    const attrsHtml = (el.attributes || [])
      .map(
        (a, i) => `
        <div class="list-edit-item">
          <span>${escapeHtml(a.visibility || "-")}${escapeHtml(a.name)} : ${escapeHtml(a.type || "String")}</span>
          <button data-del-attr="${i}" title="Supprimer">×</button>
        </div>`
      )
      .join("");
    const methodsHtml = (el.methods || [])
      .map(
        (m, i) => `
        <div class="list-edit-item">
          <span>${escapeHtml(m.visibility || "+")}${escapeHtml(m.name)}() : ${escapeHtml(m.return_type || "void")}</span>
          <button data-del-method="${i}" title="Supprimer">×</button>
        </div>`
      )
      .join("");

    els.inspectorBody.innerHTML = `
      <div class="inspector-field">
        <label>Nom de la classe</label>
        <input id="editClassName" type="text" value="${escapeHtml(el.name)}" />
      </div>
      <div class="inspector-field">
        <label>Sorte</label>
        <select id="editClassKind">
          <option value="class" ${el.kind === "class" ? "selected" : ""}>Classe</option>
          <option value="abstract" ${el.kind === "abstract" ? "selected" : ""}>Classe abstraite</option>
          <option value="interface" ${el.kind === "interface" ? "selected" : ""}>Interface</option>
          <option value="enum" ${el.kind === "enum" ? "selected" : ""}>Énumération</option>
        </select>
      </div>
      <div class="inspector-field">
        <label>Attributs / Valeurs</label>
        ${attrsHtml || `<p class="empty-hint">Aucun attribut</p>`}
        <div class="mini-add-row">
          <input id="newAttrName" type="text" placeholder="nom" />
          <input id="newAttrType" type="text" placeholder="Type" value="String" />
          <button id="btnAddAttr" class="btn btn-secondary btn-sm">+</button>
        </div>
      </div>
      ${el.kind !== "enum" ? `
      <div class="inspector-field">
        <label>Méthodes</label>
        ${methodsHtml || `<p class="empty-hint">Aucune méthode</p>`}
        <div class="mini-add-row">
          <input id="newMethodName" type="text" placeholder="nom" />
          <input id="newMethodRet" type="text" placeholder="retour" value="void" />
          <button id="btnAddMethod" class="btn btn-secondary btn-sm">+</button>
        </div>
      </div>` : ""}
      <div class="btn-row">
        <button id="btnSaveElement" class="btn btn-primary btn-sm">Enregistrer (UC3)</button>
        <button id="btnDeleteElement" class="btn btn-danger btn-sm">Supprimer</button>
      </div>
    `;

    document.getElementById("btnSaveElement").addEventListener("click", async () => {
      el.name = document.getElementById("editClassName").value.trim();
      el.kind = document.getElementById("editClassKind").value;
      pushVersion(`Édition ${el.name}`);
      renderAll();
      await validateCurrentDiagram();
    });
    document.getElementById("btnDeleteElement").addEventListener("click", async () => {
      state.diagram.elements = state.diagram.elements.filter((x) => x.id !== el.id);
      state.diagram.relations = state.diagram.relations.filter((r) => r.source !== el.id && r.target !== el.id);
      state.selected = null;
      pushVersion(`Suppression ${el.name}`);
      renderAll();
      await validateCurrentDiagram();
    });
    document.getElementById("btnAddAttr").addEventListener("click", async () => {
      const name = document.getElementById("newAttrName").value.trim();
      const type = document.getElementById("newAttrType").value.trim() || "String";
      if (!name) return;
      el.attributes = el.attributes || [];
      el.attributes.push({ name, type, visibility: el.kind === "enum" ? "+" : "-" });
      renderAll();
      await validateCurrentDiagram();
    });
    els.inspectorBody.querySelectorAll("[data-del-attr]").forEach((b) => {
      b.addEventListener("click", async () => {
        el.attributes.splice(Number(b.getAttribute("data-del-attr")), 1);
        renderAll();
        await validateCurrentDiagram();
      });
    });
    const btnAddMethod = document.getElementById("btnAddMethod");
    if (btnAddMethod) {
      btnAddMethod.addEventListener("click", async () => {
        const name = document.getElementById("newMethodName").value.trim();
        const return_type = document.getElementById("newMethodRet").value.trim() || "void";
        if (!name) return;
        el.methods = el.methods || [];
        el.methods.push({ name, params: [], return_type, visibility: "+", is_abstract: false });
        renderAll();
        await validateCurrentDiagram();
      });
    }
    els.inspectorBody.querySelectorAll("[data-del-method]").forEach((b) => {
      b.addEventListener("click", async () => {
        el.methods.splice(Number(b.getAttribute("data-del-method")), 1);
        renderAll();
        await validateCurrentDiagram();
      });
    });
    return;
  }

  // Relation
  const rel = state.diagram.relations.find((x) => x.id === state.selected.id);
  if (!rel) return;
  els.inspectorBody.innerHTML = `
    <div class="inspector-field">
      <label>Type de relation</label>
      <select id="editRelKind">
        <option value="association" ${rel.kind === "association" ? "selected" : ""}>Association</option>
        <option value="aggregation" ${rel.kind === "aggregation" ? "selected" : ""}>Agrégation</option>
        <option value="composition" ${rel.kind === "composition" ? "selected" : ""}>Composition</option>
        <option value="inheritance" ${rel.kind === "inheritance" ? "selected" : ""}>Héritage</option>
        <option value="realization" ${rel.kind === "realization" ? "selected" : ""}>Réalisation</option>
        <option value="dependency" ${rel.kind === "dependency" ? "selected" : ""}>Dépendance</option>
      </select>
    </div>
    <div class="grid-2 inspector-field">
      <label>Mult. source <input id="editRelSrcM" type="text" value="${escapeHtml(rel.source_multiplicity || "")}" /></label>
      <label>Mult. cible <input id="editRelTgtM" type="text" value="${escapeHtml(rel.target_multiplicity || "")}" /></label>
    </div>
    <div class="inspector-field">
      <label>Libellé</label>
      <input id="editRelLabel" type="text" value="${escapeHtml(rel.label || "")}" />
    </div>
    <div class="btn-row">
      <button id="btnSaveRel" class="btn btn-primary btn-sm">Enregistrer</button>
      <button id="btnDeleteRel" class="btn btn-danger btn-sm">Supprimer</button>
    </div>
  `;
  document.getElementById("btnSaveRel").addEventListener("click", async () => {
    rel.kind = document.getElementById("editRelKind").value;
    rel.source_multiplicity = document.getElementById("editRelSrcM").value.trim() || null;
    rel.target_multiplicity = document.getElementById("editRelTgtM").value.trim() || null;
    rel.label = document.getElementById("editRelLabel").value.trim() || null;
    pushVersion("Édition relation");
    renderAll();
    await validateCurrentDiagram();
  });
  document.getElementById("btnDeleteRel").addEventListener("click", async () => {
    state.diagram.relations = state.diagram.relations.filter((x) => x.id !== rel.id);
    state.selected = null;
    pushVersion("Suppression relation");
    renderAll();
    await validateCurrentDiagram();
  });
}

function renderAll() {
  renderCanvas();
  renderInspector();
}

async function validateCurrentDiagram() {
  if (!state.diagram) return;
  try {
    const val = await apiJson("/api/v1/ai/validate", "POST", { diagram: state.diagram });
    renderValidation(val);
  } catch (err) {
    console.error(err);
  }
}

function renderInconsistencies(data) {
  const list = data.incoherences || [];
  els.inconsistencyCount.textContent = String(list.length);
  if (list.length === 0) {
    els.inconsistencyList.innerHTML = `<p class="empty-hint" style="color:#166534">Aucune incohérence détectée : le texte est prêt pour la génération !</p>`;
    return;
  }
  els.inconsistencyList.innerHTML = list
    .map(
      (inc) => `
      <div class="inc-item ${escapeHtml(inc.severite || "majeure")}">
        <div class="inc-meta">${escapeHtml(inc.type)} · ${escapeHtml(inc.severite)}</div>
        <div>${escapeHtml(inc.description)}</div>
        ${inc.suggestion ? `<div class="inc-suggestion">→ ${escapeHtml(inc.suggestion)}</div>` : ""}
      </div>`
    )
    .join("");
}

function downloadFile(filename, content, mimeType) {
  const blob = new Blob([content], { type: mimeType });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

// ---------- Actions ----------

els.btnAnalyze.addEventListener("click", async () => {
  const text = els.inputText.value.trim();
  if (!text) return showStatus("Saisis d’abord une description.", "error");
  els.btnAnalyze.disabled = true;
  showStatus("Analyse des incohérences en cours...");
  try {
    const data = await apiJson("/api/v1/ai/analyze", "POST", {
      text,
      provider: els.providerSelect.value,
    });
    renderInconsistencies(data);
    showStatus(
      `Analyse terminée (${data.provider}) : ${data.incoherences.length} anomalie(s).`,
      data.incoherences.length === 0 ? "success" : "info"
    );
  } catch (err) {
    showStatus(err.message, "error");
  } finally {
    els.btnAnalyze.disabled = false;
  }
});

els.btnGenerate.addEventListener("click", async () => {
  const text = els.inputText.value.trim();
  if (!text) return showStatus("Saisis d’abord une description.", "error");
  els.btnGenerate.disabled = true;
  showStatus("Génération IA + validation UML en cours...");
  try {
    const data = await apiJson("/api/v1/ai/generate", "POST", {
      text,
      diagram_type: els.diagramTypeSelect.value,
      provider: els.providerSelect.value,
    });
    state.diagram = data.diagram;
    state.plantuml = data.plantuml || "";
    state.selected = null;
    if (state.diagram.diagram_type === "class") layoutDiagramDynamic(state.diagram);
    pushVersion(`Génération ${state.diagram.diagram_type} (${data.provider})`);
    renderAll();
    renderValidation(data.validation);
    showStatus(
      `Diagramme généré et validé en ${data.attempts} essai(s) (${data.provider} · ${data.model}).`,
      "success"
    );
  } catch (err) {
    showStatus(err.message, "error");
    if (err.payload?.validation) renderValidation(err.payload.validation);
  } finally {
    els.btnGenerate.disabled = false;
  }
});

async function sendChatCorrection() {
  const message = els.chatInput.value.trim();
  if (!message) return;
  if (!state.diagram) return appendChat("err", "Génère d’abord un diagramme avant de dialoguer.");

  appendChat("user", message);
  els.chatInput.value = "";
  els.btnChatSend.disabled = true;
  try {
    const data = await apiJson("/api/v1/ai/correct", "POST", {
      diagram: state.diagram,
      message,
      provider: els.providerSelect.value,
    });
    if (data.status === "clarification") {
      appendChat("ai", data.question);
    } else if (data.status === "invalid") {
      appendChat("err", data.error);
      renderValidation(data.validation);
    } else if (data.status === "ok") {
      state.diagram = data.diagram;
      state.plantuml = data.plantuml || "";
      pushVersion("Correction IA (UC4)");
      renderAll();
      renderValidation(data.validation);
      appendChat("ai", `Diagramme mis à jour (v${state.currentVersion}) et validé ✓`);
    }
  } catch (err) {
    appendChat("err", err.message);
  } finally {
    els.btnChatSend.disabled = false;
  }
}

els.btnChatSend.addEventListener("click", sendChatCorrection);
els.chatInput.addEventListener("keydown", (ev) => {
  if (ev.key === "Enter") sendChatCorrection();
});

els.btnAddClass.addEventListener("click", async () => {
  if (!state.diagram) {
    state.diagram = {
      title: "Nouveau diagramme",
      diagram_type: "class",
      version: 1,
      schema_version: "1.0",
      elements: [],
      relations: [],
    };
  }
  const n = state.diagram.elements.length + 1;
  const id = `c_nouvelle_${Date.now()}`;
  const el = {
    id,
    name: `Classe${n}`,
    kind: "class",
    attributes: [{ name: "id", type: "int", visibility: "-" }],
    methods: [],
    position: { x: 80 + (n % 4) * 210, y: 80 + Math.floor(n / 4) * 180 },
  };
  state.diagram.elements.push(el);
  state.selected = { type: "element", id };
  pushVersion(`Ajout ${el.name}`);
  renderAll();
  await validateCurrentDiagram();
});

els.btnAddRelation.addEventListener("click", () => {
  if (!state.diagram || state.diagram.elements.length < 2) {
    showStatus("Ajoute au moins 2 classes pour créer une relation.", "error");
    return;
  }
  const opts = state.diagram.elements
    .map((e) => `<option value="${escapeHtml(e.id)}">${escapeHtml(e.name)}</option>`)
    .join("");
  els.relSource.innerHTML = opts;
  els.relTarget.innerHTML = opts;
  if (state.diagram.elements.length > 1) {
    els.relTarget.selectedIndex = 1;
  }
  els.relationModal.classList.remove("hidden");
});

els.btnRelCancel.addEventListener("click", () => els.relationModal.classList.add("hidden"));
els.btnRelConfirm.addEventListener("click", async () => {
  const rel = {
    id: `r_${Date.now()}`,
    kind: els.relKind.value,
    source: els.relSource.value,
    target: els.relTarget.value,
    source_multiplicity: els.relSrcMult.value.trim() || null,
    target_multiplicity: els.relTgtMult.value.trim() || null,
    label: els.relLabel.value.trim() || null,
  };
  state.diagram.relations.push(rel);
  els.relationModal.classList.add("hidden");
  els.relSrcMult.value = "";
  els.relTgtMult.value = "";
  els.relLabel.value = "";
  pushVersion("Ajout relation");
  renderAll();
  await validateCurrentDiagram();
});

els.btnAutoLayout.addEventListener("click", applyAutoLayout);
els.btnToggleHistory.addEventListener("click", () => els.historyCard.classList.toggle("hidden"));

els.btnExportPuml.addEventListener("click", async () => {
  if (!state.diagram) return;
  try {
    const data = await apiJson("/api/v1/export/plantuml", "POST", { diagram: state.diagram });
    state.plantuml = data.plantuml;
    openTextModal("Code PlantUML (UC10)", data.plantuml, "diagramme.puml", "text/plain;charset=utf-8");
  } catch (err) {
    showStatus(err.message, "error");
    if (err.payload?.validation) renderValidation(err.payload.validation);
  }
});

els.btnExportJava.addEventListener("click", async () => {
  if (!state.diagram) return;
  try {
    const data = await apiJson("/api/v1/export/java", "POST", { diagram: state.diagram });
    openTextModal("Code Java généré (UC14)", data.java, "modele.java", "text/plain;charset=utf-8");
  } catch (err) {
    showStatus(err.message, "error");
  }
});

els.btnExplain.addEventListener("click", async () => {
  if (!state.diagram) return;
  els.btnExplain.disabled = true;
  try {
    const data = await apiJson("/api/v1/ai/explain", "POST", {
      diagram: state.diagram,
      provider: els.providerSelect.value,
    });
    openTextModal(`Explication IA — UC6 (${data.provider})`, data.explanation, "explication.md", "text/markdown;charset=utf-8");
  } catch (err) {
    showStatus(err.message, "error");
  } finally {
    els.btnExplain.disabled = false;
  }
});

els.btnEvaluate.addEventListener("click", async () => {
  if (!state.diagram) return;
  els.btnEvaluate.disabled = true;
  try {
    const data = await apiJson("/api/v1/ai/evaluate", "POST", {
      diagram: state.diagram,
      provider: els.providerSelect.value,
    });
    const text = [
      `Score estimé : ${data.score ?? "N/A"} / 100`,
      `Fournisseur : ${data.provider} (${data.model})`,
      "",
      `Résumé : ${data.summary || ""}`,
      "",
      "Erreurs / Oublis :",
      ...(data.errors?.length ? data.errors.map((e) => `- ${e}`) : ["- Aucune erreur majeure signalée."]),
      "",
      "Conseils d'amélioration :",
      ...(data.advice?.length ? data.advice.map((a) => `- ${a}`) : ["- RAS."]),
    ].join("\n");
    openTextModal("Évaluation IA — UC7", text, "evaluation.txt", "text/plain;charset=utf-8");
  } catch (err) {
    showStatus(err.message, "error");
  } finally {
    els.btnEvaluate.disabled = false;
  }
});

els.btnPumlClose.addEventListener("click", () => els.pumlModal.classList.add("hidden"));
els.btnPumlCopy.addEventListener("click", () => navigator.clipboard?.writeText(els.pumlCode.textContent));
els.btnPumlDownload.addEventListener("click", () => downloadFile(_modalDownloadName, els.pumlCode.textContent, _modalDownloadMime));

els.btnExportSvg.addEventListener("click", () => {
  if (!state.diagram) return;
  const serialized = new XMLSerializer().serializeToString(els.svg);
  downloadFile("diagramme.svg", serialized, "image/svg+xml;charset=utf-8");
});

els.btnExportJson.addEventListener("click", () => {
  if (!state.diagram) return;
  downloadFile("diagramme.json", JSON.stringify(state.diagram, null, 2), "application/json;charset=utf-8");
});

// ---------- Initialisation ----------

async function init() {
  try {
    const health = await apiJson("/api/v1/health");
    state.availableProviders = health.available_providers || ["mock"];
    if (!state.availableProviders.includes("gemini")) {
      els.providerSelect.value = "mock";
    } else {
      els.providerSelect.value = "gemini";
    }

    const { presets } = await apiJson("/api/v1/presets");
    els.presetsContainer.innerHTML = presets
      .map(
        (p, i) =>
          `<button class="preset-btn ${p.kind === "tricky" ? "tricky" : ""}" data-preset="${i}">${escapeHtml(p.label)}</button>`
      )
      .join("");
    els.presetsContainer.querySelectorAll("[data-preset]").forEach((btn) => {
      btn.addEventListener("click", () => {
        const p = presets[Number(btn.getAttribute("data-preset"))];
        els.inputText.value = p.text;
        els.inconsistencyCount.textContent = "0";
        els.inconsistencyList.innerHTML = `<p class="empty-hint">Clique sur « Analyser » pour vérifier ce nouvel énoncé.</p>`;
        clearStatus();
      });
    });
    if (presets.length > 0) els.inputText.value = presets[0].text;

    const sample = await apiJson("/api/v1/sample-diagram");
    state.diagram = sample.diagram;
    state.plantuml = sample.plantuml;
    pushVersion("Exemple initial");
    renderAll();
    renderValidation(sample.validation);
  } catch (err) {
    showStatus(`Initialisation impossible : ${err.message}`, "error");
  }
}

init();
