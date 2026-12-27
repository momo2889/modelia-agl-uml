/* Modelia — Application web de modélisation UML (interface sobre et professionnelle).
 * Gère : authentification JWT, projets, versions, partages (lecture/modification/export),
 * 5 types de diagrammes UML, mode automatique, export PNG/SVG/PlantUML/Java/JSON, admin.
 */

const SVG_NS = "http://www.w3.org/2000/svg";
const TOKEN_KEY = "modelia_jwt_token";
const _measureCtx = document.createElement("canvas").getContext("2d");

const TYPE_LABELS = {
  auto: "Auto",
  class: "Classes",
  use_case: "Cas d’utilisation",
  sequence: "Séquence",
  activity: "Activités",
  state: "États",
};

const TYPE_HELPERS = {
  auto: "Le système analyse le texte et sélectionne la vue la plus pertinente.",
  class: "Modélise les entités, leurs attributs, méthodes et relations.",
  use_case: "Présente les acteurs et les fonctionnalités du système.",
  sequence: "Décrit l’ordre chronologique des échanges entre composants.",
  activity: "Représente un processus étape par étape avec décisions et branches.",
  state: "Suit le cycle de vie et les changements de statut d’un objet.",
};

const state = {
  token: localStorage.getItem(TOKEN_KEY) || null,
  user: null,
  projects: [],
  selectedProjectId: null,
  sharedDiagrams: [],
  dashFilter: "all",
  dashQuery: "",
  examples: [],
  selectedType: "auto",
  lastPromptText: "",
  sharePermissionChoice: "read",
  currentDiagram: null,
  dragging: null,
  zoom: 1,
  resultDownload: { name: "export.txt", mime: "text/plain;charset=utf-8" },
};

const $ = (id) => document.getElementById(id);

function esc(v) {
  return String(v ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;");
}

function toast(msg, kind = "info") {
  const el = document.createElement("div");
  el.className = `toast ${kind === "ok" ? "ok" : kind === "err" ? "err" : ""}`;
  el.textContent = msg;
  $("toastStack").appendChild(el);
  setTimeout(() => el.remove(), 3400);
}

function measure(text, font) {
  if (!_measureCtx) return String(text || "").length * 7.2;
  _measureCtx.font = font;
  return _measureCtx.measureText(String(text || "")).width;
}

function svgEl(tag, attrs = {}) {
  const n = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs)) n.setAttribute(k, String(v));
  return n;
}

function downloadBlob(filename, blob) {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

function downloadText(filename, content, mime = "text/plain;charset=utf-8") {
  downloadBlob(filename, new Blob([content], { type: mime }));
}

function exportSvgAsPng(filename) {
  const svg = $("studioSvg");
  const w = Number(svg.getAttribute("width")) || 1000;
  const h = Number(svg.getAttribute("height")) || 650;
  const serialized = new XMLSerializer().serializeToString(svg);
  const svgBlob = new Blob([serialized], { type: "image/svg+xml;charset=utf-8" });
  const url = URL.createObjectURL(svgBlob);
  const img = new Image();
  img.onload = () => {
    const scale = 2; // PNG net (2x)
    const canvas = document.createElement("canvas");
    canvas.width = w * scale;
    canvas.height = h * scale;
    const ctx = canvas.getContext("2d");
    ctx.fillStyle = "#FFFFFF";
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.scale(scale, scale);
    ctx.drawImage(img, 0, 0);
    URL.revokeObjectURL(url);
    canvas.toBlob((blob) => {
      if (blob) {
        downloadBlob(filename, blob);
        toast("Image PNG exportée.", "ok");
      }
    }, "image/png");
  };
  img.onerror = () => {
    URL.revokeObjectURL(url);
    toast("Export PNG impossible sur ce navigateur — utilisez SVG.", "err");
  };
  img.src = url;
}

async function api(path, method = "GET", body = null) {
  const headers = {};
  if (body !== null) headers["Content-Type"] = "application/json";
  if (state.token) headers["Authorization"] = `Bearer ${state.token}`;
  const resp = await fetch(path, {
    method,
    headers,
    body: body !== null ? JSON.stringify(body) : undefined,
  });
  if (resp.status === 204) return null;
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    if (resp.status === 401 && path !== "/api/v1/auth/login") logout();
    const err = new Error(data.error || `Erreur (${resp.status})`);
    err.status = resp.status;
    err.payload = data;
    throw err;
  }
  return data;
}

function showView(name) {
  $("viewAuth").classList.toggle("hidden", name !== "auth");
  $("viewDashboard").classList.toggle("hidden", name !== "dashboard");
  $("viewStudio").classList.toggle("hidden", name !== "studio");
  $("viewAdmin").classList.toggle("hidden", name !== "admin");
}

function openModal(id) { $(id).classList.remove("hidden"); }
function closeModal(id) { $(id).classList.add("hidden"); }
document.querySelectorAll("[data-close]").forEach((btn) => {
  btn.addEventListener("click", () => closeModal(btn.getAttribute("data-close")));
});

function logout() {
  state.token = null;
  state.user = null;
  state.currentDiagram = null;
  localStorage.removeItem(TOKEN_KEY);
  showView("auth");
}

// ---------- Auth ----------
$("tabLogin").addEventListener("click", () => {
  $("tabLogin").classList.add("active");
  $("tabRegister").classList.remove("active");
  $("loginForm").classList.remove("hidden");
  $("registerForm").classList.add("hidden");
});
$("tabRegister").addEventListener("click", () => {
  $("tabRegister").classList.add("active");
  $("tabLogin").classList.remove("active");
  $("registerForm").classList.remove("hidden");
  $("loginForm").classList.add("hidden");
});

$("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await api("/api/v1/auth/login", "POST", {
      email: $("loginEmail").value.trim(),
      password: $("loginPassword").value,
    });
    state.token = res.access_token;
    state.user = res.user;
    localStorage.setItem(TOKEN_KEY, state.token);
    await enterApp();
  } catch (err) {
    toast(err.message, "err");
  }
});

$("registerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await api("/api/v1/auth/register", "POST", {
      first_name: $("regFirstName").value.trim(),
      last_name: $("regLastName").value.trim(),
      email: $("regEmail").value.trim(),
      password: $("regPassword").value,
    });
    state.token = res.access_token;
    state.user = res.user;
    localStorage.setItem(TOKEN_KEY, state.token);
    toast("Compte créé.", "ok");
    await enterApp();
  } catch (err) {
    toast(err.message, "err");
  }
});

$("btnLogoutDash").addEventListener("click", logout);
$("btnLogoutAdmin").addEventListener("click", logout);

async function enterApp() {
  if (state.user.role === "admin") {
    $("adminUserBadge").textContent = `${state.user.first_name} ${state.user.last_name}`;
    showView("admin");
    await loadAdminData();
    return;
  }
  $("dashUserBadge").textContent = `${state.user.first_name} ${state.user.last_name}`;
  $("dashGreeting").textContent = `Bonjour ${state.user.first_name}`;
  showView("dashboard");
  await loadDashboard();
}

// ---------- Dashboard ----------
document.querySelectorAll(".filter-btn").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.dashFilter = btn.getAttribute("data-filter");
    document.querySelectorAll(".filter-btn").forEach((b) => b.classList.toggle("active", b === btn));
    renderDashboard();
  });
});

$("dashSearch").addEventListener("input", (e) => {
  state.dashQuery = e.target.value.trim().toLowerCase();
  renderDashboard();
});

async function loadDashboard() {
  const [projData, sharedData] = await Promise.all([
    api("/api/v1/projects"),
    api("/api/v1/diagrams/shared-with-me"),
  ]);
  state.projects = projData.projects || [];
  state.sharedDiagrams = sharedData.diagrams || [];
  renderDashboard();
}

function renderDashboard() {
  const q = state.dashQuery;
  const showMine = state.dashFilter === "all" || state.dashFilter === "mine";
  const showShared = state.dashFilter === "all" || state.dashFilter === "shared";

  $("secProjects").classList.toggle("hidden", !showMine);
  $("selectedProjectSection").classList.toggle("hidden", !showMine || !state.selectedProjectId);
  $("secShared").classList.toggle("hidden", !showShared);

  const filteredProjects = state.projects.filter(
    (p) => !q || p.name.toLowerCase().includes(q) || (p.description || "").toLowerCase().includes(q)
  );
  $("projectsCount").textContent = String(filteredProjects.length);
  const pg = $("projectsGrid");
  pg.innerHTML = filteredProjects.length
    ? filteredProjects
        .map(
          (p) => `
      <article class="item-card ${state.selectedProjectId === p.id ? "selected" : ""}" data-proj="${esc(p.id)}">
        <h3>${esc(p.name)}</h3>
        <p>${esc(p.description || "Projet de modélisation")}</p>
        <div class="item-meta">
          <span>${p.diagram_count || 0} diagramme(s)</span>
          <span class="tag perm-owner">Propriétaire</span>
        </div>
      </article>`
        )
        .join("")
    : `<div class="empty-card">Aucun projet correspondant.</div>`;
  pg.querySelectorAll("[data-proj]").forEach((card) => {
    card.addEventListener("click", () => selectProject(card.getAttribute("data-proj")));
  });

  const filteredShared = state.sharedDiagrams.filter(
    (d) => !q || d.title.toLowerCase().includes(q) || (d.owner_name || "").toLowerCase().includes(q)
  );
  $("sharedCount").textContent = String(filteredShared.length);
  const sg = $("sharedGrid");
  sg.innerHTML = filteredShared.length
    ? filteredShared
        .map(
          (d) => `
      <article class="item-card" data-open-diag="${esc(d.id)}">
        <h3>${esc(d.title)}</h3>
        <p>De ${esc(d.owner_name || d.owner_email)}${d.can_export === false ? " · export désactivé" : ""}</p>
        <div class="item-meta">
          <span>${esc(TYPE_LABELS[d.type] || d.type)} · v${d.current_version}</span>
          <span class="tag ${d.permission === "write" ? "perm-write" : "perm-read"}">
            ${d.permission === "write" ? "Modification" : "Lecture seule"}
          </span>
        </div>
      </article>`
        )
        .join("")
    : `<div class="empty-card">Aucun diagramme partagé avec vous.</div>`;
  sg.querySelectorAll("[data-open-diag]").forEach((card) => {
    card.addEventListener("click", () => openExistingDiagram(card.getAttribute("data-open-diag")));
  });

  if (showMine) {
    if (state.selectedProjectId && state.projects.some((p) => p.id === state.selectedProjectId)) {
      selectProject(state.selectedProjectId, true);
    } else if (state.projects.length > 0 && !state.selectedProjectId) {
      selectProject(state.projects[0].id, true);
    } else {
      $("selectedProjectSection").classList.add("hidden");
    }
  }
}

async function selectProject(projectId, silent = false) {
  state.selectedProjectId = projectId;
  const proj = state.projects.find((p) => p.id === projectId);
  if (!proj) return;
  if (!silent) {
    document.querySelectorAll("[data-proj]").forEach((c) => c.classList.toggle("selected", c.getAttribute("data-proj") === projectId));
  }
  $("selectedProjectSection").classList.remove("hidden");
  $("selectedProjectTitle").textContent = proj.name;

  const { diagrams } = await api(`/api/v1/projects/${projectId}/diagrams`);
  const grid = $("projectDiagramsGrid");
  grid.innerHTML = (diagrams && diagrams.length)
    ? diagrams
        .map(
          (d) => `
      <article class="item-card" data-open-diag="${esc(d.id)}">
        <h3>${esc(d.title)}</h3>
        <p>${esc(TYPE_LABELS[d.type] || d.type)}</p>
        <div class="item-meta">
          <span>Version ${d.current_version}</span>
          <span>Ouvrir →</span>
        </div>
      </article>`
        )
        .join("")
    : `<div class="empty-card">Aucun diagramme dans ce projet.</div>`;
  grid.querySelectorAll("[data-open-diag]").forEach((card) => {
    card.addEventListener("click", () => openExistingDiagram(card.getAttribute("data-open-diag")));
  });
}

$("btnNewProject").addEventListener("click", () => {
  $("newProjName").value = "";
  $("newProjDesc").value = "";
  openModal("modalProject");
});
$("btnConfirmProject").addEventListener("click", async () => {
  const name = $("newProjName").value.trim();
  if (!name) return toast("Indiquez un nom de projet.", "err");
  try {
    const p = await api("/api/v1/projects", "POST", { name, description: $("newProjDesc").value.trim() });
    closeModal("modalProject");
    state.selectedProjectId = p.id;
    toast("Projet créé.", "ok");
    await loadDashboard();
  } catch (err) {
    toast(err.message, "err");
  }
});

$("btnDeleteProject").addEventListener("click", async () => {
  if (!state.selectedProjectId) return;
  if (!confirm("Supprimer ce projet et tous ses diagrammes ?")) return;
  try {
    await api(`/api/v1/projects/${state.selectedProjectId}`, "DELETE");
    state.selectedProjectId = null;
    toast("Projet supprimé.", "ok");
    await loadDashboard();
  } catch (err) {
    toast(err.message, "err");
  }
});

function openNewDiagramStudio() {
  if (!state.selectedProjectId && state.projects.length > 0) state.selectedProjectId = state.projects[0].id;
  state.currentDiagram = null;
  state.zoom = 1;
  state.selectedType = "auto";
  $("diagramTypeSelect").value = "auto";
  $("typeHelperText").textContent = TYPE_HELPERS.auto;
  $("analysisBox").classList.add("hidden");
  $("manualToolsBox").classList.add("hidden");
  $("autoReasonBanner").classList.add("hidden");
  $("studioDocTitle").textContent = "Nouveau diagramme";
  $("studioTypeBadge").textContent = "Auto";
  $("studioVersionPill").textContent = "Brouillon";
  setPermissionUI("owner", true);
  setValidationPill(null);
  $("emptyCanvasState").classList.remove("hidden");
  $("canvasScroll").classList.add("hidden");
  $("floatingChat").classList.add("hidden");
  $("chatFeedback").classList.add("hidden");
  showView("studio");
}

$("btnQuickCreate").addEventListener("click", openNewDiagramStudio);
$("btnNewDiagramInProject").addEventListener("click", openNewDiagramStudio);
$("btnBackToDash").addEventListener("click", async () => {
  showView("dashboard");
  await loadDashboard();
});

$("btnToggleSidebar").addEventListener("click", () => {
  $("studioBody").classList.toggle("sidebar-collapsed");
});

async function openExistingDiagram(diagramId) {
  try {
    const d = await api(`/api/v1/diagrams/${diagramId}`);
    state.currentDiagram = d;
    state.selectedType = d.type;
    state.zoom = 1;
    $("diagramTypeSelect").value = d.type;
    $("typeHelperText").textContent = TYPE_HELPERS[d.type] || "";
    $("analysisBox").classList.add("hidden");
    $("manualToolsBox").classList.add("hidden");
    $("autoReasonBanner").classList.add("hidden");
    $("studioDocTitle").textContent = d.title;
    $("studioTypeBadge").textContent = TYPE_LABELS[d.type] || d.type;
    $("studioVersionPill").textContent = `v${d.current_version}`;
    setPermissionUI(d.permission || "read", d.can_export !== false);
    setValidationPill(d.validation);
    renderStudioDiagram();
    showView("studio");
  } catch (err) {
    toast(err.message, "err");
  }
}

function setPermissionUI(perm, canExport = true) {
  const pill = $("studioPermPill");
  const isReadOnly = perm === "read";
  const isOwner = perm === "owner";
  pill.className = `tag ${isOwner ? "perm-owner" : perm === "write" ? "perm-write" : "perm-read"}`;
  pill.textContent = isOwner ? "Propriétaire" : perm === "write" ? "Modification" : "Lecture seule";

  const notices = [];
  if (isReadOnly) notices.push("Ce diagramme est partagé en lecture seule (modification désactivée).");
  if (!isOwner && !canExport) notices.push("L’export de ce diagramme a été désactivé par son propriétaire.");
  $("readOnlyBanner").classList.toggle("hidden", notices.length === 0);
  $("accessNoticeText").textContent = notices.join(" ");

  $("btnStudioShare").classList.toggle("hidden", !isOwner || !state.currentDiagram);
  $("btnGenerateDiagram").disabled = isReadOnly && Boolean(state.currentDiagram);
  $("studioChatInput").disabled = isReadOnly;
  $("btnStudioChatSend").disabled = isReadOnly;

  // Respect strict du droit d'export côté interface (doublé par HTTP 403 côté serveur)
  document.querySelectorAll("[data-export]").forEach((btn) => {
    btn.disabled = !isOwner && !canExport;
  });
  $("btnToggleManual").disabled = isReadOnly;
}

function setValidationPill(val) {
  const p = $("studioValidPill");
  if (!val) { p.className = "valid-tag neutral"; p.textContent = "Prêt"; return; }
  if (val.is_valid && (val.warning_count || 0) === 0) { p.className = "valid-tag ok"; p.textContent = "Valide"; }
  else if (val.is_valid) { p.className = "valid-tag warn"; p.textContent = `${val.warning_count} avert.`; }
  else { p.className = "valid-tag err"; p.textContent = `${val.error_count} erreur(s)`; }
}

// ---------- Type & Examples ----------
$("diagramTypeSelect").addEventListener("change", (e) => {
  state.selectedType = e.target.value;
  $("typeHelperText").textContent = TYPE_HELPERS[state.selectedType] || "";
  $("studioTypeBadge").textContent = TYPE_LABELS[state.selectedType] || state.selectedType;
});

function populateExamples() {
  const sel = $("exampleSelect");
  sel.innerHTML = `<option value="">Exemples…</option>` + state.examples
    .map((ex, i) => `<option value="${i}">${esc(ex.title)}</option>`)
    .join("");
}

$("exampleSelect").addEventListener("change", (e) => {
  const idx = e.target.value;
  if (idx === "") return;
  const ex = state.examples[Number(idx)];
  $("studioInputText").value = ex.text;
  state.selectedType = "auto";
  $("diagramTypeSelect").value = "auto";
  $("typeHelperText").textContent = TYPE_HELPERS.auto;
  $("analysisBox").classList.add("hidden");
  e.target.value = "";
});

// ---------- AI Actions ----------
$("btnCheckText").addEventListener("click", async () => {
  const text = $("studioInputText").value.trim();
  if (!text) return toast("Saisissez une description.", "err");
  const btn = $("btnCheckText");
  btn.disabled = true;
  btn.textContent = "Vérification…";
  try {
    const res = await api("/api/v1/ai/analyze", "POST", {
      text,
      project_id: state.selectedProjectId,
      provider: $("studioProviderSelect").value,
    });
    $("analysisBox").classList.remove("hidden");
    const items = res.incoherences || [];
    if (!items.length) {
      $("analysisSummary").textContent = "Texte cohérent";
      $("analysisItems").innerHTML = `<div class="an-item">Aucune contradiction ni oubli relevé.</div>`;
    } else {
      $("analysisSummary").textContent = `${items.length} point(s) à préciser`;
      $("analysisItems").innerHTML = items
        .map(
          (i) => `
        <div class="an-item ${esc(i.severite || "majeure")}">
          <div>${esc(i.description)}</div>
          ${i.suggestion ? `<div class="an-sug">${esc(i.suggestion)}</div>` : ""}
        </div>`
        )
        .join("");
    }
  } catch (err) {
    toast(err.message, "err");
  } finally {
    btn.disabled = false;
    btn.textContent = "Vérifier la cohérence";
  }
});
$("btnCloseAnalysis").addEventListener("click", () => $("analysisBox").classList.add("hidden"));

function showContextBanner(actualType, reason) {
  const label = TYPE_LABELS[actualType] || actualType;
  $("autoReasonText").innerHTML = reason
    ? `Vue sélectionnée : <strong>${esc(label)}</strong> — ${esc(reason)}`
    : `Vue actuelle : <strong>${esc(label)}</strong>`;
  const row = $("otherViewsRow");
  if (!state.lastPromptText) {
    row.innerHTML = "";
  } else {
    const others = ["class", "use_case", "sequence", "activity", "state"].filter((t) => t !== actualType);
    row.innerHTML = `<span class="helper-text">Autres vues :</span>` +
      others.map((t) => `<button class="view-switch-btn" data-switch="${t}" type="button">${esc(TYPE_LABELS[t])}</button>`).join("");
    row.querySelectorAll("[data-switch]").forEach((b) => {
      b.addEventListener("click", () => {
        state.selectedType = b.getAttribute("data-switch");
        $("diagramTypeSelect").value = state.selectedType;
        $("typeHelperText").textContent = TYPE_HELPERS[state.selectedType];
        $("studioInputText").value = state.lastPromptText;
        $("btnGenerateDiagram").click();
      });
    });
  }
  $("autoReasonBanner").classList.remove("hidden");
}

$("btnGenerateDiagram").addEventListener("click", async () => {
  const text = $("studioInputText").value.trim();
  if (!text) return toast("Saisissez une description.", "err");
  if (!state.selectedProjectId) return toast("Créez d’abord un projet.", "err");
  const btn = $("btnGenerateDiagram");
  btn.disabled = true;
  btn.textContent = "Génération…";
  try {
    const res = await api("/api/v1/ai/generate", "POST", {
      project_id: state.selectedProjectId,
      text,
      diagram_type: state.selectedType,
      provider: $("studioProviderSelect").value,
    });
    state.lastPromptText = text;
    state.currentDiagram = { ...res, permission: "owner", can_export: true };
    $("studioDocTitle").textContent = res.title;
    $("studioTypeBadge").textContent = TYPE_LABELS[res.type] || res.type;
    $("studioVersionPill").textContent = `v${res.current_version}`;
    setPermissionUI("owner", true);
    setValidationPill(res.validation);
    if (res.content_json.diagram_type === "class") layoutClasses(res.content_json);
    renderStudioDiagram();
    showContextBanner(res.type, res.auto_selected ? res.selection_reason : null);
    toast("Diagramme généré.", "ok");
  } catch (err) {
    toast(err.message, "err");
  } finally {
    btn.disabled = false;
    btn.textContent = "Générer le diagramme";
  }
});

async function sendChatEdit() {
  if (!state.currentDiagram) return;
  const msg = $("studioChatInput").value.trim();
  if (!msg) return;
  const fb = $("chatFeedback");
  $("btnStudioChatSend").disabled = true;
  fb.className = "command-feedback";
  fb.textContent = "Mise à jour en cours…";
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/ai-correct`, "POST", {
      message: msg,
      provider: $("studioProviderSelect").value,
    });
    if (res.status === "clarification") {
      fb.textContent = res.question;
    } else if (res.status === "invalid") {
      fb.className = "command-feedback err";
      fb.textContent = res.error;
    } else if (res.status === "ok") {
      state.currentDiagram = {
        ...res.diagram,
        permission: state.currentDiagram.permission,
        can_export: state.currentDiagram.can_export,
        validation: res.validation,
        plantuml: res.plantuml,
      };
      $("studioVersionPill").textContent = `v${res.diagram.current_version}`;
      setValidationPill(res.validation);
      if (state.currentDiagram.content_json.diagram_type === "class") layoutClasses(state.currentDiagram.content_json);
      renderStudioDiagram();
      $("studioChatInput").value = "";
      fb.textContent = `Version ${res.diagram.current_version} enregistrée.`;
      setTimeout(() => fb.classList.add("hidden"), 2800);
    }
  } catch (err) {
    fb.className = "command-feedback err";
    fb.textContent = err.message;
  } finally {
    $("btnStudioChatSend").disabled = state.currentDiagram.permission === "read";
  }
}

$("btnStudioChatSend").addEventListener("click", sendChatEdit);
$("studioChatInput").addEventListener("keydown", (e) => { if (e.key === "Enter") sendChatEdit(); });

$("btnStudioExplain").addEventListener("click", async () => {
  if (!state.currentDiagram) return toast("Ouvrez d’abord un diagramme.", "err");
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/ai-explain`, "POST", {
      provider: $("studioProviderSelect").value,
    });
    $("resultModalTitle").textContent = "Explication du diagramme";
    $("resultModalBody").textContent = res.explanation;
    state.resultDownload = { name: `${state.currentDiagram.title}_explication.md`, mime: "text/markdown;charset=utf-8" };
    openModal("modalTextResult");
  } catch (err) {
    toast(err.message, "err");
  }
});

$("btnStudioEvaluate").addEventListener("click", async () => {
  if (!state.currentDiagram) return toast("Ouvrez d’abord un diagramme.", "err");
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/ai-evaluate`, "POST", {
      provider: $("studioProviderSelect").value,
    });
    const text = [
      `Score : ${res.score ?? "N/A"} / 100`,
      "",
      res.summary || "",
      "",
      "Points à corriger :",
      ...(res.errors?.length ? res.errors.map((e) => `- ${e}`) : ["- Aucune erreur majeure."]),
      "",
      "Suggestions :",
      ...(res.advice?.length ? res.advice.map((a) => `- ${a}`) : ["- Modèle conforme."]),
    ].join("\n");
    $("resultModalTitle").textContent = "Évaluation";
    $("resultModalBody").textContent = text;
    state.resultDownload = { name: `${state.currentDiagram.title}_evaluation.txt`, mime: "text/plain;charset=utf-8" };
    openModal("modalTextResult");
  } catch (err) {
    toast(err.message, "err");
  }
});

// ---------- Share (read / write / can_export) ----------
document.querySelectorAll(".perm-option").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.sharePermissionChoice = btn.getAttribute("data-perm");
    document.querySelectorAll(".perm-option").forEach((b) => b.classList.toggle("active", b === btn));
  });
});

$("btnStudioShare").addEventListener("click", async () => {
  if (!state.currentDiagram) return;
  openModal("modalShare");
  await loadShares();
});

async function loadShares() {
  const { shares } = await api(`/api/v1/diagrams/${state.currentDiagram.id}/shares`);
  const wrap = $("sharesList");
  if (!shares || !shares.length) {
    wrap.innerHTML = `<p class="helper-text">Aucun partage actif pour ce diagramme.</p>`;
    return;
  }
  wrap.innerHTML = shares
    .map(
      (s) => `
    <div class="share-row" data-email="${esc(s.recipient_email)}">
      <div>
        <strong>${esc(s.recipient_name)}</strong>
        <div class="helper-text">${esc(s.recipient_email)}</div>
      </div>
      <div class="share-row-actions">
        <select class="share-perm-sel">
          <option value="read" ${s.permission === "read" ? "selected" : ""}>Lecture</option>
          <option value="write" ${s.permission === "write" ? "selected" : ""}>Modification</option>
        </select>
        <label class="export-toggle" title="Autoriser l'export">
          <input type="checkbox" class="share-export-chk" ${s.can_export !== false ? "checked" : ""} />
          Export
        </label>
        <button class="btn btn-link-danger btn-sm" data-revoke="${esc(s.id)}" type="button">Retirer</button>
      </div>
    </div>`
    )
    .join("");

  wrap.querySelectorAll(".share-row").forEach((row) => {
    const email = row.getAttribute("data-email");
    const sel = row.querySelector(".share-perm-sel");
    const chk = row.querySelector(".share-export-chk");
    const pushUpdate = async () => {
      try {
        await api(`/api/v1/diagrams/${state.currentDiagram.id}/shares`, "POST", {
          recipient_email: email,
          permission: sel.value,
          can_export: chk.checked,
        });
        toast("Droits mis à jour.", "ok");
      } catch (err) {
        toast(err.message, "err");
      }
    };
    sel.addEventListener("change", pushUpdate);
    chk.addEventListener("change", pushUpdate);
  });

  wrap.querySelectorAll("[data-revoke]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        await api(`/api/v1/diagrams/${state.currentDiagram.id}/shares/${btn.getAttribute("data-revoke")}`, "DELETE");
        toast("Accès retiré.", "ok");
        await loadShares();
      } catch (err) {
        toast(err.message, "err");
      }
    });
  });
}

$("btnConfirmShare").addEventListener("click", async () => {
  const email = $("shareEmail").value.trim();
  if (!email) return toast("Indiquez l’email du destinataire.", "err");
  try {
    await api(`/api/v1/diagrams/${state.currentDiagram.id}/shares`, "POST", {
      recipient_email: email,
      permission: state.sharePermissionChoice,
      can_export: $("shareCanExport").checked,
    });
    $("shareEmail").value = "";
    toast("Accès accordé.", "ok");
    await loadShares();
  } catch (err) {
    toast(err.message, "err");
  }
});

// ---------- Versions ----------
$("btnStudioHistory").addEventListener("click", async () => {
  if (!state.currentDiagram) return toast("Aucun diagramme ouvert.", "err");
  openModal("modalHistory");
  const { versions } = await api(`/api/v1/diagrams/${state.currentDiagram.id}/versions`);
  const canRestore = state.currentDiagram.permission !== "read";
  $("versionsList").innerHTML = (versions || [])
    .map(
      (v) => `
    <div class="version-row">
      <div>
        <strong>v${v.version_number}</strong> — ${esc(v.change_summary)}
        <div class="helper-text">${esc(v.author_name)} · ${new Date(v.created_at).toLocaleString("fr-FR")}</div>
      </div>
      ${
        v.version_number === state.currentDiagram.current_version
          ? `<span class="tag perm-owner">Actuelle</span>`
          : canRestore
          ? `<button class="btn btn-secondary btn-sm" data-restore-v="${v.version_number}" type="button">Restaurer</button>`
          : ""
      }
    </div>`
    )
    .join("");
  $("versionsList").querySelectorAll("[data-restore-v]").forEach((btn) => {
    btn.addEventListener("click", async () => {
      try {
        const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/versions/${btn.getAttribute("data-restore-v")}/restore`, "POST");
        state.currentDiagram = { ...res, permission: state.currentDiagram.permission, can_export: state.currentDiagram.can_export };
        $("studioVersionPill").textContent = `v${res.current_version}`;
        setValidationPill(res.validation);
        renderStudioDiagram();
        closeModal("modalHistory");
        toast("Version restaurée.", "ok");
      } catch (err) {
        toast(err.message, "err");
      }
    });
  });
});

// ---------- Exports (strictly enforcing can_export) ----------
$("btnExportMenu").addEventListener("click", (e) => {
  e.stopPropagation();
  $("exportDropdown").classList.toggle("hidden");
});
document.addEventListener("click", () => $("exportDropdown").classList.add("hidden"));

document.querySelectorAll("[data-export]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    if (!state.currentDiagram) return toast("Ouvrez d’abord un diagramme.", "err");
    if (state.currentDiagram.permission !== "owner" && state.currentDiagram.can_export === false) {
      return toast("L’export n’est pas autorisé pour votre compte sur ce diagramme.", "err");
    }
    const fmt = btn.getAttribute("data-export");
    if (fmt === "png") return exportSvgAsPng(`${state.currentDiagram.title}.png`);
    if (fmt === "svg") {
      const xml = new XMLSerializer().serializeToString($("studioSvg"));
      downloadText(`${state.currentDiagram.title}.svg`, xml, "image/svg+xml;charset=utf-8");
      return toast("Image SVG exportée.", "ok");
    }
    try {
      const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/export?format=${fmt}`);
      $("resultModalTitle").textContent = `Export ${fmt.toUpperCase()}`;
      $("resultModalBody").textContent = res.content;
      state.resultDownload = { name: res.filename, mime: "text/plain;charset=utf-8" };
      openModal("modalTextResult");
    } catch (err) {
      toast(err.message, "err");
    }
  });
});

$("btnResultCopy").addEventListener("click", () => {
  navigator.clipboard?.writeText($("resultModalBody").textContent);
  toast("Copié.", "ok");
});
$("btnResultDownload").addEventListener("click", () => {
  downloadText(state.resultDownload.name, $("resultModalBody").textContent, state.resultDownload.mime);
});

$("btnToggleManual").addEventListener("click", () => {
  if (!state.currentDiagram || state.currentDiagram.permission === "read") return;
  $("studioBody").classList.remove("sidebar-collapsed");
  $("manualToolsBox").classList.toggle("hidden");
});
$("btnManualAddClass").addEventListener("click", () => {
  const d = state.currentDiagram?.content_json;
  if (!d || d.diagram_type !== "class") return toast("Réservé aux diagrammes de classes.", "err");
  d.elements.push({ id: `c_${Date.now()}`, name: `Classe${d.elements.length + 1}`, kind: "class", attributes: [{ name: "id", type: "int", visibility: "-" }], methods: [] });
  layoutClasses(d);
  renderStudioDiagram();
});
$("btnManualSave").addEventListener("click", async () => {
  if (!state.currentDiagram) return;
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}`, "PUT", {
      content_json: state.currentDiagram.content_json,
      summary: "Ajustement manuel",
    });
    state.currentDiagram = { ...res, permission: state.currentDiagram.permission, can_export: state.currentDiagram.can_export };
    $("studioVersionPill").textContent = `v${res.current_version}`;
    setValidationPill(res.validation);
    toast("Enregistré.", "ok");
  } catch (err) {
    toast(err.message, "err");
  }
});

// ---------- Zoom & Relayout ----------
function applyZoom() {
  $("studioSvg").style.transform = `scale(${state.zoom})`;
  $("zoomLabel").textContent = `${Math.round(state.zoom * 100)}%`;
}
$("btnZoomIn").addEventListener("click", () => { state.zoom = Math.min(2, +(state.zoom + 0.1).toFixed(2)); applyZoom(); });
$("btnZoomOut").addEventListener("click", () => { state.zoom = Math.max(0.45, +(state.zoom - 0.1).toFixed(2)); applyZoom(); });
$("btnRelayout").addEventListener("click", () => {
  if (!state.currentDiagram) return;
  if (state.currentDiagram.content_json.diagram_type === "class") layoutClasses(state.currentDiagram.content_json);
  renderStudioDiagram();
});

// ---------- SVG Renderers (palette technique sobre) ----------
function computeClassSize(el) {
  const attrs = el.attributes || [];
  const methods = el.methods || [];
  const attrLines = el.kind === "enum" ? attrs.map((a) => a.name) : attrs.map((a) => `${a.visibility || "-"}${a.name} : ${a.type || "String"}`);
  const methodLines = methods.map((m) => `${m.visibility || "+"}${m.name}(${(m.params || []).map((p) => `${p.name}:${p.type}`).join(", ")}) : ${m.return_type || "void"}`);
  const mono = "11.2px ui-monospace, SFMono-Regular, Menlo, monospace";
  const tw = measure(el.name || "", "650 12.8px Inter, sans-serif");
  const bw = Math.max(0, ...attrLines.map((s) => measure(s, mono)), ...methodLines.map((s) => measure(s, mono)));
  const width = Math.max(195, Math.ceil(Math.max(tw + 44, bw + 26)));
  const attrH = attrLines.length ? attrLines.length * 18 + 14 : 16;
  const methH = el.kind === "enum" ? 0 : methodLines.length ? methodLines.length * 18 + 14 : 16;
  return { width, height: 42 + attrH + methH, attrLines, methodLines, attrH };
}

function layoutClasses(d) {
  const els = d.elements || [];
  if (!els.length) return;
  const cols = els.length <= 2 ? els.length : els.length <= 4 ? 2 : Math.min(3, Math.ceil(Math.sqrt(els.length)));
  const sizes = els.map(computeClassSize);
  const colW = new Array(cols).fill(0);
  const rowH = new Array(Math.ceil(els.length / cols)).fill(0);
  els.forEach((_, i) => {
    colW[i % cols] = Math.max(colW[i % cols], sizes[i].width);
    rowH[Math.floor(i / cols)] = Math.max(rowH[Math.floor(i / cols)], sizes[i].height);
  });
  const colX = [];
  let x = 60;
  for (let c = 0; c < cols; c++) { colX.push(x); x += colW[c] + 90; }
  const rowY = [];
  let y = 54;
  for (let r = 0; r < rowH.length; r++) { rowY.push(y); y += rowH[r] + 80; }
  els.forEach((el, i) => {
    el.position = { x: Math.round(colX[i % cols] + (colW[i % cols] - sizes[i].width) / 2), y: Math.round(rowY[Math.floor(i / cols)]) };
  });
}

function anchor(cx, cy, w, h, tx, ty) {
  const dx = tx - cx, dy = ty - cy;
  if (!dx && !dy) return { x: cx, y: cy };
  const t = Math.min((w / 2) / Math.abs(dx || 0.0001), (h / 2) / Math.abs(dy || 0.0001));
  return { x: cx + dx * t, y: cy + dy * t };
}

function renderStudioDiagram() {
  if (!state.currentDiagram) return;
  $("emptyCanvasState").classList.add("hidden");
  $("canvasScroll").classList.remove("hidden");
  $("floatingChat").classList.remove("hidden");
  const d = state.currentDiagram.content_json;
  const svg = $("studioSvg"), lRel = $("svgRelations"), lEl = $("svgElements");
  lRel.innerHTML = ""; lEl.innerHTML = "";
  if (d.diagram_type === "use_case") renderUseCases(d, svg, lRel, lEl);
  else if (d.diagram_type === "sequence") renderSequence(d, svg, lRel, lEl);
  else if (d.diagram_type === "activity" || d.diagram_type === "state") renderGraph(d, svg, lRel, lEl);
  else renderClasses(d, svg, lRel, lEl);
  applyZoom();
}

function renderClasses(d, svg, lRel, lEl) {
  const elements = d.elements || [];
  if (elements.some((e) => !e.position)) layoutClasses(d);
  const metrics = new Map();
  let maxX = 1100, maxY = 680;
  elements.forEach((el) => {
    const s = computeClassSize(el);
    metrics.set(el.id, { ...s, x: el.position.x, y: el.position.y });
    maxX = Math.max(maxX, el.position.x + s.width + 120);
    maxY = Math.max(maxY, el.position.y + s.height + 140);
  });
  svg.setAttribute("width", String(maxX));
  svg.setAttribute("height", String(maxY));

  (d.relations || []).forEach((rel) => {
    const s = metrics.get(rel.source), t = metrics.get(rel.target);
    if (!s || !t) return;
    const p1 = anchor(s.x + s.width / 2, s.y + s.height / 2, s.width, s.height, t.x + t.width / 2, t.y + t.height / 2);
    const p2 = anchor(t.x + t.width / 2, t.y + t.height / 2, t.width, t.height, s.x + s.width / 2, s.y + s.height / 2);
    const attrs = { x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y, stroke: "#334155", "stroke-width": 1.35 };
    if (rel.kind === "realization" || rel.kind === "dependency") attrs["stroke-dasharray"] = "5 4";
    if (rel.kind === "inheritance" || rel.kind === "realization") attrs["marker-end"] = "url(#m-triangle)";
    else if (rel.kind === "composition") attrs["marker-start"] = "url(#m-diamond-fill)";
    else if (rel.kind === "aggregation") attrs["marker-start"] = "url(#m-diamond-empty)";
    else if (rel.kind === "dependency") attrs["marker-end"] = "url(#m-open)";
    lRel.appendChild(svgEl("line", attrs));
    if (rel.label) {
      const tx = svgEl("text", { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 - 6, "text-anchor": "middle", "font-size": 10.8, fill: "#475569" });
      tx.textContent = rel.label;
      lRel.appendChild(tx);
    }
    const dist = Math.hypot(p2.x - p1.x, p2.y - p1.y) || 1;
    const ux = (p2.x - p1.x) / dist, uy = (p2.y - p1.y) / dist;
    if (rel.source_multiplicity) {
      const sm = svgEl("text", { x: p1.x + ux * 18 - uy * 11, y: p1.y + uy * 18 + ux * 11, "text-anchor": "middle", "font-size": 10.2, fill: "#334155", "font-weight": 600 });
      sm.textContent = rel.source_multiplicity; lRel.appendChild(sm);
    }
    if (rel.target_multiplicity) {
      const tm = svgEl("text", { x: p2.x - ux * 18 - uy * 11, y: p2.y - uy * 18 + ux * 11, "text-anchor": "middle", "font-size": 10.2, fill: "#334155", "font-weight": 600 });
      tm.textContent = rel.target_multiplicity; lRel.appendChild(tm);
    }
  });

  elements.forEach((el) => {
    const m = metrics.get(el.id);
    const headBg = el.kind === "interface" ? "#F4F4F5" : el.kind === "abstract" ? "#F8FAFC" : el.kind === "enum" ? "#F0F5FA" : "#F8FAFC";
    const g = svgEl("g", { class: "uml-node", transform: `translate(${m.x},${m.y})` });
    g.appendChild(svgEl("rect", { x: 0, y: 0, width: m.width, height: m.height, rx: 4, fill: "#FFFFFF", stroke: "#334155", "stroke-width": 1.3 }));
    g.appendChild(svgEl("rect", { x: 0, y: 0, width: m.width, height: 42, rx: 4, fill: headBg, stroke: "#334155", "stroke-width": 1.3 }));
    g.appendChild(svgEl("rect", { x: 1, y: 34, width: m.width - 2, height: 8, fill: headBg }));
    const stereo = el.kind === "interface" ? "«interface»" : el.kind === "abstract" ? "«abstract»" : el.kind === "enum" ? "«enum»" : "";
    if (stereo) {
      const st = svgEl("text", { x: m.width / 2, y: 14, "text-anchor": "middle", "font-size": 9.8, fill: "#64748B", "font-style": "italic" });
      st.textContent = stereo; g.appendChild(st);
    }
    const nm = svgEl("text", { x: m.width / 2, y: stereo ? 31 : 26, "text-anchor": "middle", "font-size": 12.8, "font-weight": 650, "font-style": el.kind === "abstract" ? "italic" : "normal", fill: "#111827" });
    nm.textContent = el.name; g.appendChild(nm);

    let y = 42;
    g.appendChild(svgEl("line", { x1: 0, y1: y, x2: m.width, y2: y, stroke: "#CBD5E1" }));
    m.attrLines.forEach((line, i) => {
      const t = svgEl("text", { x: 11, y: y + 17 + i * 18, "font-size": 11.2, fill: "#1E293B", "font-family": "ui-monospace, Menlo, monospace" });
      t.textContent = line; g.appendChild(t);
    });
    y += m.attrH;
    if (el.kind !== "enum") {
      g.appendChild(svgEl("line", { x1: 0, y1: y, x2: m.width, y2: y, stroke: "#E2E8F0" }));
      m.methodLines.forEach((line, i) => {
        const t = svgEl("text", { x: 11, y: y + 17 + i * 18, "font-size": 11.2, fill: "#1E293B", "font-family": "ui-monospace, Menlo, monospace" });
        t.textContent = line; g.appendChild(t);
      });
    }
    if (state.currentDiagram.permission !== "read") {
      g.addEventListener("pointerdown", (ev) => {
        const rect = svg.getBoundingClientRect();
        state.dragging = { id: el.id, dx: (ev.clientX - rect.left) / state.zoom - el.position.x, dy: (ev.clientY - rect.top) / state.zoom - el.position.y };
        if (!$("manualToolsBox").classList.contains("hidden")) {
          $("manualInspector").innerHTML = `<label>Nom <input id="miName" type="text" value="${esc(el.name)}" /></label><div class="grid-2"><button id="miApply" class="btn btn-secondary btn-sm" type="button">Renommer</button><button id="miDel" class="btn btn-link-danger btn-sm" type="button">Supprimer</button></div>`;
          $("miApply").addEventListener("click", () => { el.name = $("miName").value.trim() || el.name; renderStudioDiagram(); });
          $("miDel").addEventListener("click", () => { d.elements = d.elements.filter((x) => x.id !== el.id); d.relations = d.relations.filter((r) => r.source !== el.id && r.target !== el.id); $("manualInspector").innerHTML = ""; renderStudioDiagram(); });
        }
      });
    }
    lEl.appendChild(g);
  });
}

window.addEventListener("pointermove", (ev) => {
  if (!state.dragging || !state.currentDiagram) return;
  const el = (state.currentDiagram.content_json.elements || []).find((x) => x.id === state.dragging.id);
  if (!el) return;
  const rect = $("studioSvg").getBoundingClientRect();
  el.position.x = Math.max(16, Math.round((ev.clientX - rect.left) / state.zoom - state.dragging.dx));
  el.position.y = Math.max(16, Math.round((ev.clientY - rect.top) / state.zoom - state.dragging.dy));
  renderStudioDiagram();
});
window.addEventListener("pointerup", () => { state.dragging = null; });

function renderUseCases(d, svg, lRel, lEl) {
  const actors = (d.elements || []).filter((e) => e.kind === "actor");
  const ucs = (d.elements || []).filter((e) => e.kind === "use_case");
  const pos = new Map();
  const sysX = 270, sysY = 44, sysW = 490, sysH = Math.max(250, ucs.length * 86 + 60);
  lRel.appendChild(svgEl("rect", { x: sysX, y: sysY, width: sysW, height: sysH, rx: 4, fill: "#FFFFFF", stroke: "#334155", "stroke-width": 1.3 }));
  const st = svgEl("text", { x: sysX + sysW / 2, y: sysY + 26, "text-anchor": "middle", "font-size": 13, "font-weight": 650, fill: "#111827" });
  st.textContent = d.title; lRel.appendChild(st);
  actors.forEach((a, i) => pos.set(a.id, { x: 115, y: 115 + i * Math.max(110, Math.floor((sysH - 40) / Math.max(1, actors.length))), kind: "actor" }));
  ucs.forEach((u, i) => pos.set(u.id, { x: sysX + sysW / 2, y: sysY + 84 + i * 80, kind: "uc", rx: 165, ry: 26 }));
  svg.setAttribute("width", "900"); svg.setAttribute("height", String(Math.max(520, sysY + sysH + 120)));

  (d.relations || []).forEach((r) => {
    const s = pos.get(r.source), t = pos.get(r.target);
    if (!s || !t) return;
    const isSt = r.kind === "include" || r.kind === "extend";
    const x1 = s.kind === "actor" ? s.x + 22 : s.x + (t.x > s.x ? 95 : -95);
    const x2 = t.kind === "uc" ? (s.x < t.x ? t.x - t.rx : t.x + t.rx) : t.x;
    const attrs = { x1, y1: s.y, x2, y2: t.y, stroke: isSt ? "#0F4C81" : "#334155", "stroke-width": 1.3 };
    if (isSt) { attrs["stroke-dasharray"] = "5 4"; attrs["marker-end"] = "url(#m-open)"; }
    lRel.appendChild(svgEl("line", attrs));
    if (isSt) {
      const lbl = svgEl("text", { x: (x1 + x2) / 2, y: (s.y + t.y) / 2 - 5, "text-anchor": "middle", "font-size": 10.5, fill: "#0F4C81", "font-style": "italic" });
      lbl.textContent = r.kind === "include" ? "«include»" : "«extend»"; lRel.appendChild(lbl);
    }
  });
  actors.forEach((a) => {
    const p = pos.get(a.id), g = svgEl("g", { transform: `translate(${p.x},${p.y})` });
    g.appendChild(svgEl("circle", { cx: 0, cy: -20, r: 9, fill: "#fff", stroke: "#111827", "stroke-width": 1.5 }));
    g.appendChild(svgEl("line", { x1: 0, y1: -11, x2: 0, y2: 14, stroke: "#111827", "stroke-width": 1.5 }));
    g.appendChild(svgEl("line", { x1: -15, y1: -2, x2: 15, y2: -2, stroke: "#111827", "stroke-width": 1.5 }));
    g.appendChild(svgEl("line", { x1: 0, y1: 14, x2: -12, y2: 31, stroke: "#111827", "stroke-width": 1.5 }));
    g.appendChild(svgEl("line", { x1: 0, y1: 14, x2: 12, y2: 31, stroke: "#111827", "stroke-width": 1.5 }));
    const t = svgEl("text", { x: 0, y: 47, "text-anchor": "middle", "font-size": 11.8, "font-weight": 600, fill: "#111827" });
    t.textContent = a.name; g.appendChild(t); lEl.appendChild(g);
  });
  ucs.forEach((u) => {
    const p = pos.get(u.id), g = svgEl("g", { transform: `translate(${p.x},${p.y})` });
    g.appendChild(svgEl("ellipse", { cx: 0, cy: 0, rx: p.rx, ry: p.ry, fill: "#F8FAFC", stroke: "#334155", "stroke-width": 1.3 }));
    const t = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 11.8, "font-weight": 550, fill: "#111827" });
    t.textContent = u.name; g.appendChild(t); lEl.appendChild(g);
  });
}

function renderSequence(d, svg, lRel, lEl) {
  const parts = d.elements || [];
  const msgs = (d.relations || []).slice().sort((a, b) => (a.order || 999) - (b.order || 999));
  const stepX = Math.max(185, Math.min(245, 1000 / Math.max(1, parts.length)));
  const startX = 115, topY = 48, msgY0 = 132, stepY = 56, endY = msgY0 + msgs.length * stepY + 46;
  svg.setAttribute("width", String(Math.max(880, startX + parts.length * stepX + 60)));
  svg.setAttribute("height", String(endY + 110));
  const xMap = new Map();
  parts.forEach((p, i) => {
    const cx = startX + i * stepX; xMap.set(p.id, cx);
    lRel.appendChild(svgEl("line", { x1: cx, y1: topY + 40, x2: cx, y2: endY, stroke: "#94A3B8", "stroke-width": 1.2, "stroke-dasharray": "5 5" }));
    const w = Math.max(118, Math.ceil(measure(p.name, "600 12px Inter, sans-serif") + 28));
    const g = svgEl("g", { transform: `translate(${cx - w / 2},${topY})` });
    g.appendChild(svgEl("rect", { x: 0, y: 0, width: w, height: 40, rx: 4, fill: "#F8FAFC", stroke: "#334155", "stroke-width": 1.3 }));
    const t = svgEl("text", { x: w / 2, y: 24, "text-anchor": "middle", "font-size": 12, "font-weight": 600, fill: "#111827" });
    t.textContent = p.name; g.appendChild(t); lEl.appendChild(g);
  });
  msgs.forEach((m, i) => {
    const x1 = xMap.get(m.source), x2 = xMap.get(m.target);
    if (x1 === undefined || x2 === undefined) return;
    const y = msgY0 + i * stepY;
    const attrs = { x1, y1: y, x2, y2: y, stroke: m.kind === "return" ? "#64748B" : "#111827", "stroke-width": 1.3, "marker-end": "url(#m-open)" };
    if (m.kind === "return") attrs["stroke-dasharray"] = "5 4";
    lRel.appendChild(svgEl("line", attrs));
    const tx = svgEl("text", { x: (x1 + x2) / 2, y: y - 8, "text-anchor": "middle", "font-size": 11, fill: "#111827", "font-family": "ui-monospace, Menlo, monospace" });
    tx.textContent = `${m.order ? m.order + ". " : ""}${m.label || ""}`; lEl.appendChild(tx);
  });
}

function renderGraph(d, svg, lRel, lEl) {
  const isState = d.diagram_type === "state";
  const nodes = d.elements || [], edges = d.relations || [];
  const adj = new Map(), indeg = new Map();
  nodes.forEach((n) => { adj.set(n.id, []); indeg.set(n.id, 0); });
  edges.forEach((e) => { if (adj.has(e.source) && indeg.has(e.target)) { adj.get(e.source).push(e.target); indeg.set(e.target, indeg.get(e.target) + 1); } });
  const layer = new Map();
  const q = nodes.filter((n) => n.kind === "initial" || indeg.get(n.id) === 0).map((n) => { layer.set(n.id, 0); return n.id; });
  while (q.length) {
    const u = q.shift();
    (adj.get(u) || []).forEach((v) => { if (!layer.has(v)) { layer.set(v, layer.get(u) + 1); q.push(v); } });
  }
  nodes.forEach((n, i) => { if (!layer.has(n.id)) layer.set(n.id, i); });
  const buckets = new Map();
  nodes.forEach((n) => { const lv = layer.get(n.id); if (!buckets.has(lv)) buckets.set(lv, []); buckets.get(lv).push(n); });
  const pos = new Map();
  let maxRow = 0, maxW = 900;
  for (const [lv, arr] of buckets.entries()) {
    maxRow = Math.max(maxRow, lv);
    const span = (arr.length - 1) * 260, base = Math.max(480, span / 2 + 190);
    maxW = Math.max(maxW, base + span / 2 + 190);
    arr.forEach((n, i) => {
      const w = (n.kind === "initial" || n.kind === "final") ? 28 : Math.max(138, Math.ceil(measure(n.name || "", "600 12px Inter, sans-serif") + 40));
      const h = (n.kind === "initial" || n.kind === "final") ? 28 : (n.kind === "decision" || n.kind === "choice") ? 54 : 42;
      pos.set(n.id, { cx: base - span / 2 + i * 260, cy: 70 + lv * 118, w, h });
    });
  }
  svg.setAttribute("width", String(maxW));
  svg.setAttribute("height", String(Math.max(520, (maxRow + 1) * 120 + 130)));

  const edgePairs = new Set(edges.map((e) => `${e.source}|${e.target}`));
  let curveSlot = 0;
  edges.forEach((r) => {
    const s = pos.get(r.source), t = pos.get(r.target);
    if (!s || !t) return;
    const lvS = layer.get(r.source) ?? 0, lvT = layer.get(r.target) ?? 0;
    const isSkip = Math.abs(lvT - lvS) > 1;
    const isBack = lvT < lvS;
    const isRev = edgePairs.has(`${r.target}|${r.source}`) && r.source > r.target;
    let lx, ly;
    if (isSkip || isBack || isRev) {
      const side = (curveSlot++ % 2 === 0) ? 1 : -1;
      const dx = t.cx - s.cx;
      const arcOut = isSkip ? (135 + Math.abs(lvT - lvS) * 40) * (dx >= 0 ? 1 : -1) : 105 * side;
      const sx = s.cx + (arcOut >= 0 ? s.w / 2 : -s.w / 2), sy = s.cy;
      const tx = t.cx + (arcOut >= 0 ? t.w / 2 : -t.w / 2), ty = t.cy;
      const cxF = arcOut >= 0 ? Math.max(sx, tx) + Math.abs(arcOut) * 0.7 : Math.min(sx, tx) - Math.abs(arcOut) * 0.7;
      const cyF = (sy + ty) / 2;
      lRel.appendChild(svgEl("path", { d: `M ${sx} ${sy} Q ${cxF} ${cyF} ${tx} ${ty}`, fill: "none", stroke: "#475569", "stroke-width": 1.35, "marker-end": "url(#m-open)" }));
      lx = 0.25 * sx + 0.5 * cxF + 0.25 * tx; ly = 0.25 * sy + 0.5 * cyF + 0.25 * ty - 5;
    } else {
      const p1 = anchor(s.cx, s.cy, s.w, s.h, t.cx, t.cy), p2 = anchor(t.cx, t.cy, t.w, t.h, s.cx, s.cy);
      lRel.appendChild(svgEl("line", { x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y, stroke: "#334155", "stroke-width": 1.35, "marker-end": "url(#m-open)" }));
      lx = (p1.x + p2.x) / 2; ly = (p1.y + p2.y) / 2 - 6;
    }
    const parts = [];
    if (isState) { if (r.event) parts.push(r.event); else if (r.label) parts.push(r.label); if (r.guard) parts.push(`[${r.guard}]`); if (r.action) parts.push(`/ ${r.action}`); }
    else if (r.guard) parts.push(`[${r.guard}]`); else if (r.label) parts.push(r.label);
    if (parts.length) {
      const txtStr = parts.join(" ");
      const tw = measure(txtStr, "550 10.6px Inter, sans-serif") + 10;
      lEl.appendChild(svgEl("rect", { x: lx - tw / 2, y: ly - 10, width: tw, height: 14, rx: 3, fill: "rgba(255,255,255,0.94)" }));
      const tx = svgEl("text", { x: lx, y: ly, "text-anchor": "middle", "font-size": 10.6, fill: "#0F4C81", "font-weight": 550 });
      tx.textContent = txtStr; lEl.appendChild(tx);
    }
  });
  nodes.forEach((n) => {
    const p = pos.get(n.id), g = svgEl("g", { transform: `translate(${p.cx},${p.cy})` });
    if (n.kind === "initial") g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 10, fill: "#111827" }));
    else if (n.kind === "final" || n.kind === "flow_final") {
      g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 12, fill: "#fff", stroke: "#111827", "stroke-width": 1.6 }));
      g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 7, fill: "#111827" }));
    } else if (n.kind === "decision" || n.kind === "choice" || n.kind === "merge") {
      const hw = p.w / 2, hh = p.h / 2;
      g.appendChild(svgEl("polygon", { points: `0,${-hh} ${hw},0 0,${hh} ${-hw},0`, fill: "#FAFAFA", stroke: "#334155", "stroke-width": 1.3 }));
      const tx = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 10.8, "font-weight": 600, fill: "#111827" });
      tx.textContent = n.name || ""; g.appendChild(tx);
    } else if (n.kind === "fork" || n.kind === "join") {
      g.appendChild(svgEl("rect", { x: -75, y: -3.5, width: 150, height: 7, rx: 2, fill: "#111827" }));
    } else {
      g.appendChild(svgEl("rect", { x: -p.w / 2, y: -p.h / 2, width: p.w, height: p.h, rx: isState ? 8 : 20, fill: "#F8FAFC", stroke: "#334155", "stroke-width": 1.3 }));
      const tx = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 12, "font-weight": 550, fill: "#111827" });
      tx.textContent = n.name || n.id; g.appendChild(tx);
    }
    lEl.appendChild(g);
  });
}

// ---------- Admin ----------
async function loadAdminData() {
  try {
    const [uData, stats] = await Promise.all([api("/api/v1/admin/users"), api("/api/v1/admin/ai-usage")]);
    const rate = stats.total_calls ? Math.round((stats.success_count / stats.total_calls) * 100) : 100;
    $("adminKpis").innerHTML = `
      <div class="kpi-card"><span>Utilisateurs</span><strong>${(uData.users || []).length}</strong></div>
      <div class="kpi-card"><span>Requêtes IA</span><strong>${stats.total_calls}</strong></div>
      <div class="kpi-card"><span>Taux de réussite</span><strong>${rate}%</strong></div>
      <div class="kpi-card"><span>Latence moyenne</span><strong>${stats.avg_latency_ms} ms</strong></div>
      <div class="kpi-card"><span>Bascules secours</span><strong>${stats.fallback_count}</strong></div>
    `;
    $("adminUsersBody").innerHTML = (uData.users || [])
      .map(
        (u) => `
      <tr>
        <td><strong>${esc(u.first_name)} ${esc(u.last_name)}</strong></td>
        <td>${esc(u.email)}</td>
        <td><span class="tag subtle">${esc(u.role)}</span></td>
        <td>${u.project_count}</td>
        <td>${u.ai_calls_count}</td>
        <td><span class="tag ${u.is_active ? "perm-owner" : "perm-read"}">${u.is_active ? "Actif" : "Désactivé"}</span></td>
        <td>${u.id === state.user.id ? "—" : `<button class="btn btn-sm ${u.is_active ? "btn-link-danger" : "btn-secondary"}" data-toggle-user="${esc(u.id)}" data-active="${u.is_active ? "0" : "1"}" type="button">${u.is_active ? "Désactiver" : "Réactiver"}</button>`}</td>
      </tr>`
      )
      .join("");
    $("adminUsersBody").querySelectorAll("[data-toggle-user]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api(`/api/v1/admin/users/${btn.getAttribute("data-toggle-user")}`, "PATCH", { is_active: btn.getAttribute("data-active") === "1" });
          toast("Statut mis à jour.", "ok"); await loadAdminData();
        } catch (err) { toast(err.message, "err"); }
      });
    });
    const provs = stats.by_provider || [];
    $("adminProvidersBody").innerHTML = provs.length
      ? provs.map((p) => `<tr><td>${esc(p.provider)}</td><td><code>${esc(p.model)}</code></td><td>${p.calls}</td><td>${p.errors}</td><td>${Math.round(p.avg_latency_ms)} ms</td></tr>`).join("")
      : `<tr><td colspan="5" class="helper-text">Aucune requête enregistrée.</td></tr>`;
  } catch (err) { toast(err.message, "err"); }
}

// ---------- Boot ----------
async function boot() {
  try {
    const [health, exData] = await Promise.all([api("/api/v1/health"), api("/api/v1/examples")]);
    state.examples = exData.examples || [];
    populateExamples();
    $("studioProviderSelect").value = health.available_providers?.includes("gemini") ? "gemini" : "mock";
  } catch (err) {
    toast(`Serveur inaccessible : ${err.message}`, "err");
  }
  if (state.token) {
    try {
      state.user = await api("/api/v1/auth/me");
      await enterApp();
      return;
    } catch {
      localStorage.removeItem(TOKEN_KEY);
      state.token = null;
    }
  }
  showView("auth");
}

boot();
