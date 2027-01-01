/* Modelia — Workbench AGL UML (style StarUML / VS Code).
 * Thème sombre/clair, vérif email OTP, explorateur en arbre, 5 types UML,
 * mode Auto, droits lecture/modification/export, export PNG fond blanc.
 */

const SVG_NS = "http://www.w3.org/2000/svg";
const TOKEN_KEY = "modelia_jwt_token";
const THEME_KEY = "modelia_theme";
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
  auto: "L’IA sélectionne la vue la plus adaptée à votre texte.",
  class: "Entités, attributs, méthodes et relations.",
  use_case: "Acteurs et fonctionnalités du système.",
  sequence: "Échanges chronologiques entre composants.",
  activity: "Parcours étape par étape avec décisions.",
  state: "Cycle de vie et changements de statut.",
};

const state = {
  token: localStorage.getItem(TOKEN_KEY) || null,
  theme: localStorage.getItem(THEME_KEY) || "dark",
  user: null,
  projects: [],
  projectDiagrams: new Map(),
  selectedProjectId: null,
  sharedDiagrams: [],
  activePanel: "assistant",
  searchQuery: "",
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

function applyTheme(theme) {
  state.theme = theme;
  document.documentElement.setAttribute("data-theme", theme);
  localStorage.setItem(THEME_KEY, theme);
  if (state.currentDiagram) renderStudioDiagram();
}

function toggleTheme() {
  applyTheme(state.theme === "dark" ? "light" : "dark");
}

function cssVar(name) {
  return getComputedStyle(document.documentElement).getPropertyValue(name).trim();
}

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

function _serializeLightSvg() {
  const prevTheme = state.theme;
  if (prevTheme === "dark") {
    document.documentElement.setAttribute("data-theme", "light");
    renderStudioDiagram();
  }
  const svg = $("studioSvg");
  const w = Number(svg.getAttribute("width")) || 1000;
  const h = Number(svg.getAttribute("height")) || 650;
  const cloneSvg = svg.cloneNode(true);
  cloneSvg.style.transform = "";
  let serialized = new XMLSerializer().serializeToString(cloneSvg);
  serialized = serialized
    .replaceAll("var(--canvas-bg)", "#FFFFFF")
    .replaceAll("var(--uml-stroke)", "#334155");
  if (prevTheme === "dark") {
    document.documentElement.setAttribute("data-theme", "dark");
    renderStudioDiagram();
  }
  return { serialized, w, h };
}

function exportSvgAsPng(filename) {
  const { serialized, w, h } = _serializeLightSvg();
  const url = URL.createObjectURL(new Blob([serialized], { type: "image/svg+xml;charset=utf-8" }));
  const img = new Image();
  img.onload = () => {
    const scale = 2;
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
        toast("Image PNG exportée (fond blanc).", "ok");
      }
    }, "image/png");
  };
  img.onerror = () => {
    URL.revokeObjectURL(url);
    toast("Export PNG impossible — utilisez SVG.", "err");
  };
  img.src = url;
}

function exportSvgAsPdf() {
  const d = state.currentDiagram;
  if (!d) return;
  const { serialized } = _serializeLightSvg();
  const win = window.open("", "_blank", "width=1100,height=780");
  if (!win) return toast("Autorisez les pop-ups pour exporter en PDF.", "err");
  const dateStr = new Date().toLocaleDateString("fr-FR");
  const typeLabel = TYPE_LABELS[d.type] || d.type;
  win.document.open();
  win.document.write(`<!DOCTYPE html><html lang="fr"><head><meta charset="UTF-8"><title>${esc(d.title)}</title>
<style>
  @page { size: landscape; margin: 12mm; }
  body { font-family: Inter, Arial, sans-serif; color: #0f172a; margin: 0; background: #fff; }
  header { display:flex; justify-content:space-between; align-items:baseline; border-bottom:1px solid #cbd5e1; padding-bottom:8px; margin-bottom:14px; }
  h1 { font-size: 16px; margin: 0; }
  .meta { font-size: 11px; color: #64748b; }
  .stage { display:flex; justify-content:center; align-items:flex-start; }
  svg { max-width: 100%; height: auto; }
  footer { margin-top: 14px; font-size: 10px; color: #94a3b8; text-align:right; }
</style></head><body>
<header><h1>${esc(d.title)}</h1><span class="meta">Diagramme : ${esc(typeLabel)} · Version v${d.current_version} · ${esc(dateStr)}</span></header>
<div class="stage">${serialized}</div>
<footer>Généré avec Modelia — AGL UML</footer>
<script>window.onload = function(){ setTimeout(function(){ window.print(); }, 200); };<\/script>
</body></html>`);
  win.document.close();
  toast("Aperçu PDF ouvert — choisissez « Enregistrer au format PDF ».", "ok");
}

async function api(path, method = "GET", body = null) {
  const headers = {};
  if (body !== null) headers["Content-Type"] = "application/json";
  if (state.token) headers["Authorization"] = `Bearer ${state.token}`;
  const resp = await fetch(path, { method, headers, body: body !== null ? JSON.stringify(body) : undefined });
  if (resp.status === 204) return null;
  const data = await resp.json().catch(() => ({}));
  if (!resp.ok) {
    if (resp.status === 401 && !path.startsWith("/api/v1/auth/")) logout();
    const err = new Error(data.error || `Erreur (${resp.status})`);
    err.status = resp.status;
    err.payload = data;
    throw err;
  }
  return data;
}

function showView(name) {
  $("viewAuth").classList.toggle("hidden", name !== "auth");
  $("viewWorkbench").classList.toggle("hidden", name !== "workbench");
  $("viewAdmin").classList.toggle("hidden", name !== "admin");
}

function openModal(id) { $(id).classList.remove("hidden"); }
function closeModal(id) { $(id).classList.add("hidden"); }
document.querySelectorAll("[data-close]").forEach((b) => b.addEventListener("click", () => closeModal(b.getAttribute("data-close"))));

function logout() {
  state.token = null;
  state.user = null;
  state.currentDiagram = null;
  localStorage.removeItem(TOKEN_KEY);
  showView("auth");
}

// ---------- Activity Rail ----------
function switchPanel(panelName, forceOpen = false) {
  const ideMain = $("ideMain");
  const alreadyOpen = state.activePanel === panelName && !ideMain.classList.contains("drawer-closed");
  if (alreadyOpen && !forceOpen) {
    ideMain.classList.add("drawer-closed");
    return;
  }
  state.activePanel = panelName;
  ideMain.classList.remove("drawer-closed");
  document.querySelectorAll(".rail-btn[data-panel]").forEach((b) => {
    b.classList.toggle("active", b.getAttribute("data-panel") === panelName);
  });
  ["explorer", "assistant", "history"].forEach((p) => {
    $(`panel-${p}`).classList.toggle("hidden", p !== panelName);
  });
  if (panelName === "history") loadHistoryPane();
}

document.querySelectorAll(".rail-btn[data-panel]").forEach((btn) => {
  btn.addEventListener("click", () => switchPanel(btn.getAttribute("data-panel")));
});
$("btnStartAssistant").addEventListener("click", () => switchPanel("assistant", true));
$("btnThemeToggle").addEventListener("click", toggleTheme);
$("btnThemeToggleAdmin").addEventListener("click", toggleTheme);
$("btnLogout").addEventListener("click", logout);
$("btnLogoutAdmin").addEventListener("click", logout);

// ---------- Auth + OTP ----------
$("tabLogin").addEventListener("click", () => {
  $("tabLogin").classList.add("active"); $("tabRegister").classList.remove("active");
  $("loginForm").classList.remove("hidden"); $("registerForm").classList.add("hidden");
});
$("tabRegister").addEventListener("click", () => {
  $("tabRegister").classList.add("active"); $("tabLogin").classList.remove("active");
  $("registerForm").classList.remove("hidden"); $("loginForm").classList.add("hidden");
});

$("btnSendCode").addEventListener("click", async () => {
  const email = $("regEmail").value.trim();
  if (!email) return toast("Saisissez d’abord votre adresse email.", "err");
  const btn = $("btnSendCode");
  btn.disabled = true; btn.textContent = "Envoi…";
  try {
    const res = await api("/api/v1/auth/send-code", "POST", { email });
    const notice = $("otpNotice");
    notice.classList.remove("hidden");
    if (res.demo_code) {
      notice.textContent = `Mode test (email non configuré sur le serveur) — code : ${res.demo_code}`;
    } else {
      notice.textContent = `Code à 6 chiffres envoyé à ${res.email}. Vérifiez votre boîte mail (ou spams).`;
    }
    toast("Code de vérification généré.", "ok");
  } catch (err) {
    toast(err.message, "err");
  } finally {
    btn.disabled = false; btn.textContent = "Envoyer le code";
  }
});

$("loginForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  try {
    const res = await api("/api/v1/auth/login", "POST", {
      email: $("loginEmail").value.trim(),
      password: $("loginPassword").value,
    });
    state.token = res.access_token; state.user = res.user;
    localStorage.setItem(TOKEN_KEY, state.token);
    await enterApp();
  } catch (err) { toast(err.message, "err"); }
});

$("registerForm").addEventListener("submit", async (e) => {
  e.preventDefault();
  const code = $("regOtpCode").value.trim();
  if (!code) return toast("Cliquez sur « Envoyer le code » et saisissez les 6 chiffres reçus.", "err");
  try {
    const res = await api("/api/v1/auth/register", "POST", {
      first_name: $("regFirstName").value.trim(),
      last_name: $("regLastName").value.trim(),
      email: $("regEmail").value.trim(),
      password: $("regPassword").value,
      verification_code: code,
    });
    state.token = res.access_token; state.user = res.user;
    localStorage.setItem(TOKEN_KEY, state.token);
    toast("Email vérifié et compte créé.", "ok");
    await enterApp();
  } catch (err) { toast(err.message, "err"); }
});

async function enterApp() {
  if (state.user.role === "admin") {
    $("adminUserBadge").textContent = `${state.user.first_name} ${state.user.last_name}`;
    showView("admin");
    await loadAdminData();
    return;
  }
  $("sbUser").textContent = `${state.user.first_name} ${state.user.last_name}`;
  showView("workbench");
  switchPanel("assistant", true);
  await loadExplorer();
  updateStatusBar();
}

// ---------- Explorer ----------
$("treeSearch").addEventListener("input", (e) => {
  state.searchQuery = e.target.value.trim().toLowerCase();
  renderExplorer();
});

async function loadExplorer() {
  const [projData, sharedData] = await Promise.all([
    api("/api/v1/projects"),
    api("/api/v1/diagrams/shared-with-me"),
  ]);
  state.projects = projData.projects || [];
  state.sharedDiagrams = sharedData.diagrams || [];
  if (!state.selectedProjectId && state.projects.length > 0) {
    state.selectedProjectId = state.projects[0].id;
  }
  await Promise.all(
    state.projects.map(async (p) => {
      const { diagrams } = await api(`/api/v1/projects/${p.id}/diagrams`);
      state.projectDiagrams.set(p.id, diagrams || []);
    })
  );
  renderExplorer();
}

function renderExplorer() {
  const q = state.searchQuery;
  const projWrap = $("explorerProjects");
  if (!state.projects.length) {
    projWrap.innerHTML = `<div class="tree-empty">Aucun projet</div>`;
  } else {
    projWrap.innerHTML = state.projects
      .map((p) => {
        const diags = (state.projectDiagrams.get(p.id) || []).filter(
          (d) => !q || d.title.toLowerCase().includes(q)
        );
        if (q && !p.name.toLowerCase().includes(q) && diags.length === 0) return "";
        const isSel = p.id === state.selectedProjectId;
        const rows = diags
          .map(
            (d) => `
          <div class="tree-diag-row ${state.currentDiagram?.id === d.id ? "active" : ""}" data-open="${esc(d.id)}">
            <span class="tree-row-label" title="${esc(d.title)}">${esc(d.title)}</span>
            <span class="tab-ver">v${d.current_version}</span>
            <span class="tree-row-actions">
              <button class="tree-act-btn" data-ren-diag="${esc(d.id)}" data-cur-title="${esc(d.title)}" type="button" title="Renommer">✎</button>
              <button class="tree-act-btn danger" data-del-diag="${esc(d.id)}" data-cur-title="${esc(d.title)}" type="button" title="Supprimer">×</button>
            </span>
          </div>`
          )
          .join("");
        return `
          <div class="tree-proj-row ${isSel ? "active" : ""}" data-proj="${esc(p.id)}">
            <span class="tree-row-label" title="${esc(p.name)}">▾ ${esc(p.name)}</span>
            <span class="tab-ver">${(state.projectDiagrams.get(p.id) || []).length}</span>
            <span class="tree-row-actions">
              <button class="tree-act-btn" data-ren-proj="${esc(p.id)}" data-cur-name="${esc(p.name)}" type="button" title="Renommer le projet">✎</button>
              <button class="tree-act-btn danger" data-del-proj="${esc(p.id)}" data-cur-name="${esc(p.name)}" type="button" title="Supprimer le projet">×</button>
            </span>
          </div>
          ${rows || `<div class="tree-empty" style="padding-left:20px">Vide</div>`}
        `;
      })
      .join("");
    projWrap.querySelectorAll("[data-proj]").forEach((row) => {
      row.addEventListener("click", () => {
        state.selectedProjectId = row.getAttribute("data-proj");
        renderExplorer();
      });
    });
    projWrap.querySelectorAll("[data-open]").forEach((row) => {
      row.addEventListener("click", () => openDiagram(row.getAttribute("data-open")));
    });
    projWrap.querySelectorAll("[data-ren-proj]").forEach((btn) => {
      btn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const pid = btn.getAttribute("data-ren-proj");
        const next = prompt("Nouveau nom du projet :", btn.getAttribute("data-cur-name") || "");
        if (!next || !next.trim()) return;
        try {
          await api(`/api/v1/projects/${pid}`, "PATCH", { name: next.trim() });
          toast("Projet renommé.", "ok");
          await loadExplorer();
        } catch (err) { toast(err.message, "err"); }
      });
    });
    projWrap.querySelectorAll("[data-del-proj]").forEach((btn) => {
      btn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const pid = btn.getAttribute("data-del-proj");
        const name = btn.getAttribute("data-cur-name") || "ce projet";
        if (!confirm(`Supprimer le projet « ${name} » et tous ses diagrammes ?`)) return;
        try {
          await api(`/api/v1/projects/${pid}`, "DELETE");
          if (state.currentDiagram?.project_id === pid) $("btnNewDiagram").click();
          if (state.selectedProjectId === pid) state.selectedProjectId = null;
          toast("Projet supprimé.", "ok");
          await loadExplorer();
        } catch (err) { toast(err.message, "err"); }
      });
    });
    projWrap.querySelectorAll("[data-ren-diag]").forEach((btn) => {
      btn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const did = btn.getAttribute("data-ren-diag");
        const next = prompt("Nouveau titre du diagramme :", btn.getAttribute("data-cur-title") || "");
        if (!next || !next.trim()) return;
        try {
          const updated = await api(`/api/v1/diagrams/${did}`, "PATCH", { title: next.trim() });
          if (state.currentDiagram?.id === did) {
            state.currentDiagram.title = updated.title;
            $("studioDocTitle").textContent = updated.title;
          }
          toast("Diagramme renommé.", "ok");
          await loadExplorer();
        } catch (err) { toast(err.message, "err"); }
      });
    });
    projWrap.querySelectorAll("[data-del-diag]").forEach((btn) => {
      btn.addEventListener("click", async (ev) => {
        ev.stopPropagation();
        const did = btn.getAttribute("data-del-diag");
        const name = btn.getAttribute("data-cur-title") || "ce diagramme";
        if (!confirm(`Supprimer définitivement « ${name} » ?`)) return;
        try {
          await api(`/api/v1/diagrams/${did}`, "DELETE");
          if (state.currentDiagram?.id === did) $("btnNewDiagram").click();
          toast("Diagramme supprimé.", "ok");
          await loadExplorer();
        } catch (err) { toast(err.message, "err"); }
      });
    });
  }

  const shared = state.sharedDiagrams.filter(
    (d) => !q || d.title.toLowerCase().includes(q) || (d.owner_name || "").toLowerCase().includes(q)
  );
  const shWrap = $("explorerShared");
  shWrap.innerHTML = shared.length
    ? shared
        .map(
          (d) => `
      <div class="tree-diag-row ${state.currentDiagram?.id === d.id ? "active" : ""}" style="padding-left:8px" data-open="${esc(d.id)}">
        <span>${esc(d.title)}</span>
        <span class="perm-badge ${d.permission === "write" ? "write" : "read"}">${d.permission === "write" ? "Modif." : "Lect."}</span>
      </div>`
        )
        .join("")
    : `<div class="tree-empty">Aucun partage</div>`;
  shWrap.querySelectorAll("[data-open]").forEach((row) => {
    row.addEventListener("click", () => openDiagram(row.getAttribute("data-open")));
  });
}

$("btnNewProject").addEventListener("click", () => {
  $("newProjName").value = ""; $("newProjDesc").value = "";
  openModal("modalProject");
});
$("btnConfirmProject").addEventListener("click", async () => {
  const name = $("newProjName").value.trim();
  if (!name) return toast("Indiquez un nom de projet.", "err");
  try {
    const p = await api("/api/v1/projects", "POST", { name, description: $("newProjDesc").value.trim() });
    state.selectedProjectId = p.id;
    closeModal("modalProject");
    toast("Projet créé.", "ok");
    await loadExplorer();
  } catch (err) { toast(err.message, "err"); }
});

$("btnNewDiagram").addEventListener("click", () => {
  state.currentDiagram = null;
  state.selectedType = "auto";
  $("diagramTypeSelect").value = "auto";
  $("typeHelperText").textContent = TYPE_HELPERS.auto;
  $("studioDocTitle").textContent = "Nouveau diagramme";
  $("studioTypeBadge").textContent = "Auto";
  $("studioVersionPill").textContent = "brouillon";
  $("autoReasonBanner").classList.add("hidden");
  $("emptyCanvasState").classList.remove("hidden");
  $("canvasScroll").classList.add("hidden");
  $("floatingChat").classList.add("hidden");
  setPermissionUI("owner", true);
  setValidationStatus(null);
  switchPanel("assistant", true);
  updateStatusBar();
});

async function openDiagram(id) {
  try {
    const d = await api(`/api/v1/diagrams/${id}`);
    state.currentDiagram = d;
    state.selectedType = d.type;
    state.zoom = 1;
    $("diagramTypeSelect").value = d.type;
    $("typeHelperText").textContent = TYPE_HELPERS[d.type] || "";
    $("studioDocTitle").textContent = d.title;
    $("studioTypeBadge").textContent = TYPE_LABELS[d.type] || d.type;
    $("studioVersionPill").textContent = `v${d.current_version}`;
    $("autoReasonBanner").classList.add("hidden");
    setPermissionUI(d.permission || "read", d.can_export !== false);
    setValidationStatus(d.validation);
    renderStudioDiagram();
    renderExplorer();
    updateStatusBar();
    if (state.activePanel === "history") loadHistoryPane();
  } catch (err) { toast(err.message, "err"); }
}

function setPermissionUI(perm, canExport = true) {
  const pill = $("studioPermPill");
  const isRO = perm === "read", isOwner = perm === "owner";
  pill.className = `perm-badge ${isOwner ? "owner" : perm === "write" ? "write" : "read"}`;
  pill.textContent = isOwner ? "Propriétaire" : perm === "write" ? "Modification" : "Lecture seule";

  const notes = [];
  if (isRO) notes.push("Lecture seule : modification désactivée.");
  if (!isOwner && !canExport) notes.push("Export désactivé par le propriétaire.");
  $("readOnlyBanner").classList.toggle("hidden", notes.length === 0);
  $("accessNoticeText").textContent = notes.join(" · ");

  $("btnStudioShare").classList.toggle("hidden", !isOwner || !state.currentDiagram);
  $("studioChatInput").disabled = isRO;
  $("btnStudioChatSend").disabled = isRO;
  $("btnToggleManual").disabled = isRO;
  document.querySelectorAll("[data-export]").forEach((b) => { b.disabled = !isOwner && !canExport; });
}

function setValidationStatus(val) {
  const dot = $("tabValidDot");
  if (!val) { dot.className = "dot neutral"; $("sbValid").textContent = "Prêt"; return; }
  if (val.is_valid && !(val.warning_count || 0)) { dot.className = "dot ok"; $("sbValid").textContent = "UML valide"; }
  else if (val.is_valid) { dot.className = "dot warn"; $("sbValid").textContent = `${val.warning_count} avert.`; }
  else { dot.className = "dot err"; $("sbValid").textContent = `${val.error_count} erreur(s)`; }
}

function updateStatusBar() {
  const d = state.currentDiagram?.content_json;
  const elCount = d?.elements?.length || 0;
  const relCount = d?.relations?.length || 0;
  $("sbCounts").textContent = `${elCount} élément(s) · ${relCount} relation(s)`;
  $("sbZoom").textContent = `${Math.round(state.zoom * 100)}%`;
  $("sbModel").textContent = $("studioProviderSelect").value === "gemini" ? "Gemini 2.5 Flash" : "Mode Mock";
}

// ---------- Assistant ----------
$("diagramTypeSelect").addEventListener("change", (e) => {
  state.selectedType = e.target.value;
  $("typeHelperText").textContent = TYPE_HELPERS[state.selectedType] || "";
});
$("studioProviderSelect").addEventListener("change", updateStatusBar);

function populateExamples() {
  $("exampleSelect").innerHTML = `<option value="">Exemples…</option>` +
    state.examples.map((ex, i) => `<option value="${i}">${esc(ex.title)}</option>`).join("");
}
$("exampleSelect").addEventListener("change", (e) => {
  if (e.target.value === "") return;
  $("studioInputText").value = state.examples[Number(e.target.value)].text;
  state.selectedType = "auto"; $("diagramTypeSelect").value = "auto";
  $("typeHelperText").textContent = TYPE_HELPERS.auto;
  $("analysisBox").classList.add("hidden");
  e.target.value = "";
});

$("btnImportFile").addEventListener("click", () => $("importFileInput").click());
$("importFileInput").addEventListener("change", (e) => {
  const file = e.target.files?.[0];
  e.target.value = "";
  if (!file) return;
  if (file.size > 200 * 1024) return toast("Fichier trop volumineux (max 200 Ko).", "err");
  const reader = new FileReader();
  reader.onload = () => {
    $("studioInputText").value = String(reader.result || "").trim();
    $("analysisBox").classList.add("hidden");
    toast(`Fichier « ${file.name} » importé.`, "ok");
  };
  reader.onerror = () => toast("Impossible de lire ce fichier.", "err");
  reader.readAsText(file, "utf-8");
});

$("btnCheckText").addEventListener("click", async () => {
  const text = $("studioInputText").value.trim();
  if (!text) return toast("Saisissez une description.", "err");
  const btn = $("btnCheckText"); btn.disabled = true; btn.textContent = "Analyse…";
  try {
    const res = await api("/api/v1/ai/analyze", "POST", { text, project_id: state.selectedProjectId, provider: $("studioProviderSelect").value });
    $("analysisBox").classList.remove("hidden");
    const items = res.incoherences || [];
    $("analysisSummary").textContent = items.length ? `${items.length} point(s)` : "Cohérent";
    $("analysisItems").innerHTML = items.length
      ? items.map((i) => `<div class="an-item ${esc(i.severite)}"><div>${esc(i.description)}</div>${i.suggestion ? `<div class="an-sug">${esc(i.suggestion)}</div>` : ""}</div>`).join("")
      : `<div class="an-item">Aucune contradiction détectée.</div>`;
  } catch (err) { toast(err.message, "err"); }
  finally { btn.disabled = false; btn.textContent = "Analyser"; }
});
$("btnCloseAnalysis").addEventListener("click", () => $("analysisBox").classList.add("hidden"));

function showContextBanner(actualType, reason) {
  const label = TYPE_LABELS[actualType] || actualType;
  $("autoReasonText").innerHTML = reason
    ? `Vue choisie : <strong>${esc(label)}</strong> — ${esc(reason)}`
    : `Vue actuelle : <strong>${esc(label)}</strong>`;
  const others = ["class", "use_case", "sequence", "activity", "state"].filter((t) => t !== actualType);
  $("otherViewsRow").innerHTML = `<span class="drawer-hint">Autres vues :</span>` +
    others.map((t) => `<button class="view-switch-btn" data-sw="${t}" type="button">${esc(TYPE_LABELS[t])}</button>`).join("");
  $("otherViewsRow").querySelectorAll("[data-sw]").forEach((b) => {
    b.addEventListener("click", () => {
      state.selectedType = b.getAttribute("data-sw");
      $("diagramTypeSelect").value = state.selectedType;
      $("studioInputText").value = state.lastPromptText;
      $("btnGenerateDiagram").click();
    });
  });
  $("autoReasonBanner").classList.remove("hidden");
}

$("btnGenerateDiagram").addEventListener("click", async () => {
  const text = $("studioInputText").value.trim();
  if (!text) return toast("Saisissez une description.", "err");
  if (!state.selectedProjectId) return toast("Créez d’abord un projet (+P dans l’Explorateur).", "err");
  const btn = $("btnGenerateDiagram"); btn.disabled = true; btn.textContent = "Génération…";
  try {
    const res = await api("/api/v1/ai/generate", "POST", {
      project_id: state.selectedProjectId,
      text, diagram_type: state.selectedType, provider: $("studioProviderSelect").value,
    });
    state.lastPromptText = text;
    state.currentDiagram = { ...res, permission: "owner", can_export: true };
    $("studioDocTitle").textContent = res.title;
    $("studioTypeBadge").textContent = TYPE_LABELS[res.type] || res.type;
    $("studioVersionPill").textContent = `v${res.current_version}`;
    setPermissionUI("owner", true);
    setValidationStatus(res.validation);
    if (res.content_json.diagram_type === "class") layoutClasses(res.content_json);
    renderStudioDiagram();
    showContextBanner(res.type, res.auto_selected ? res.selection_reason : null);
    await loadExplorer();
    updateStatusBar();
    toast("Diagramme généré.", "ok");
  } catch (err) { toast(err.message, "err"); }
  finally { btn.disabled = false; btn.textContent = "Générer le diagramme"; }
});

async function sendChatEdit() {
  if (!state.currentDiagram) return;
  const msg = $("studioChatInput").value.trim();
  if (!msg) return;
  const fb = $("chatFeedback");
  $("btnStudioChatSend").disabled = true;
  fb.className = "cmd-feedback"; fb.textContent = "Mise à jour…";
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/ai-correct`, "POST", {
      message: msg, provider: $("studioProviderSelect").value,
    });
    if (res.status === "clarification") fb.textContent = res.question;
    else if (res.status === "invalid") { fb.className = "cmd-feedback err"; fb.textContent = res.error; }
    else if (res.status === "ok") {
      state.currentDiagram = { ...res.diagram, permission: state.currentDiagram.permission, can_export: state.currentDiagram.can_export, validation: res.validation };
      $("studioVersionPill").textContent = `v${res.diagram.current_version}`;
      setValidationStatus(res.validation);
      if (state.currentDiagram.content_json.diagram_type === "class") layoutClasses(state.currentDiagram.content_json);
      renderStudioDiagram(); updateStatusBar();
      $("studioChatInput").value = "";
      fb.textContent = `Enregistré (v${res.diagram.current_version}).`;
      setTimeout(() => fb.classList.add("hidden"), 2500);
      loadExplorer();
    }
  } catch (err) { fb.className = "cmd-feedback err"; fb.textContent = err.message; }
  finally { $("btnStudioChatSend").disabled = state.currentDiagram.permission === "read"; }
}
$("btnStudioChatSend").addEventListener("click", sendChatEdit);
$("studioChatInput").addEventListener("keydown", (e) => { if (e.key === "Enter") sendChatEdit(); });

$("btnStudioExplain").addEventListener("click", async () => {
  if (!state.currentDiagram) return toast("Ouvrez d’abord un diagramme.", "err");
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/ai-explain`, "POST", { provider: $("studioProviderSelect").value });
    $("resultModalTitle").textContent = "Explication";
    $("resultModalBody").textContent = res.explanation;
    state.resultDownload = { name: `${state.currentDiagram.title}_explication.md`, mime: "text/markdown;charset=utf-8" };
    openModal("modalTextResult");
  } catch (err) { toast(err.message, "err"); }
});

$("btnStudioEvaluate").addEventListener("click", async () => {
  if (!state.currentDiagram) return toast("Ouvrez d’abord un diagramme.", "err");
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/ai-evaluate`, "POST", { provider: $("studioProviderSelect").value });
    $("resultModalTitle").textContent = `Évaluation (${res.score ?? "N/A"}/100)`;
    $("resultModalBody").textContent = [res.summary || "", "", "Points à revoir :", ...(res.errors?.length ? res.errors.map((x) => `- ${x}`) : ["- Aucune erreur majeure."]), "", "Conseils :", ...(res.advice?.length ? res.advice.map((x) => `- ${x}`) : ["- RAS."])].join("\n");
    state.resultDownload = { name: `${state.currentDiagram.title}_evaluation.txt`, mime: "text/plain;charset=utf-8" };
    openModal("modalTextResult");
  } catch (err) { toast(err.message, "err"); }
});

// ---------- History ----------
async function loadHistoryPane() {
  const wrap = $("versionsList");
  if (!state.currentDiagram) { wrap.innerHTML = `<p class="drawer-hint">Aucun diagramme ouvert.</p>`; return; }
  const { versions } = await api(`/api/v1/diagrams/${state.currentDiagram.id}/versions`);
  const canRestore = state.currentDiagram.permission !== "read";
  wrap.innerHTML = (versions || [])
    .map((v) => `
      <div class="version-row">
        <div><strong>v${v.version_number}</strong> · ${esc(v.change_summary)}<div class="drawer-hint">${esc(v.author_name)}</div></div>
        ${v.version_number === state.currentDiagram.current_version ? `<span class="perm-badge owner">Active</span>` : canRestore ? `<button class="btn btn-ghost btn-sm" data-rv="${v.version_number}" type="button">Restaurer</button>` : ""}
      </div>`)
    .join("");
  wrap.querySelectorAll("[data-rv]").forEach((b) => {
    b.addEventListener("click", async () => {
      try {
        const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/versions/${b.getAttribute("data-rv")}/restore`, "POST");
        state.currentDiagram = { ...res, permission: state.currentDiagram.permission, can_export: state.currentDiagram.can_export };
        $("studioVersionPill").textContent = `v${res.current_version}`;
        setValidationStatus(res.validation); renderStudioDiagram(); loadHistoryPane(); loadExplorer();
        toast("Version restaurée.", "ok");
      } catch (err) { toast(err.message, "err"); }
    });
  });
}

// ---------- Share (read / write / can_export) ----------
document.querySelectorAll(".perm-opt").forEach((b) => b.addEventListener("click", () => {
  state.sharePermissionChoice = b.getAttribute("data-perm");
  document.querySelectorAll(".perm-opt").forEach((x) => x.classList.toggle("active", x === b));
}));
$("btnStudioShare").addEventListener("click", async () => {
  if (!state.currentDiagram) return;
  openModal("modalShare"); await loadShares();
});
async function loadShares() {
  const { shares } = await api(`/api/v1/diagrams/${state.currentDiagram.id}/shares`);
  const wrap = $("sharesList");
  if (!shares?.length) { wrap.innerHTML = `<p class="drawer-hint">Aucun partage actif.</p>`; return; }
  wrap.innerHTML = shares.map((s) => `
    <div class="share-row" data-em="${esc(s.recipient_email)}">
      <div><strong>${esc(s.recipient_name)}</strong><div class="drawer-hint">${esc(s.recipient_email)}</div></div>
      <div class="share-row-actions">
        <select class="sp-sel"><option value="read" ${s.permission === "read" ? "selected" : ""}>Lecture</option><option value="write" ${s.permission === "write" ? "selected" : ""}>Modif.</option></select>
        <label class="export-chk"><input type="checkbox" class="sp-exp" ${s.can_export !== false ? "checked" : ""} />Export</label>
        <button class="btn btn-danger-ghost btn-sm" data-rev="${esc(s.id)}" type="button">Retirer</button>
      </div>
    </div>`).join("");
  wrap.querySelectorAll(".share-row").forEach((r) => {
    const email = r.getAttribute("data-em"), sel = r.querySelector(".sp-sel"), chk = r.querySelector(".sp-exp");
    const upd = async () => {
      try { await api(`/api/v1/diagrams/${state.currentDiagram.id}/shares`, "POST", { recipient_email: email, permission: sel.value, can_export: chk.checked }); toast("Droits mis à jour.", "ok"); }
      catch (err) { toast(err.message, "err"); }
    };
    sel.addEventListener("change", upd); chk.addEventListener("change", upd);
  });
  wrap.querySelectorAll("[data-rev]").forEach((b) => b.addEventListener("click", async () => {
    try { await api(`/api/v1/diagrams/${state.currentDiagram.id}/shares/${b.getAttribute("data-rev")}`, "DELETE"); toast("Accès retiré.", "ok"); await loadShares(); }
    catch (err) { toast(err.message, "err"); }
  }));
}
$("btnConfirmShare").addEventListener("click", async () => {
  const email = $("shareEmail").value.trim();
  if (!email) return toast("Indiquez un email.", "err");
  try {
    await api(`/api/v1/diagrams/${state.currentDiagram.id}/shares`, "POST", { recipient_email: email, permission: state.sharePermissionChoice, can_export: $("shareCanExport").checked });
    $("shareEmail").value = ""; toast("Accès accordé.", "ok"); await loadShares();
  } catch (err) { toast(err.message, "err"); }
});

// ---------- Exports & Optional Manual Palette ----------
$("btnExportMenu").addEventListener("click", (e) => { e.stopPropagation(); $("exportDropdown").classList.toggle("hidden"); });
document.addEventListener("click", () => $("exportDropdown").classList.add("hidden"));
document.querySelectorAll("[data-export]").forEach((btn) => btn.addEventListener("click", async () => {
  if (!state.currentDiagram) return toast("Ouvrez d’abord un diagramme.", "err");
  if (state.currentDiagram.permission !== "owner" && state.currentDiagram.can_export === false) return toast("Export interdit par le propriétaire.", "err");
  const fmt = btn.getAttribute("data-export");
  if (fmt === "pdf") return exportSvgAsPdf();
  if (fmt === "png") return exportSvgAsPng(`${state.currentDiagram.title}.png`);
  if (fmt === "svg") {
    let xml = new XMLSerializer().serializeToString($("studioSvg"));
    xml = xml.replaceAll("var(--canvas-bg)", "#FFFFFF").replaceAll("var(--uml-stroke)", "#334155");
    downloadText(`${state.currentDiagram.title}.svg`, xml, "image/svg+xml;charset=utf-8");
    return toast("Image SVG exportée.", "ok");
  }
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}/export?format=${fmt}`);
    $("resultModalTitle").textContent = `Export ${fmt.toUpperCase()}`;
    $("resultModalBody").textContent = res.content;
    state.resultDownload = { name: res.filename, mime: "text/plain;charset=utf-8" };
    openModal("modalTextResult");
  } catch (err) { toast(err.message, "err"); }
}));
$("btnResultCopy").addEventListener("click", () => { navigator.clipboard?.writeText($("resultModalBody").textContent); toast("Copié.", "ok"); });
$("btnResultDownload").addEventListener("click", () => downloadText(state.resultDownload.name, $("resultModalBody").textContent, state.resultDownload.mime));

$("btnToggleManual").addEventListener("click", () => {
  if (!state.currentDiagram || state.currentDiagram.permission === "read") return;
  switchPanel("assistant", true); $("manualToolsBox").classList.toggle("hidden");
});
$("btnManualAddClass").addEventListener("click", () => {
  const d = state.currentDiagram?.content_json;
  if (!d || d.diagram_type !== "class") return toast("Pour les diagrammes de classes.", "err");
  d.elements.push({ id: `c_${Date.now()}`, name: `Classe${d.elements.length + 1}`, kind: "class", attributes: [{ name: "id", type: "int", visibility: "-" }], methods: [] });
  layoutClasses(d); renderStudioDiagram(); updateStatusBar();
});
$("btnManualSave").addEventListener("click", async () => {
  if (!state.currentDiagram) return;
  try {
    const res = await api(`/api/v1/diagrams/${state.currentDiagram.id}`, "PUT", { content_json: state.currentDiagram.content_json, summary: "Ajustement manuel" });
    state.currentDiagram = { ...res, permission: state.currentDiagram.permission, can_export: state.currentDiagram.can_export };
    $("studioVersionPill").textContent = `v${res.current_version}`; setValidationStatus(res.validation); toast("Enregistré.", "ok");
  } catch (err) { toast(err.message, "err"); }
});

// ---------- Zoom & Relayout ----------
function applyZoom() { $("studioSvg").style.transform = `scale(${state.zoom})`; $("zoomLabel").textContent = `${Math.round(state.zoom * 100)}%`; updateStatusBar(); }
$("btnZoomIn").addEventListener("click", () => { state.zoom = Math.min(2, +(state.zoom + 0.1).toFixed(2)); applyZoom(); });
$("btnZoomOut").addEventListener("click", () => { state.zoom = Math.max(0.45, +(state.zoom - 0.1).toFixed(2)); applyZoom(); });
$("btnRelayout").addEventListener("click", () => {
  if (!state.currentDiagram) return;
  if (state.currentDiagram.content_json.diagram_type === "class") layoutClasses(state.currentDiagram.content_json);
  renderStudioDiagram();
});

// ---------- Theme-aware SVG Renderers (5 types) ----------
function computeClassSize(el) {
  const attrs = el.attributes || [], methods = el.methods || [];
  const attrLines = el.kind === "enum" ? attrs.map((a) => a.name) : attrs.map((a) => `${a.visibility || "-"}${a.name} : ${a.type || "String"}`);
  const methodLines = methods.map((m) => `${m.visibility || "+"}${m.name}(${(m.params || []).map((p) => `${p.name}:${p.type}`).join(", ")}) : ${m.return_type || "void"}`);
  const mono = "11.2px ui-monospace, SFMono-Regular, Menlo, monospace";
  const width = Math.max(195, Math.ceil(Math.max(measure(el.name || "", "650 12.8px Inter, sans-serif") + 44, ...attrLines.map((s) => measure(s, mono) + 26), ...methodLines.map((s) => measure(s, mono) + 26))));
  const attrH = attrLines.length ? attrLines.length * 18 + 14 : 16;
  const methH = el.kind === "enum" ? 0 : methodLines.length ? methodLines.length * 18 + 14 : 16;
  return { width, height: 42 + attrH + methH, attrLines, methodLines, attrH };
}

function layoutClasses(d) {
  const els = d.elements || []; if (!els.length) return;
  const cols = els.length <= 2 ? els.length : els.length <= 4 ? 2 : Math.min(3, Math.ceil(Math.sqrt(els.length)));
  const sizes = els.map(computeClassSize), colW = new Array(cols).fill(0), rowH = new Array(Math.ceil(els.length / cols)).fill(0);
  els.forEach((_, i) => { colW[i % cols] = Math.max(colW[i % cols], sizes[i].width); rowH[Math.floor(i / cols)] = Math.max(rowH[Math.floor(i / cols)], sizes[i].height); });
  const colX = [], rowY = []; let x = 60, y = 54;
  for (let c = 0; c < cols; c++) { colX.push(x); x += colW[c] + 90; }
  for (let r = 0; r < rowH.length; r++) { rowY.push(y); y += rowH[r] + 80; }
  els.forEach((el, i) => { el.position = { x: Math.round(colX[i % cols] + (colW[i % cols] - sizes[i].width) / 2), y: Math.round(rowY[Math.floor(i / cols)]) }; });
}

function anchor(cx, cy, w, h, tx, ty) {
  const dx = tx - cx, dy = ty - cy; if (!dx && !dy) return { x: cx, y: cy };
  const t = Math.min((w / 2) / Math.abs(dx || 0.0001), (h / 2) / Math.abs(dy || 0.0001));
  return { x: cx + dx * t, y: cy + dy * t };
}

function renderStudioDiagram() {
  if (!state.currentDiagram) return;
  $("emptyCanvasState").classList.add("hidden"); $("canvasScroll").classList.remove("hidden"); $("floatingChat").classList.remove("hidden");
  const d = state.currentDiagram.content_json, svg = $("studioSvg"), lRel = $("svgRelations"), lEl = $("svgElements");
  lRel.innerHTML = ""; lEl.innerHTML = "";
  const pal = {
    bg: cssVar("--uml-bg"), head: cssVar("--uml-head"), stroke: cssVar("--uml-stroke"),
    text: cssVar("--uml-text"), muted: cssVar("--uml-muted"), lblBg: cssVar("--uml-label-bg"),
    accent: cssVar("--accent"),
  };
  if (d.diagram_type === "use_case") renderUseCases(d, svg, lRel, lEl, pal);
  else if (d.diagram_type === "sequence") renderSequence(d, svg, lRel, lEl, pal);
  else if (d.diagram_type === "activity" || d.diagram_type === "state") renderGraph(d, svg, lRel, lEl, pal);
  else renderClasses(d, svg, lRel, lEl, pal);
  applyZoom();
}

function renderClasses(d, svg, lRel, lEl, pal) {
  const elements = d.elements || []; if (elements.some((e) => !e.position)) layoutClasses(d);
  const metrics = new Map(); let maxX = 1100, maxY = 680;
  elements.forEach((el) => { const s = computeClassSize(el); metrics.set(el.id, { ...s, x: el.position.x, y: el.position.y }); maxX = Math.max(maxX, el.position.x + s.width + 120); maxY = Math.max(maxY, el.position.y + s.height + 140); });
  svg.setAttribute("width", String(maxX)); svg.setAttribute("height", String(maxY));

  (d.relations || []).forEach((rel) => {
    const s = metrics.get(rel.source), t = metrics.get(rel.target); if (!s || !t) return;
    const p1 = anchor(s.x + s.width / 2, s.y + s.height / 2, s.width, s.height, t.x + t.width / 2, t.y + t.height / 2);
    const p2 = anchor(t.x + t.width / 2, t.y + t.height / 2, t.width, t.height, s.x + s.width / 2, s.y + s.height / 2);
    const attrs = { x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y, stroke: pal.stroke, "stroke-width": 1.35 };
    if (rel.kind === "realization" || rel.kind === "dependency") attrs["stroke-dasharray"] = "5 4";
    if (rel.kind === "inheritance" || rel.kind === "realization") attrs["marker-end"] = "url(#m-triangle)";
    else if (rel.kind === "composition") attrs["marker-start"] = "url(#m-diamond-fill)";
    else if (rel.kind === "aggregation") attrs["marker-start"] = "url(#m-diamond-empty)";
    else if (rel.kind === "dependency") attrs["marker-end"] = "url(#m-open)";
    lRel.appendChild(svgEl("line", attrs));
    if (rel.label) {
      const tx = svgEl("text", { x: (p1.x + p2.x) / 2, y: (p1.y + p2.y) / 2 - 6, "text-anchor": "middle", "font-size": 10.6, fill: pal.muted });
      tx.textContent = rel.label; lRel.appendChild(tx);
    }
    const dist = Math.hypot(p2.x - p1.x, p2.y - p1.y) || 1, ux = (p2.x - p1.x) / dist, uy = (p2.y - p1.y) / dist;
    if (rel.source_multiplicity) { const sm = svgEl("text", { x: p1.x + ux * 18 - uy * 11, y: p1.y + uy * 18 + ux * 11, "text-anchor": "middle", "font-size": 10.2, fill: pal.text, "font-weight": 600 }); sm.textContent = rel.source_multiplicity; lRel.appendChild(sm); }
    if (rel.target_multiplicity) { const tm = svgEl("text", { x: p2.x - ux * 18 - uy * 11, y: p2.y - uy * 18 + ux * 11, "text-anchor": "middle", "font-size": 10.2, fill: pal.text, "font-weight": 600 }); tm.textContent = rel.target_multiplicity; lRel.appendChild(tm); }
  });

  elements.forEach((el) => {
    const m = metrics.get(el.id), g = svgEl("g", { class: "uml-node", transform: `translate(${m.x},${m.y})` });
    g.appendChild(svgEl("rect", { x: 0, y: 0, width: m.width, height: m.height, rx: 4, fill: pal.bg, stroke: pal.stroke, "stroke-width": 1.3 }));
    g.appendChild(svgEl("rect", { x: 0, y: 0, width: m.width, height: 42, rx: 4, fill: pal.head, stroke: pal.stroke, "stroke-width": 1.3 }));
    g.appendChild(svgEl("rect", { x: 1, y: 34, width: m.width - 2, height: 8, fill: pal.head }));
    const stereo = el.kind === "interface" ? "«interface»" : el.kind === "abstract" ? "«abstract»" : el.kind === "enum" ? "«enum»" : "";
    if (stereo) { const st = svgEl("text", { x: m.width / 2, y: 14, "text-anchor": "middle", "font-size": 9.8, fill: pal.muted, "font-style": "italic" }); st.textContent = stereo; g.appendChild(st); }
    const nm = svgEl("text", { x: m.width / 2, y: stereo ? 31 : 26, "text-anchor": "middle", "font-size": 12.8, "font-weight": 650, "font-style": el.kind === "abstract" ? "italic" : "normal", fill: pal.text });
    nm.textContent = el.name; g.appendChild(nm);
    let y = 42; g.appendChild(svgEl("line", { x1: 0, y1: y, x2: m.width, y2: y, stroke: pal.stroke, "stroke-opacity": 0.45 }));
    m.attrLines.forEach((line, i) => { const t = svgEl("text", { x: 11, y: y + 17 + i * 18, "font-size": 11.2, fill: pal.text, "font-family": "ui-monospace, Menlo, monospace" }); t.textContent = line; g.appendChild(t); });
    y += m.attrH;
    if (el.kind !== "enum") {
      g.appendChild(svgEl("line", { x1: 0, y1: y, x2: m.width, y2: y, stroke: pal.stroke, "stroke-opacity": 0.35 }));
      m.methodLines.forEach((line, i) => { const t = svgEl("text", { x: 11, y: y + 17 + i * 18, "font-size": 11.2, fill: pal.text, "font-family": "ui-monospace, Menlo, monospace" }); t.textContent = line; g.appendChild(t); });
    }
    if (state.currentDiagram.permission !== "read") {
      g.addEventListener("pointerdown", (ev) => {
        const rect = svg.getBoundingClientRect();
        state.dragging = { id: el.id, dx: (ev.clientX - rect.left) / state.zoom - el.position.x, dy: (ev.clientY - rect.top) / state.zoom - el.position.y };
        if (!$("manualToolsBox").classList.contains("hidden")) {
          $("manualInspector").innerHTML = `<label>Nom <input id="miName" type="text" value="${esc(el.name)}" /></label><div class="grid-2"><button id="miApply" class="btn btn-ghost btn-sm" type="button">Renommer</button><button id="miDel" class="btn btn-danger-ghost btn-sm" type="button">Supprimer</button></div>`;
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
  const el = (state.currentDiagram.content_json.elements || []).find((x) => x.id === state.dragging.id); if (!el) return;
  const rect = $("studioSvg").getBoundingClientRect();
  el.position.x = Math.max(16, Math.round((ev.clientX - rect.left) / state.zoom - state.dragging.dx));
  el.position.y = Math.max(16, Math.round((ev.clientY - rect.top) / state.zoom - state.dragging.dy));
  renderStudioDiagram();
});
window.addEventListener("pointerup", () => { state.dragging = null; });

function renderUseCases(d, svg, lRel, lEl, pal) {
  const actors = (d.elements || []).filter((e) => e.kind === "actor"), ucs = (d.elements || []).filter((e) => e.kind === "use_case"), pos = new Map();
  const sysX = 270, sysY = 44, sysW = 490, sysH = Math.max(250, ucs.length * 86 + 60);
  lRel.appendChild(svgEl("rect", { x: sysX, y: sysY, width: sysW, height: sysH, rx: 4, fill: pal.bg, stroke: pal.stroke, "stroke-width": 1.3 }));
  const st = svgEl("text", { x: sysX + sysW / 2, y: sysY + 26, "text-anchor": "middle", "font-size": 13, "font-weight": 650, fill: pal.text }); st.textContent = d.title; lRel.appendChild(st);
  actors.forEach((a, i) => pos.set(a.id, { x: 115, y: 115 + i * Math.max(110, Math.floor((sysH - 40) / Math.max(1, actors.length))), kind: "actor" }));
  ucs.forEach((u, i) => pos.set(u.id, { x: sysX + sysW / 2, y: sysY + 84 + i * 80, kind: "uc", rx: 165, ry: 26 }));
  svg.setAttribute("width", "900"); svg.setAttribute("height", String(Math.max(520, sysY + sysH + 120)));
  (d.relations || []).forEach((r) => {
    const s = pos.get(r.source), t = pos.get(r.target); if (!s || !t) return;
    const isSt = r.kind === "include" || r.kind === "extend";
    const x1 = s.kind === "actor" ? s.x + 22 : s.x + (t.x > s.x ? 95 : -95), x2 = t.kind === "uc" ? (s.x < t.x ? t.x - t.rx : t.x + t.rx) : t.x;
    const attrs = { x1, y1: s.y, x2, y2: t.y, stroke: isSt ? pal.accent : pal.stroke, "stroke-width": 1.3 };
    if (isSt) { attrs["stroke-dasharray"] = "5 4"; attrs["marker-end"] = "url(#m-open)"; }
    lRel.appendChild(svgEl("line", attrs));
    if (isSt) { const lbl = svgEl("text", { x: (x1 + x2) / 2, y: (s.y + t.y) / 2 - 5, "text-anchor": "middle", "font-size": 10.5, fill: pal.accent, "font-style": "italic" }); lbl.textContent = r.kind === "include" ? "«include»" : "«extend»"; lRel.appendChild(lbl); }
  });
  actors.forEach((a) => {
    const p = pos.get(a.id), g = svgEl("g", { transform: `translate(${p.x},${p.y})` });
    g.appendChild(svgEl("circle", { cx: 0, cy: -20, r: 9, fill: pal.bg, stroke: pal.text, "stroke-width": 1.5 }));
    g.appendChild(svgEl("line", { x1: 0, y1: -11, x2: 0, y2: 14, stroke: pal.text, "stroke-width": 1.5 }));
    g.appendChild(svgEl("line", { x1: -15, y1: -2, x2: 15, y2: -2, stroke: pal.text, "stroke-width": 1.5 }));
    g.appendChild(svgEl("line", { x1: 0, y1: 14, x2: -12, y2: 31, stroke: pal.text, "stroke-width": 1.5 }));
    g.appendChild(svgEl("line", { x1: 0, y1: 14, x2: 12, y2: 31, stroke: pal.text, "stroke-width": 1.5 }));
    const t = svgEl("text", { x: 0, y: 47, "text-anchor": "middle", "font-size": 11.8, "font-weight": 600, fill: pal.text }); t.textContent = a.name; g.appendChild(t); lEl.appendChild(g);
  });
  ucs.forEach((u) => {
    const p = pos.get(u.id), g = svgEl("g", { transform: `translate(${p.x},${p.y})` });
    g.appendChild(svgEl("ellipse", { cx: 0, cy: 0, rx: p.rx, ry: p.ry, fill: pal.head, stroke: pal.stroke, "stroke-width": 1.3 }));
    const t = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 11.8, "font-weight": 550, fill: pal.text }); t.textContent = u.name; g.appendChild(t); lEl.appendChild(g);
  });
}

function renderSequence(d, svg, lRel, lEl, pal) {
  const parts = d.elements || [], msgs = (d.relations || []).slice().sort((a, b) => (a.order || 999) - (b.order || 999));
  const stepX = Math.max(185, Math.min(245, 1000 / Math.max(1, parts.length))), startX = 115, topY = 48, msgY0 = 132, stepY = 56, endY = msgY0 + msgs.length * stepY + 46;
  svg.setAttribute("width", String(Math.max(880, startX + parts.length * stepX + 60))); svg.setAttribute("height", String(endY + 110));
  const xMap = new Map();
  parts.forEach((p, i) => {
    const cx = startX + i * stepX; xMap.set(p.id, cx);
    lRel.appendChild(svgEl("line", { x1: cx, y1: topY + 40, x2: cx, y2: endY, stroke: pal.stroke, "stroke-opacity": 0.5, "stroke-width": 1.2, "stroke-dasharray": "5 5" }));
    const w = Math.max(118, Math.ceil(measure(p.name, "600 12px Inter, sans-serif") + 28)), g = svgEl("g", { transform: `translate(${cx - w / 2},${topY})` });
    g.appendChild(svgEl("rect", { x: 0, y: 0, width: w, height: 40, rx: 4, fill: pal.head, stroke: pal.stroke, "stroke-width": 1.3 }));
    const t = svgEl("text", { x: w / 2, y: 24, "text-anchor": "middle", "font-size": 12, "font-weight": 600, fill: pal.text }); t.textContent = p.name; g.appendChild(t); lEl.appendChild(g);
  });
  msgs.forEach((m, i) => {
    const x1 = xMap.get(m.source), x2 = xMap.get(m.target); if (x1 === undefined || x2 === undefined) return;
    const y = msgY0 + i * stepY, attrs = { x1, y1: y, x2, y2: y, stroke: m.kind === "return" ? pal.muted : pal.text, "stroke-width": 1.3, "marker-end": "url(#m-open)" };
    if (m.kind === "return") attrs["stroke-dasharray"] = "5 4";
    lRel.appendChild(svgEl("line", attrs));
    const tx = svgEl("text", { x: (x1 + x2) / 2, y: y - 8, "text-anchor": "middle", "font-size": 11, fill: pal.text, "font-family": "ui-monospace, Menlo, monospace" });
    tx.textContent = `${m.order ? m.order + ". " : ""}${m.label || ""}`; lEl.appendChild(tx);
  });
}

function renderGraph(d, svg, lRel, lEl, pal) {
  const isState = d.diagram_type === "state", nodes = d.elements || [], edges = d.relations || [];
  const adj = new Map(), indeg = new Map();
  nodes.forEach((n) => { adj.set(n.id, []); indeg.set(n.id, 0); });
  edges.forEach((e) => { if (adj.has(e.source) && indeg.has(e.target)) { adj.get(e.source).push(e.target); indeg.set(e.target, indeg.get(e.target) + 1); } });
  const layer = new Map(), q = nodes.filter((n) => n.kind === "initial" || indeg.get(n.id) === 0).map((n) => { layer.set(n.id, 0); return n.id; });
  while (q.length) { const u = q.shift(); (adj.get(u) || []).forEach((v) => { if (!layer.has(v)) { layer.set(v, layer.get(u) + 1); q.push(v); } }); }
  nodes.forEach((n, i) => { if (!layer.has(n.id)) layer.set(n.id, i); });
  const buckets = new Map(); nodes.forEach((n) => { const lv = layer.get(n.id); if (!buckets.has(lv)) buckets.set(lv, []); buckets.get(lv).push(n); });
  const pos = new Map(); let maxRow = 0, maxW = 900;
  for (const [lv, arr] of buckets.entries()) {
    maxRow = Math.max(maxRow, lv); const span = (arr.length - 1) * 260, base = Math.max(480, span / 2 + 190);
    maxW = Math.max(maxW, base + span / 2 + 190);
    arr.forEach((n, i) => {
      const w = (n.kind === "initial" || n.kind === "final") ? 28 : Math.max(138, Math.ceil(measure(n.name || "", "600 12px Inter, sans-serif") + 40));
      const h = (n.kind === "initial" || n.kind === "final") ? 28 : (n.kind === "decision" || n.kind === "choice") ? 54 : 42;
      pos.set(n.id, { cx: base - span / 2 + i * 260, cy: 70 + lv * 118, w, h });
    });
  }
  svg.setAttribute("width", String(maxW)); svg.setAttribute("height", String(Math.max(520, (maxRow + 1) * 120 + 130)));
  const edgePairs = new Set(edges.map((e) => `${e.source}|${e.target}`)); let curveSlot = 0;
  edges.forEach((r) => {
    const s = pos.get(r.source), t = pos.get(r.target); if (!s || !t) return;
    const lvS = layer.get(r.source) ?? 0, lvT = layer.get(r.target) ?? 0;
    const isSkip = Math.abs(lvT - lvS) > 1, isBack = lvT < lvS, isRev = edgePairs.has(`${r.target}|${r.source}`) && r.source > r.target;
    let lx, ly;
    if (isSkip || isBack || isRev) {
      const side = (curveSlot++ % 2 === 0) ? 1 : -1, dx = t.cx - s.cx;
      const arcOut = isSkip ? (135 + Math.abs(lvT - lvS) * 40) * (dx >= 0 ? 1 : -1) : 105 * side;
      const sx = s.cx + (arcOut >= 0 ? s.w / 2 : -s.w / 2), sy = s.cy, tx = t.cx + (arcOut >= 0 ? t.w / 2 : -t.w / 2), ty = t.cy;
      const cxF = arcOut >= 0 ? Math.max(sx, tx) + Math.abs(arcOut) * 0.7 : Math.min(sx, tx) - Math.abs(arcOut) * 0.7, cyF = (sy + ty) / 2;
      lRel.appendChild(svgEl("path", { d: `M ${sx} ${sy} Q ${cxF} ${cyF} ${tx} ${ty}`, fill: "none", stroke: pal.stroke, "stroke-width": 1.35, "marker-end": "url(#m-open)" }));
      lx = 0.25 * sx + 0.5 * cxF + 0.25 * tx; ly = 0.25 * sy + 0.5 * cyF + 0.25 * ty - 5;
    } else {
      const p1 = anchor(s.cx, s.cy, s.w, s.h, t.cx, t.cy), p2 = anchor(t.cx, t.cy, t.w, t.h, s.cx, s.cy);
      lRel.appendChild(svgEl("line", { x1: p1.x, y1: p1.y, x2: p2.x, y2: p2.y, stroke: pal.stroke, "stroke-width": 1.35, "marker-end": "url(#m-open)" }));
      lx = (p1.x + p2.x) / 2; ly = (p1.y + p2.y) / 2 - 6;
    }
    const parts = [];
    if (isState) { if (r.event) parts.push(r.event); else if (r.label) parts.push(r.label); if (r.guard) parts.push(`[${r.guard}]`); if (r.action) parts.push(`/ ${r.action}`); }
    else if (r.guard) parts.push(`[${r.guard}]`); else if (r.label) parts.push(r.label);
    if (parts.length) {
      const txtStr = parts.join(" "), tw = measure(txtStr, "550 10.6px Inter, sans-serif") + 10;
      lEl.appendChild(svgEl("rect", { x: lx - tw / 2, y: ly - 10, width: tw, height: 14, rx: 3, fill: pal.lblBg }));
      const tx = svgEl("text", { x: lx, y: ly, "text-anchor": "middle", "font-size": 10.6, fill: pal.accent, "font-weight": 600 }); tx.textContent = txtStr; lEl.appendChild(tx);
    }
  });
  nodes.forEach((n) => {
    const p = pos.get(n.id), g = svgEl("g", { transform: `translate(${p.cx},${p.cy})` });
    if (n.kind === "initial") g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 10, fill: pal.text }));
    else if (n.kind === "final" || n.kind === "flow_final") {
      g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 12, fill: pal.bg, stroke: pal.text, "stroke-width": 1.6 }));
      g.appendChild(svgEl("circle", { cx: 0, cy: 0, r: 7, fill: pal.text }));
    } else if (n.kind === "decision" || n.kind === "choice" || n.kind === "merge") {
      const hw = p.w / 2, hh = p.h / 2;
      g.appendChild(svgEl("polygon", { points: `0,${-hh} ${hw},0 0,${hh} ${-hw},0`, fill: pal.head, stroke: pal.stroke, "stroke-width": 1.3 }));
      const tx = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 10.8, "font-weight": 600, fill: pal.text }); tx.textContent = n.name || ""; g.appendChild(tx);
    } else if (n.kind === "fork" || n.kind === "join") {
      g.appendChild(svgEl("rect", { x: -75, y: -3.5, width: 150, height: 7, rx: 2, fill: pal.text }));
    } else {
      g.appendChild(svgEl("rect", { x: -p.w / 2, y: -p.h / 2, width: p.w, height: p.h, rx: isState ? 8 : 20, fill: pal.head, stroke: pal.stroke, "stroke-width": 1.3 }));
      const tx = svgEl("text", { x: 0, y: 4, "text-anchor": "middle", "font-size": 12, "font-weight": 550, fill: pal.text }); tx.textContent = n.name || n.id; g.appendChild(tx);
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
      <div class="kpi-card"><span>Latence moy.</span><strong>${stats.avg_latency_ms} ms</strong></div>
      <div class="kpi-card"><span>Bascules secours</span><strong>${stats.fallback_count}</strong></div>`;
    $("adminUsersBody").innerHTML = (uData.users || []).map((u) => `
      <tr>
        <td><strong>${esc(u.first_name)} ${esc(u.last_name)}</strong></td>
        <td>${esc(u.email)}</td>
        <td>${esc(u.role)}</td>
        <td>${u.project_count}</td>
        <td>${u.ai_calls_count}</td>
        <td><span class="perm-badge ${u.is_active ? "owner" : "read"}">${u.is_active ? "Actif" : "Désactivé"}</span></td>
        <td>${u.id === state.user.id ? "—" : `<button class="btn btn-sm ${u.is_active ? "btn-danger-ghost" : "btn-ghost"}" data-tu="${esc(u.id)}" data-ac="${u.is_active ? "0" : "1"}" type="button">${u.is_active ? "Désactiver" : "Réactiver"}</button>`}</td>
      </tr>`).join("");
    $("adminUsersBody").querySelectorAll("[data-tu]").forEach((b) => b.addEventListener("click", async () => {
      try { await api(`/api/v1/admin/users/${b.getAttribute("data-tu")}`, "PATCH", { is_active: b.getAttribute("data-ac") === "1" }); toast("Statut mis à jour.", "ok"); await loadAdminData(); }
      catch (err) { toast(err.message, "err"); }
    }));
    const provs = stats.by_provider || [];
    $("adminProvidersBody").innerHTML = provs.length
      ? provs.map((p) => `<tr><td>${esc(p.provider)}</td><td><code>${esc(p.model)}</code></td><td>${p.calls}</td><td>${p.errors}</td><td>${Math.round(p.avg_latency_ms)} ms</td></tr>`).join("")
      : `<tr><td colspan="5" class="drawer-hint">Aucune requête enregistrée.</td></tr>`;
  } catch (err) { toast(err.message, "err"); }
}

// ---------- Boot ----------
async function boot() {
  applyTheme(state.theme);
  try {
    const [health, exData] = await Promise.all([api("/api/v1/health"), api("/api/v1/examples")]);
    state.examples = exData.examples || []; populateExamples();
    $("studioProviderSelect").value = health.available_providers?.includes("gemini") ? "gemini" : "mock";
  } catch (err) { toast(`Serveur inaccessible : ${err.message}`, "err"); }
  if (state.token) {
    try { state.user = await api("/api/v1/auth/me"); await enterApp(); return; }
    catch { localStorage.removeItem(TOKEN_KEY); state.token = null; }
  }
  showView("auth");
}
boot();
