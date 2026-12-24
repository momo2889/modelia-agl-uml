/* Modelia — Application web finale AGL UML (zéro jargon, ergonomie débutant).
 * Connectée à app_server.py (/api/v1/*) avec authentification JWT, persistance,
 * partage à droits fins (lecture / modification) et console d'administration.
 */

const SVG_NS = "http://www.w3.org/2000/svg";
const TOKEN_KEY = "modelia_jwt_token";
const _measureCtx = document.createElement("canvas").getContext("2d");

const TYPE_LABELS = {
  auto: "Auto (IA)",
  class: "Classes",
  use_case: "Cas d’utilisation",
  sequence: "Séquence",
  activity: "Activités",
  state: "États",
};

const state = {
  token: localStorage.getItem(TOKEN_KEY) || null,
  user: null,
  projects: [],
  selectedProjectId: null,
  sharedDiagrams: [],
  examples: [],
  selectedType: "auto",
  lastPromptText: "",
  sharePermissionChoice: "read",
  currentDiagram: null, // { id, project_id, title, type, current_version, content_json, permission, validation, plantuml }
  selectedNodeId: null,
  dragging: null,
  zoom: 1,
  resultDownload: { name: "export.txt", mime: "text/plain;charset=utf-8" },
};

const $ = (id) => document.getElementById(id);

// ---------- Helpers ----------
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
  setTimeout(() => el.remove(), 3600);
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

function downloadText(filename, content, mime = "text/plain;charset=utf-8") {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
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
    if (resp.status === 401 && path !== "/api/v1/auth/login") {
      logout();
    }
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
    toast(`Bienvenue ${res.user.first_name} !`, "ok");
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
    toast("Compte créé avec succès !", "ok");
    await enterApp();
  } catch (err) {
    toast(err.message, "err");
  }
});

$("btnLogoutDash").addEventListener("click", logout);
$("btnLogoutAdmin").addEventListener("click", logout);

async function enterApp() {
  if (state.user.role === "admin") {
    $("adminUserBadge").textContent = `${state.user.first_name} ${state.user.last_name} · Admin`;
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
  $("projectsCount").textContent = String(state.projects.length);
  const pg = $("projectsGrid");
  if (state.projects.length === 0) {
    pg.innerHTML = `<div class="empty-card">Aucun projet pour l’instant. Cliquez sur « + Nouveau projet » pour commencer.</div>`;
  } else {
    pg.innerHTML = state.projects
      .map(
        (p) => `
      <article class="item-card ${state.selectedProjectId === p.id ? "selected" : ""}" data-proj="${esc(p.id)}">
        <h3>${esc(p.name)}</h3>
        <p>${esc(p.description || "Espace de modélisation UML")}</p>
        <div class="item-meta">
          <span>${p.diagram_count || 0} diagramme(s)</span>
          <span class="meta-pill perm-owner">Propriétaire</span>
        </div>
      </article>`
      )
      .join("");
    pg.querySelectorAll("[data-proj]").forEach((card) => {
      card.addEventListener("click", () => selectProject(card.getAttribute("data-proj")));
    });
  }

  $("sharedCount").textContent = String(state.sharedDiagrams.length);
  const sg = $("sharedGrid");
  if (state.sharedDiagrams.length === 0) {
    sg.innerHTML = `<div class="empty-card">Aucun diagramme n’a encore été partagé avec vous.</div>`;
  } else {
    sg.innerHTML = state.sharedDiagrams
      .map(
        (d) => `
      <article class="item-card" data-open-diag="${esc(d.id)}">
        <h3>${esc(d.title)}</h3>
        <p>Partagé par ${esc(d.owner_name || d.owner_email)}</p>
        <div class="item-meta">
          <span>${esc(TYPE_LABELS[d.type] || d.type)} · v${d.current_version}</span>
          <span class="meta-pill ${d.permission === "write" ? "perm-write" : "perm-read"}">
            ${d.permission === "write" ? "Modification" : "Lecture seule"}
          </span>
        </div>
      </article>`
      )
      .join("");
    sg.querySelectorAll("[data-open-diag]").forEach((card) => {
      card.addEventListener("click", () => openExistingDiagram(card.getAttribute("data-open-diag")));
    });
  }

  if (state.selectedProjectId && state.projects.some((p) => p.id === state.selectedProjectId)) {
    selectProject(state.selectedProjectId, true);
  } else if (state.projects.length > 0 && !state.selectedProjectId) {
    selectProject(state.projects[0].id, true);
  } else {
    $("selectedProjectSection").classList.add("hidden");
  }
}

async function selectProject(projectId, silent = false) {
  state.selectedProjectId = projectId;
  const proj = state.projects.find((p) => p.id === projectId);
  if (!proj) return;
  if (!silent) {
    document.querySelectorAll("[data-proj]").forEach((c) => {
      c.classList.toggle("selected", c.getAttribute("data-proj") === projectId);
    });
  }
  $("selectedProjectSection").classList.remove("hidden");
  $("selectedProjectTitle").textContent = proj.name;

  const { diagrams } = await api(`/api/v1/projects/${projectId}/diagrams`);
  const grid = $("projectDiagramsGrid");
  if (!diagrams || diagrams.length === 0) {
    grid.innerHTML = `<div class="empty-card">Ce projet est vide. Créez votre premier diagramme guidé par l’IA !</div>`;
    return;
  }
  grid.innerHTML = diagrams
    .map(
      (d) => `
    <article class="item-card" data-open-diag="${esc(d.id)}">
      <h3>${esc(d.title)}</h3>
      <p>Diagramme de ${esc((TYPE_LABELS[d.type] || d.type).toLowerCase())}</p>
      <div class="item-meta">
        <span>Version ${d.current_version}</span>
        <span class="meta-pill">Ouvrir →</span>
      </div>
    </article>`
    )
    .join("");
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
  if (!name) return toast("Veuillez indiquer un nom de projet.", "err");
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
  if (!confirm("Supprimer ce projet et tous ses diagrammes ? Cette action est définitive.")) return;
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
  if (!state.selectedProjectId && state.projects.length > 0) {
    state.selectedProjectId = state.projects[0].id;
  }
  state.currentDiagram = null;
  state.selectedNodeId = null;
  state.zoom = 1;
  $("analysisBox").classList.add("hidden");
  $("manualToolsBox").classList.add("hidden");
  $("autoReasonBanner").classList.add("hidden");
  $("studioDocTitle").textContent = "Nouveau diagramme";
  state.selectedType = "auto";
  syncTypeCards();
  $("studioVersionPill").textContent = "Brouillon";
  setPermissionUI("owner");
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

async function openExistingDiagram(diagramId) {
  try {
    const d = await api(`/api/v1/diagrams/${diagramId}`);
    state.currentDiagram = d;
    state.selectedType = d.type;
    state.selectedNodeId = null;
    state.zoom = 1;
    syncTypeCards();
    $("analysisBox").classList.add("hidden");
    $("manualToolsBox").classList.add("hidden");
    $("studioDocTitle").textContent = d.title;
    $("studioTypeBadge").textContent = TYPE_LABELS[d.type] || d.type;
    $("studioVersionPill").textContent = `v${d.current_version}`;
    setPermissionUI(d.permission || "read");
    setValidationPill(d.validation);
    renderStudioDiagram();
    showView("studio");
  } catch (err) {
    toast(err.message, "err");
  }
}

function setPermissionUI(perm) {
  const pill = $("studioPermPill");
  const isReadOnly = perm === "read";
  const isOwner = perm === "owner";
  pill.className = `meta-pill ${isOwner ? "perm-owner" : perm === "write" ? "perm-write" : "perm-read"}`;
  pill.textContent = isOwner ? "Propriétaire" : perm === "write" ? "Modification" : "Lecture seule";
  $("readOnlyBanner").classList.toggle("hidden", !isReadOnly);
  $("btnStudioShare").classList.toggle("hidden", !isOwner || !state.currentDiagram);
  $("btnGenerateDiagram").disabled = isReadOnly && Boolean(state.currentDiagram);
  $("studioChatInput").disabled = isReadOnly;
  $("btnStudioChatSend").disabled = isReadOnly;
}

function setValidationPill(val) {
  const p = $("studioValidPill");
  if (!val) {
    p.className = "status-pill neutral";
    p.textContent = "Prêt";
    return;
  }
  if (val.is_valid && (val.warning_count || 0) === 0) {
    p.className = "status-pill ok";
    p.textContent = "Vérifié ✓";
  } else if (val.is_valid) {
    p.className = "status-pill warn";
    p.textContent = `${val.warning_count} conseil(s)`;
  } else {
    p.className = "status-pill err";
    p.textContent = `${val.error_count} erreur(s)`;
  }
}

// ---------- Examples & Type selector ----------
function syncTypeCards() {
  document.querySelectorAll(".type-card").forEach((b) => {
    b.classList.toggle("active", b.getAttribute("data-type") === state.selectedType);
  });
  $("studioTypeBadge").textContent = TYPE_LABELS[state.selectedType] || state.selectedType;
}

document.querySelectorAll(".type-card").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.selectedType = btn.getAttribute("data-type");
    syncTypeCards();
  });
});

function renderExamples() {
  $("examplesRow").innerHTML = state.examples
    .map((ex, idx) => `<button class="example-chip" data-ex="${idx}" type="button">${esc(ex.title)}</button>`)
    .join("");
    $("examplesRow").querySelectorAll("[data-ex]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const ex = state.examples[Number(btn.getAttribute("data-ex"))];
      $("studioInputText").value = ex.text;
      // Laisse en mode Auto par défaut pour laisser l'IA proposer le meilleur diagramme
      state.selectedType = "auto";
      syncTypeCards();
      $("analysisBox").classList.add("hidden");
    });
  });
}

// ---------- AI Actions (Analyze, Generate, Chat, Explain, Evaluate) ----------
$("btnCheckText").addEventListener("click", async () => {
  const text = $("studioInputText").value.trim();
  if (!text) return toast("Décrivez d’abord votre idée.", "err");
  const btn = $("btnCheckText");
  btn.disabled = true;
  btn.textContent = "Vérification en cours…";
  try {
    const res = await api("/api/v1/ai/analyze", "POST", {
      text,
      project_id: state.selectedProjectId,
      provider: $("studioProviderSelect").value,
    });
    $("analysisBox").classList.remove("hidden");
    const items = res.incoherences || [];
    if (items.length === 0) {
      $("analysisSummary").textContent = "Tout semble clair et cohérent ✓";
      $("analysisItems").innerHTML = `<div class="an-item">Aucune contradiction ni oubli détecté. Vous pouvez créer votre diagramme !</div>`;
    } else {
      $("analysisSummary").textContent = `${items.length} point(s) à préciser`;
      $("analysisItems").innerHTML = items
        .map(
          (i) => `
        <div class="an-item ${esc(i.severite || "majeure")}">
          <div>${esc(i.description)}</div>
          ${i.suggestion ? `<div class="an-sug">Conseil : ${esc(i.suggestion)}</div>` : ""}
        </div>`
        )
        .join("");
    }
  } catch (err) {
    toast(err.message, "err");
  } finally {
    btn.disabled = false;
    btn.textContent = "Vérifier la cohérence du texte";
  }
});

$("btnCloseAnalysis").addEventListener("click", () => $("analysisBox").classList.add("hidden"));

function showAutoReasonBanner(actualType, reason) {
  const banner = $("autoReasonBanner");
  const label = TYPE_LABELS[actualType] || actualType;
  $("autoReasonText").innerHTML = reason
    ? `✨ <strong>L’IA a choisi « ${esc(label)} » :</strong> ${esc(reason)}`
    : `Vue actuelle : <strong>${esc(label)}</strong>`;

  const row = $("otherViewsRow");
  if (!state.lastPromptText) {
    row.innerHTML = "";
  } else {
    const others = ["class", "use_case", "sequence", "activity", "state"].filter((t) => t !== actualType);
    row.innerHTML =
      `<span class="muted-xs">Voir aussi en :</span>` +
      others.map((t) => `<button class="view-switch-btn" data-switch-view="${t}" type="button">${esc(TYPE_LABELS[t])}</button>`).join("");
    row.querySelectorAll("[data-switch-view]").forEach((b) => {
      b.addEventListener("click", () => {
        state.selectedType = b.getAttribute("data-switch-view");
        syncTypeCards();
        $("studioInputText").value = state.lastPromptText;
        $("btnGenerateDiagram").click();
      });
    });
  }
  banner.classList.remove("hidden");
}

$("btnGenerateDiagram").addEventListener("click", async () => {
  const text = $("studioInputText").value.trim();
  if (!text) return toast("Décrivez d’abord votre idée.", "err");
  if (!state.selectedProjectId) {
    toast("Créez d’abord un projet.", "err");
    return;
  }
  const btn = $("btnGenerateDiagram");
  btn.disabled = true;
  btn.textContent = state.selectedType === "auto" ? "Choix du diagramme & création…" : "Création en cours…";
  try {
    const res = await api("/api/v1/ai/generate", "POST", {
      project_id: state.selectedProjectId,
      text,
      diagram_type: state.selectedType,
      provider: $("studioProviderSelect").value,
    });
    state.lastPromptText = text;
    state.currentDiagram = { ...res, permission: "owner" };
    $("studioDocTitle").textContent = res.title;
    $("studioTypeBadge").textContent = TYPE_LABELS[res.type] || res.type;
    $("studioVersionPill").textContent = `v${res.current_version}`;
    setPermissionUI("owner");
    setValidationPill(res.validation);
    if (res.content_json.diagram_type === "class") layoutClasses(res.content_json);
    renderStudioDiagram();
    showAutoReasonBanner(res.type, res.auto_selected ? res.selection_reason : null);
    toast(
      res.auto_selected
        ? `Diagramme « ${TYPE_LABELS[res.type]} » choisi par l’IA et vérifié !`
        : "Diagramme créé et vérifié !",
      "ok"
    );
  } catch (err) {
    toast(err.message, "err");
  } finally {
    btn.disabled = false;
    btn.textContent = "✨ Créer mon diagramme";
  }
});

async function sendChatEdit() {
  if (!state.currentDiagram) return;
  const msg = $("studioChatInput").value.trim();
  if (!msg) return;
  const fb = $("chatFeedback");
  $("btnStudioChatSend").disabled = true;
  fb.className = "chat-feedback";
  fb.textContent = "Modification en cours…";
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/ai-correct`, "POST", {
      message: msg,
      provider: $("studioProviderSelect").value,
    });
    if (res.status === "clarification") {
      fb.textContent = res.question;
    } else if (res.status === "invalid") {
      fb.className = "chat-feedback err";
      fb.textContent = res.error;
    } else if (res.status === "ok") {
      state.currentDiagram = { ...res.diagram, permission: state.currentDiagram.permission, validation: res.validation, plantuml: res.plantuml };
      $("studioVersionPill").textContent = `v${res.diagram.current_version}`;
      setValidationPill(res.validation);
      if (state.currentDiagram.content_json.diagram_type === "class") layoutClasses(state.currentDiagram.content_json);
      renderStudioDiagram();
      $("studioChatInput").value = "";
      fb.textContent = `Mis à jour (version ${res.diagram.current_version}) ✓`;
      setTimeout(() => fb.classList.add("hidden"), 3500);
    }
  } catch (err) {
    fb.className = "chat-feedback err";
    fb.textContent = err.message;
  } finally {
    $("btnStudioChatSend").disabled = state.currentDiagram.permission === "read";
  }
}

$("btnStudioChatSend").addEventListener("click", sendChatEdit);
$("studioChatInput").addEventListener("keydown", (e) => { if (e.key === "Enter") sendChatEdit(); });

$("btnStudioExplain").addEventListener("click", async () => {
  if (!state.currentDiagram) return toast("Créez ou ouvrez d’abord un diagramme.", "err");
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/ai-explain`, "POST", {
      provider: $("studioProviderSelect").value,
    });
    $("resultModalTitle").textContent = "Comprendre ce diagramme";
    $("resultModalBody").textContent = res.explanation;
    state.resultDownload = { name: `${state.currentDiagram.title}_explication.md`, mime: "text/markdown;charset=utf-8" };
    openModal("modalTextResult");
  } catch (err) {
    toast(err.message, "err");
  }
});

$("btnStudioEvaluate").addEventListener("click", async () => {
  if (!state.currentDiagram) return toast("Créez ou ouvrez d’abord un diagramme.", "err");
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/ai-evaluate`, "POST", {
      provider: $("studioProviderSelect").value,
    });
    const text = [
      `Note estimée : ${res.score ?? "N/A"} / 100`,
      "",
      res.summary || "",
      "",
      "Points à corriger :",
      ...(res.errors?.length ? res.errors.map((e) => `• ${e}`) : ["• Aucune erreur majeure détectée."]),
      "",
      "Conseils pour améliorer :",
      ...(res.advice?.length ? res.advice.map((a) => `• ${a}`) : ["• Modèle propre."]),
    ].join("\n");
    $("resultModalTitle").textContent = "Évaluation de votre diagramme";
    $("resultModalBody").textContent = text;
    state.resultDownload = { name: `${state.currentDiagram.title}_evaluation.txt`, mime: "text/plain;charset=utf-8" };
    openModal("modalTextResult");
  } catch (err) {
    toast(err.message, "err");
  }
});

// ---------- Share (UC9 : read / write) ----------
document.querySelectorAll(".perm-choice").forEach((btn) => {
  btn.addEventListener("click", () => {
    state.sharePermissionChoice = btn.getAttribute("data-perm");
    document.querySelectorAll(".perm-choice").forEach((b) => b.classList.toggle("active", b === btn));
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
  if (!shares || shares.length === 0) {
    wrap.innerHTML = `<p class="muted-xs">Personne d’autre n’a accès à ce diagramme pour l’instant.</p>`;
    return;
  }
  wrap.innerHTML = shares
    .map(
      (s) => `
    <div class="share-row">
      <div>
        <strong>${esc(s.recipient_name)}</strong>
        <div class="muted-xs">${esc(s.recipient_email)}</div>
      </div>
      <div class="share-row-actions">
        <select data-share-email="${esc(s.recipient_email)}">
          <option value="read" ${s.permission === "read" ? "selected" : ""}>Lecture seule</option>
          <option value="write" ${s.permission === "write" ? "selected" : ""}>Modification</option>
        </select>
        <button class="btn btn-danger-ghost btn-sm" data-revoke="${esc(s.id)}" type="button">Retirer</button>
      </div>
    </div>`
    )
    .join("");
  wrap.querySelectorAll("[data-share-email]").forEach((sel) => {
    sel.addEventListener("change", async () => {
      try {
        await api(`/api/v1/diagrams/${state.currentDiagram.id}/shares`, "POST", {
          recipient_email: sel.getAttribute("data-share-email"),
          permission: sel.value,
        });
        toast("Droit mis à jour.", "ok");
      } catch (err) {
        toast(err.message, "err");
      }
    });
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
    });
    $("shareEmail").value = "";
    toast("Accès accordé.", "ok");
    await loadShares();
  } catch (err) {
    toast(err.message, "err");
  }
});

// ---------- Versions (UC8) ----------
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
        <strong>Version ${v.version_number}</strong> · ${esc(v.change_summary)}
        <div class="muted-xs">${esc(v.author_name)} — ${new Date(v.created_at).toLocaleString("fr-FR")}</div>
      </div>
      ${
        v.version_number === state.currentDiagram.current_version
          ? `<span class="meta-pill perm-owner">Actuelle</span>`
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
        const res = await api(
          `/api/v1/diagrams/${state.currentDiagram.id}/versions/${btn.getAttribute("data-restore-v")}/restore`,
          "POST"
        );
        state.currentDiagram = { ...res, permission: state.currentDiagram.permission };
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

// ---------- Exports & Optional Manual Mode ----------
$("btnExportMenu").addEventListener("click", (e) => {
  e.stopPropagation();
  $("exportDropdown").classList.toggle("hidden");
});
document.addEventListener("click", () => $("exportDropdown").classList.add("hidden"));

document.querySelectorAll("[data-export]").forEach((btn) => {
  btn.addEventListener("click", async () => {
    if (!state.currentDiagram) return toast("Ouvrez d’abord un diagramme.", "err");
    const fmt = btn.getAttribute("data-export");
    if (fmt === "svg") {
      const xml = new XMLSerializer().serializeToString($("studioSvg"));
      downloadText(`${state.currentDiagram.title}.svg`, xml, "image/svg+xml;charset=utf-8");
      return toast("Image SVG téléchargée.", "ok");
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
  toast("Copié dans le presse-papiers.", "ok");
});
$("btnResultDownload").addEventListener("click", () => {
  downloadText(state.resultDownload.name, $("resultModalBody").textContent, state.resultDownload.mime);
});

$("btnToggleManual").addEventListener("click", () => {
  if (!state.currentDiagram || state.currentDiagram.permission === "read") {
    return toast("Mode lecture seule ou aucun diagramme ouvert.", "err");
  }
  $("manualToolsBox").classList.toggle("hidden");
});

$("btnManualAddClass").addEventListener("click", () => {
  const d = state.currentDiagram?.content_json;
  if (!d || d.diagram_type !== "class") return toast("Disponible pour les diagrammes de classes.", "err");
  const idx = d.elements.length + 1;
  d.elements.push({
    id: `c_custom_${Date.now()}`,
    name: `NouvelleClasse${idx}`,
    kind: "class",
    attributes: [{ name: "id", type: "int", visibility: "-" }],
    methods: [],
  });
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
    state.currentDiagram = { ...res, permission: state.currentDiagram.permission };
    $("studioVersionPill").textContent = `v${res.current_version}`;
    setValidationPill(res.validation);
    toast("Modifications enregistrées.", "ok");
  } catch (err) {
    toast(err.message, "err");
  }
});

// ---------- Zoom & Relayout ----------
function applyZoom() {
  $("studioSvg").style.transform = `scale(${state.zoom})`;
  $("zoomLabel").textContent = `${Math.round(state.zoom * 100)} %`;
}
$("btnZoomIn").addEventListener("click", () => { state.zoom = Math.min(2, +(state.zoom + 0.1).toFixed(2)); applyZoom(); });
$("btnZoomOut").addEventListener("click", () => { state.zoom = Math.max(0.45, +(state.zoom - 0.1).toFixed(2)); applyZoom(); });
$("btnRelayout").addEventListener("click", () => {
  if (!state.currentDiagram) return;
  if (state.currentDiagram.content_json.diagram_type === "class") {
    layoutClasses(state.currentDiagram.content_json);
  }
  renderStudioDiagram();
});

// ---------- SVG Rendering (5 UML diagram types) ----------
function computeClassSize(el) {
  const attrs = el.attributes || [];
  const methods = el.methods || [];
  const attrLines = el.kind === "enum"
    ? attrs.map((a) => a.name)
    : attrs.map((a) => `${a.visibility || "-"}${a.name} : ${a.type || "String"}`);
  const methodLines = methods.map((m) => {
    const params = (m.params || []).map((p) => `${p.name}:${p.type}`).join(", ");
    return `${m.visibility || "+"}${m.name}(${params}) : ${m.return_type || "void"}`;
  });
  const mono = "11.5px ui-monospace, SFMono-Regular, Menlo, monospace";
  const titleFont = "700 13.5px Inter, -apple-system, BlinkMacSystemFont, sans-serif";
  const tw = measure(el.name || "", titleFont);
  const bw = Math.max(0, ...attrLines.map((s) => measure(s, mono)), ...methodLines.map((s) => measure(s, mono)));
  const width = Math.max(200, Math.ceil(Math.max(tw + 48, bw + 28)));
  const attrH = attrLines.length ? attrLines.length * 19 + 14 : 18;
  const methH = el.kind === "enum" ? 0 : methodLines.length ? methodLines.length * 19 + 14 : 18;
  return { width, height: 46 + attrH + methH, attrLines, methodLines, attrH };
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
  let x = 64;
  for (let c = 0; c < cols; c++) { colX.push(x); x += colW[c] + 95; }
  const rowY = [];
  let y = 60;
  for (let r = 0; r < rowH.length; r++) { rowY.push(y); y += rowH[r] + 85; }
  els.forEach((el, i) => {
    const c = i % cols;
    const r = Math.floor(i / cols);
    el.position = { x: Math.round(colX[c] + (colW[c] - sizes[i].width) / 2), y: Math.round(rowY[r]) };
  });
}

function anchor(cx, cy, w, h, tx, ty) {
  const dx = tx - cx;
  const dy = ty - cy;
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
  const svg = $("studioSvg");
  const lRel = $("svgRelations");
  const lEl = $("svgElements");
  lRel.innerHTML = "";
  lEl.innerHTML = "";

  if (d.diagram_type === "use_case") return renderUseCases(d, svg, lRel, lEl);
  if (d.diagram_type === "sequence") return renderSequence(d, svg, lRel, lEl);
  if (d.diagram_type === "activity" || d.diagram_type === "state") return renderGraph(d, svg, lRel, lEl);
  renderClasses(d, svg, lRel, lEl);
  applyZoom();
}

function renderClasses(d, svg, lRel, lEl) {
  const elements = d.elements || [];
  if (elements.some((e) => !e.position)) layoutClasses(d);
  const metrics = new Map();
  let maxX = 1100, maxY = 720;
  elements.forEach((el) => {
    const s = computeClassSize(el);
    metrics.set(el.id, { ...s, x: el.position.x, y: el.position.y });
    maxX = Math.max(maxX, el.position.x + s.width + 120);
    maxY = Math.max(maxY, el.position.y + s.height + 160);
  });
  svg.setAttribute("width", String(maxX));
  svg.setAttribute("height", String(maxY));

  (d.relations || []).forEach((rel) => {
    const s = metrics.get(rel.source);
    const t = metrics.get(rel.target);
    if (!s || !t) return;
    const p1 = anchor(s.x + s.width / 2, s.y + s.height / 2, s.width, s.height, t.x + t.width / 2, t.y + t.height / 2);
    const p2 = anchor(t.x + t.width / 2, t.y + t.height / 2, t.width, t.height, s.x + s.width / 2, s.y + s.height / 2);
    const attrs = { x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y, stroke: "#334155", "stroke-width": 1.6 };
    if (rel.kind === "realization" || rel.kind === "dependency") attrs["stroke-dasharray"] = "6 4";
    if (rel.kind === "inheritance" || rel.kind === "realization") attrs["marker-end"] = "url(#m-triangle)";
    else if (rel.kind === "composition") attrs["marker-start"] = "url(#m-diamond-fill)";
    else if (rel.kind === "aggregation") attrs["marker-start"] = "url(#m-diamond-empty)";
    else if (rel.kind === "dependency") attrs["marker-end"] = "url(#m-open)";
    lRel.appendChild(svgEl("line", attrs));

    if (rel.label) {
      const tx = svgEl("text", { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 - 7, "text-anchor": "middle", "font-size": 11.5, fill: "#334155", "font-weight": 500 });
      tx.textContent = rel.label;
      lRel.appendChild(tx);
    }
    const dist = Math.hypot(p2.x - p1.x, p2.y - p1.y) || 1;
    const ux = (p2.x - p1.x) / dist, uy = (p2.y - p1.y) / dist;
    if (rel.source_multiplicity) {
      const sm = svgEl("text", { x: p1.x + ux * 20 - uy * 12, y: p1.y + uy * 20 + ux * 12, "text-anchor": "middle", "font-size": 11, fill: "#475569", "font-weight": 600 });
      sm.textContent = rel.source_multiplicity;
      lRel.appendChild(sm);
    }
    if (rel.target_multiplicity) {
      const tm = svgEl("text", { x: p2.x - ux * 20 - uy * 12, y: p2.y - uy * 20 + ux * 12, "text-anchor": "middle", "font-size": 11, fill: "#475569", "font-weight": 600 });
      tm.textContent = rel.target_multiplicity;
      lRel.appendChild(tm);
    }
  });

  elements.forEach((el) => {
    const m = metrics.get(el.id);
    const headBg = el.kind === "interface" ? "#ede9fe" : el.kind === "abstract" ? "#fef3c7" : el.kind === "enum" ? "#dcfce7" : "#eef2ff";
    const stroke = el.kind === "interface" ? "#6d28d9" : el.kind === "abstract" ? "#b45309" : el.kind === "enum" ? "#15803d" : "#4338ca";
    const g = svgEl("g", { class: "uml-node", transform: `translate(${m.x}, ${m.y})` });
    g.appendChild(svgEl("rect", { x: 2, y: 4, width: m.width, height: m.height, rx: 10, fill: "rgba(15,23,42,0.06)" }));
    g.appendChild(svgEl("rect", { x: 0, y: 0, width: m.width, height: m.height, rx: 10, fill: "#fff", stroke, "stroke-width": 1.6 }));
    g.appendChild(svgEl("rect", { x: 0, y: 0, width: m.width, height: 46, rx: 10, fill: headBg, stroke, "stroke-width": 1.6 }));
    g.appendChild(svgEl("rect", { x: 1, y: 36, width: m.width - 2, height: 10, fill: headBg }));
    const stereo = el.kind === "interface" ? "«interface»" : el.kind === "abstract" ? "«abstraite»" : el.kind === "enum" ? "«énumération»" : "";
    if (stereo) {
      const st = svgEl("text", { x: m.width / 2, y: 16, "text-anchor": "middle", "font-size": 10.5, fill: "#475569", "font-style": "italic" });
      st.textContent = stereo;
      g.appendChild(st);
    }
    const nm = svgEl("text", { x: m.width / 2, y: stereo ? 34 : 28, "text-anchor": "middle", "font-size": 13.5, "font-weight": 700, fill: "#0f172a" });
    nm.textContent = el.name;
    g.appendChild(nm);

    let y = 46;
    g.appendChild(svgEl("line", { x1: 0, y1: y, x2: m.width, y2: y, stroke: "#cbd5e1" }));
    m.attrLines.forEach((line, i) => {
      const t = svgEl("text", { x: 12, y: y + 18 + i * 19, "font-size": 11.5, fill: "#1e293b", "font-family": "ui-monospace, SFMono-Regular, Menlo, monospace" });
      t.textContent = line;
      g.appendChild(t);
    });
    y += m.attrH;
    if (el.kind !== "enum") {
      g.appendChild(svgEl("line", { x1: 0, y1: y, x2: m.width, y2: y, stroke: "#e2e8f0" }));
      m.methodLines.forEach((line, i) => {
        const t = svgEl("text", { x: 12, y: y + 18 + i * 19, "font-size": 11.5, fill: "#1e293b", "font-family": "ui-monospace, SFMono-Regular, Menlo, monospace" });
        t.textContent = line;
        g.appendChild(t);
      });
    }

    if (state.currentDiagram.permission !== "read") {
      g.addEventListener("pointerdown", (ev) => {
        const rect = svg.getBoundingClientRect();
        const px = (ev.clientX - rect.left) / state.zoom;
        const py = (ev.clientY - rect.top) / state.zoom;
        state.dragging = { id: el.id, dx: px - el.position.x, dy: py - el.position.y };
        state.selectedNodeId = el.id;
        renderManualInspector(el);
      });
    }
    lEl.appendChild(g);
  });
}

function renderManualInspector(el) {
  if ($("manualToolsBox").classList.contains("hidden")) return;
  $("manualInspector").innerHTML = `
    <label>Nom <input id="miName" type="text" value="${esc(el.name)}" /></label>
    <div class="grid-2">
      <button id="miApply" class="btn btn-secondary btn-sm" type="button">Renommer</button>
      <button id="miDel" class="btn btn-danger-ghost btn-sm" type="button">Supprimer</button>
    </div>`;
  $("miApply").addEventListener("click", () => {
    el.name = $("miName").value.trim() || el.name;
    renderStudioDiagram();
  });
  $("miDel").addEventListener("click", () => {
    const d = state.currentDiagram.content_json;
    d.elements = d.elements.filter((x) => x.id !== el.id);
    d.relations = d.relations.filter((r) => r.source !== el.id && r.target !== el.id);
    $("manualInspector").innerHTML = "";
    renderStudioDiagram();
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
  const sysX = 280, sysY = 48, sysW = 500, sysH = Math.max(260, ucs.length * 88 + 60);
  lRel.appendChild(svgEl("rect", { x: sysX, y: sysY, width: sysW, height: sysH, rx: 14, fill: "#fff", stroke: "#475569", "stroke-width": 1.6 }));
  const st = svgEl("text", { x: sysX + sysW / 2, y: sysY + 28, "text-anchor": "middle", "font-size": 14, "font-weight": 700, fill: "#0f172a" });
  st.textContent = d.title;
  lRel.appendChild(st);
  actors.forEach((a, i) => pos.set(a.id, { x: 120, y: 120 + i * Math.max(115, Math.floor((sysH - 40) / Math.max(1, actors.length))), kind: "actor" }));
  ucs.forEach((u, i) => pos.set(u.id, { x: sysX + sysW / 2, y: sysY + 86 + i * 82, kind: "uc", rx: 165, ry: 28 }));
  svg.setAttribute("width", "920");
  svg.setAttribute("height", String(Math.max(540, sysY + sysH + 120)));

  (d.relations || []).forEach((r) => {
    const s = pos.get(r.source), t = pos.get(r.target);
    if (!s || !t) return;
    const isSt = r.kind === "include" || r.kind === "extend";
    const x1 = s.kind === "actor" ? s.x + 24 : s.x + (t.x > s.x ? 100 : -100);
    const x2 = t.kind === "uc" ? (s.x < t.x ? t.x - t.rx : t.x + t.rx) : t.x;
    const attrs = { x1, y1: s.y, x2, y2: t.y, stroke: isSt ? "#4f46e5" : "#334155", "stroke-width": 1.6 };
    if (isSt) { attrs["stroke-dasharray"] = "5 4"; attrs["marker-end"] = "url(#m-open)"; }
    lRel.appendChild(svgEl("line", attrs));
    if (isSt) {
      const lbl = svgEl("text", { x: (x1 + x2) / 2, y: (s.y + t.y) / 2 - 5, "text-anchor": "middle", "font-size": 11, fill: "#4f46e5", "font-style": "italic" });
      lbl.textContent = r.kind === "include" ? "«inclut»" : "«étend»";
      lRel.appendChild(lbl);
    }
  });
  actors.forEach((a) => {
    const p = pos.get(a.id);
    const g = svgEl("g", { transform: `translate(${p.x},${p.y})` });
    g.appendChild(svgEl("circle", { cx: 0, cy: -22, r: 10, fill: "#fff", stroke: "#0f172a", "stroke-width": 1.8 }));
    g.appendChild(svgEl("line", { x1: 0, y1: -12, x2: 0, y2: 14, stroke: "#0f172a", "stroke-width": 1.8 }));
    g.appendChild(svgEl("line", { x1: -16, y1: -2, x2: 16, y2: -2, stroke: "#0f172a", "stroke-width": 1.8 }));
    g.appendChild(svgEl("line", { x1: 0, y1: 14, x2: -13, y2: 32, stroke: "#0f172a", "stroke-width": 1.8 }));
    g.appendChild(svgEl("line", { x1: 0, y1: 14, x2: 13, y2: 32, stroke: "#0f172a", "stroke-width": 1.8 }));
    const t = svgEl("text", { x: 0, y: 50, "text-anchor": "middle", "font-size": 12.5, "font-weight": 600, fill: "#0f172a" });
    t.textContent = a.name;
    g.appendChild(t);
    lEl.appendChild(g);
  });
  ucs.forEach((u) => {
    const p = pos.get(u.id);
    const g = svgEl("g", { transform: `translate(${p.x},${p.y})` });
    g.appendChild(svgEl("ellipse", { cx: 0, cy: 0, rx: p.rx, ry: p.ry, fill: "#eef2ff", stroke: "#4f46e5", "stroke-width": 1.6 }));
    const t = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 12, "font-weight": 600, fill: "#0f172a" });
    t.textContent = u.name;
    g.appendChild(t);
    lEl.appendChild(g);
  });
}

function renderSequence(d, svg, lRel, lEl) {
  const parts = d.elements || [];
  const msgs = (d.relations || []).slice().sort((a, b) => (a.order || 999) - (b.order || 999));
  const stepX = Math.max(190, Math.min(250, 1020 / Math.max(1, parts.length)));
  const startX = 120, topY = 52, msgY0 = 136, stepY = 58;
  const endY = msgY0 + msgs.length * stepY + 46;
  svg.setAttribute("width", String(Math.max(880, startX + parts.length * stepX + 60)));
  svg.setAttribute("height", String(endY + 120));

  const xMap = new Map();
  parts.forEach((p, i) => {
    const cx = startX + i * stepX;
    xMap.set(p.id, cx);
    lRel.appendChild(svgEl("line", { x1: cx, y1: topY + 44, x2: cx, y2: endY, stroke: "#94a3b8", "stroke-width": 1.5, "stroke-dasharray": "6 5" }));
    const w = Math.max(122, Math.ceil(measure(p.name, "600 12.5px Inter, sans-serif") + 32));
    const g = svgEl("g", { transform: `translate(${cx - w / 2},${topY})` });
    g.appendChild(svgEl("rect", { x: 0, y: 0, width: w, height: 44, rx: 9, fill: p.kind === "actor" ? "#fef3c7" : "#eef2ff", stroke: "#4338ca", "stroke-width": 1.5 }));
    const t = svgEl("text", { x: w / 2, y: 26, "text-anchor": "middle", "font-size": 12.5, "font-weight": 700, fill: "#0f172a" });
    t.textContent = p.name;
    g.appendChild(t);
    lEl.appendChild(g);
  });
  msgs.forEach((m, i) => {
    const x1 = xMap.get(m.source), x2 = xMap.get(m.target);
    if (x1 === undefined || x2 === undefined) return;
    const y = msgY0 + i * stepY;
    const attrs = { x1, y1: y, x2, y2: y, stroke: m.kind === "return" ? "#475569" : "#0f172a", "stroke-width": 1.6, "marker-end": "url(#m-open)" };
    if (m.kind === "return") attrs["stroke-dasharray"] = "5 4";
    lRel.appendChild(svgEl("line", attrs));
    const tx = svgEl("text", { x: (x1 + x2) / 2, y: y - 9, "text-anchor": "middle", "font-size": 11.5, fill: "#0f172a", "font-family": "ui-monospace, Menlo, monospace" });
    tx.textContent = `${m.order ? m.order + ". " : ""}${m.label || ""}`;
    lEl.appendChild(tx);
  });
}

function renderGraph(d, svg, lRel, lEl) {
  const isState = d.diagram_type === "state";
  const nodes = d.elements || [];
  const edges = d.relations || [];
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
    const span = (arr.length - 1) * 265;
    const base = Math.max(480, span / 2 + 190);
    maxW = Math.max(maxW, base + span / 2 + 190);
    arr.forEach((n, i) => {
      const w = (n.kind === "initial" || n.kind === "final") ? 30 : Math.max(142, Math.ceil(measure(n.name || "", "600 12.5px Inter, sans-serif") + 44));
      const h = (n.kind === "initial" || n.kind === "final") ? 30 : (n.kind === "decision" || n.kind === "choice") ? 58 : 46;
      pos.set(n.id, { cx: base - span / 2 + i * 265, cy: 76 + lv * 124, w, h });
    });
  }
  svg.setAttribute("width", String(maxW));
  svg.setAttribute("height", String(Math.max(540, (maxRow + 1) * 126 + 140)));

  // Détection des paires bidirectionnelles (A→B et B→A) pour courber sans superposition
  const edgePairs = new Set(edges.map((e) => `${e.source}|${e.target}`));
  let curveSlot = 0;

  edges.forEach((r) => {
    const s = pos.get(r.source), t = pos.get(r.target);
    if (!s || !t) return;
    const lvS = layer.get(r.source) ?? 0;
    const lvT = layer.get(r.target) ?? 0;
    const isSkip = Math.abs(lvT - lvS) > 1;
    const isReverse = edgePairs.has(`${r.target}|${r.source}`) && r.source > r.target;
    const isBack = lvT < lvS;

    let labelX, labelY;
    if (isSkip || isBack || isReverse) {
      // Flèche courbée de contournement (ne coupe jamais derrière une boîte)
      const side = (curveSlot++ % 2 === 0) ? 1 : -1;
      const dx = t.cx - s.cx;
      const arcOut = isSkip ? (140 + Math.abs(lvT - lvS) * 42) * (dx >= 0 ? 1 : -1) : 110 * side;
      const sx = s.cx + (arcOut >= 0 ? s.w / 2 : -s.w / 2);
      const sy = s.cy;
      const tx = t.cx + (arcOut >= 0 ? t.w / 2 : -t.w / 2);
      const ty = t.cy;
      const ctrlXFinal = arcOut >= 0 ? Math.max(sx, tx) + Math.abs(arcOut) * 0.7 : Math.min(sx, tx) - Math.abs(arcOut) * 0.7;
      const ctrlY = (sy + ty) / 2;
      const dPath = `M ${sx} ${sy} Q ${ctrlXFinal} ${ctrlY} ${tx} ${ty}`;
      lRel.appendChild(svgEl("path", { d: dPath, fill: "none", stroke: "#475569", "stroke-width": 1.6, "marker-end": "url(#m-open)" }));
      labelX = 0.25 * sx + 0.5 * ctrlXFinal + 0.25 * tx;
      labelY = 0.25 * sy + 0.5 * ctrlY + 0.25 * ty - 6;
    } else {
      const p1 = anchor(s.cx, s.cy, s.w, s.h, t.cx, t.cy);
      const p2 = anchor(t.cx, t.cy, t.w, t.h, s.cx, s.cy);
      lRel.appendChild(svgEl("line", { x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y, stroke: "#334155", "stroke-width": 1.6, "marker-end": "url(#m-open)" }));
      labelX = (p1.x + p2.x) / 2;
      labelY = (p1.y + p2.y) / 2 - 7;
    }

    const parts = [];
    if (isState) {
      if (r.event) parts.push(r.event);
      else if (r.label) parts.push(r.label);
      if (r.guard) parts.push(`[${r.guard}]`);
      if (r.action) parts.push(`/ ${r.action}`);
    } else if (r.guard) parts.push(`[${r.guard}]`);
    else if (r.label) parts.push(r.label);
    if (parts.length) {
      const txtStr = parts.join(" ");
      const tw = measure(txtStr, "600 11px Inter, sans-serif") + 10;
      lEl.appendChild(svgEl("rect", { x: labelX - tw / 2, y: labelY - 11, width: tw, height: 15, rx: 4, fill: "rgba(255,255,255,0.92)" }));
      const tx = svgEl("text", { x: labelX, y: labelY, "text-anchor": "middle", "font-size": 11, fill: "#4338ca", "font-weight": 600 });
      tx.textContent = txtStr;
      lEl.appendChild(tx);
    }
  });
  nodes.forEach((n) => {
    const p = pos.get(n.id);
    const g = svgEl("g", { transform: `translate(${p.cx},${p.cy})` });
    if (n.kind === "initial") g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 12, fill: "#0f172a" }));
    else if (n.kind === "final" || n.kind === "flow_final") {
      g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 14, fill: "#fff", stroke: "#0f172a", "stroke-width": 2 }));
      g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 8, fill: "#dc2626" }));
    } else if (n.kind === "decision" || n.kind === "choice" || n.kind === "merge") {
      const hw = p.w / 2, hh = p.h / 2;
      g.appendChild(svgEl("polygon", { points: `0,${-hh} ${hw},0 0,${hh} ${-hw},0`, fill: "#fef3c7", stroke: "#b45309", "stroke-width": 1.6 }));
      const tx = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 11, "font-weight": 600, fill: "#78350f" });
      tx.textContent = n.name || "";
      g.appendChild(tx);
    } else if (n.kind === "fork" || n.kind === "join") {
      g.appendChild(svgEl("rect", { x: -75, y: -4, width: 150, height: 8, rx: 3, fill: "#0f172a" }));
    } else {
      g.appendChild(svgEl("rect", { x: -p.w / 2, y: -p.h / 2, width: p.w, height: p.h, rx: isState ? 12 : 22, fill: isState ? "#ecfdf5" : "#eef2ff", stroke: isState ? "#047857" : "#4f46e5", "stroke-width": 1.6 }));
      const tx = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 12.2, "font-weight": 600, fill: "#0f172a" });
      tx.textContent = n.name || n.id;
      g.appendChild(tx);
    }
    lEl.appendChild(g);
  });
}

// ---------- Admin Console (UC15 & UC16) ----------
async function loadAdminData() {
  try {
    const [uData, stats] = await Promise.all([
      api("/api/v1/admin/users"),
      api("/api/v1/admin/ai-usage"),
    ]);
    const rate = stats.total_calls ? Math.round((stats.success_count / stats.total_calls) * 100) : 100;
    $("adminKpis").innerHTML = `
      <div class="kpi-card"><span>Utilisateurs inscrits</span><strong>${(uData.users || []).length}</strong></div>
      <div class="kpi-card"><span>Appels IA totaux</span><strong>${stats.total_calls}</strong></div>
      <div class="kpi-card"><span>Taux de réussite</span><strong>${rate} %</strong></div>
      <div class="kpi-card"><span>Latence moyenne</span><strong>${stats.avg_latency_ms} ms</strong></div>
      <div class="kpi-card"><span>Bascules de secours</span><strong>${stats.fallback_count}</strong></div>
    `;
    $("adminUsersBody").innerHTML = (uData.users || [])
      .map(
        (u) => `
      <tr>
        <td><strong>${esc(u.first_name)} ${esc(u.last_name)}</strong></td>
        <td>${esc(u.email)}</td>
        <td><span class="meta-pill subtle">${esc(u.role)}</span></td>
        <td>${u.project_count}</td>
        <td>${u.ai_calls_count}</td>
        <td><span class="meta-pill ${u.is_active ? "perm-owner" : "perm-read"}">${u.is_active ? "Actif" : "Désactivé"}</span></td>
        <td>${
          u.id === state.user.id
            ? `<span class="muted-xs">—</span>`
            : `<button class="btn btn-sm ${u.is_active ? "btn-danger-ghost" : "btn-secondary"}" data-toggle-user="${esc(u.id)}" data-active="${u.is_active ? "0" : "1"}" type="button">
                 ${u.is_active ? "Désactiver" : "Réactiver"}
               </button>`
        }</td>
      </tr>`
      )
      .join("");
    $("adminUsersBody").querySelectorAll("[data-toggle-user]").forEach((btn) => {
      btn.addEventListener("click", async () => {
        try {
          await api(`/api/v1/admin/users/${btn.getAttribute("data-toggle-user")}`, "PATCH", {
            is_active: btn.getAttribute("data-active") === "1",
          });
          toast("Statut du compte mis à jour.", "ok");
          await loadAdminData();
        } catch (err) {
          toast(err.message, "err");
        }
      });
    });

    const provs = stats.by_provider || [];
    $("adminProvidersBody").innerHTML = provs.length
      ? provs
          .map(
            (p) => `<tr><td>${esc(p.provider)}</td><td><code>${esc(p.model)}</code></td><td>${p.calls}</td><td>${p.errors}</td><td>${Math.round(p.avg_latency_ms)} ms</td></tr>`
          )
          .join("")
      : `<tr><td colspan="5" class="muted-xs">Aucun appel IA enregistré pour l’instant.</td></tr>`;
  } catch (err) {
    toast(err.message, "err");
  }
}

// ---------- Boot ----------
async function boot() {
  try {
    const [health, exData] = await Promise.all([
      api("/api/v1/health"),
      api("/api/v1/examples"),
    ]);
    state.examples = exData.examples || [];
    renderExamples();
    if (health.available_providers?.includes("gemini")) {
      $("studioProviderSelect").value = "gemini";
    } else {
      $("studioProviderSelect").value = "mock";
    }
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
