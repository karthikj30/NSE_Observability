/**
 * NSE operations dashboard — live data from /api/keys, /api/infra, exporter traffic.
 */

const API_BASE = "";
const REFRESH_MS = 3000;
const INFRA_REFRESH_MS = 1000;

let allKeys = [];
let infra = {};
let databaseInfo = {};
let databaseRows = {};
let dbSelectedTable = "usage_events";
let dbSelectedLimit = 200;
let currentPage = 1;
const pageSize = 10;
let searchQuery = "";
let modelChoices = [];

function formatNumber(n) {
  return (Number(n) || 0).toLocaleString("en-IN");
}

function escHtml(value) {
  return String(value ?? "")
    .replaceAll("&", "&amp;")
    .replaceAll("<", "&lt;")
    .replaceAll(">", "&gt;")
    .replaceAll('"', "&quot;")
    .replaceAll("'", "&#039;");
}

function escAttr(value) {
  return escHtml(value);
}

function formatPercent(value) {
  if (value == null || value === "") return "—";
  const n = Number(value);
  if (!Number.isFinite(n)) return "—";
  return Number.isInteger(n) ? String(n) : n.toFixed(1);
}

function gpuDevices() {
  const devices = Array.isArray(infra.gpus) ? infra.gpus : [];
  if (devices.length > 0) return devices;
  if (infra.gpu_usage_percent != null) {
    return [{ index: 0, name: "GPU", usage_percent: infra.gpu_usage_percent }];
  }
  return [];
}

function gpuLabel(gpu) {
  const index = Number.isFinite(Number(gpu.index)) ? Number(gpu.index) + 1 : 1;
  const name = String(gpu.name || "").trim();
  return name && name.toLowerCase() !== "gpu" ? `GPU ${index} (${name})` : `GPU ${index}`;
}

function gpuUsageSummary() {
  const devices = gpuDevices();
  if (!devices.length) return "—";
  return devices
    .map((gpu) => `${gpuLabel(gpu)} ${formatPercent(gpu.usage_percent)}%`)
    .join(" / ");
}

function statusClass(status) {
  return status === "active" ? "ops-status--active" : "ops-status--disabled";
}

function statusLabel(status) {
  return status === "active" ? "Active" : "Disabled";
}

function usagePercent(used, limit) {
  if (!limit) return 0;
  return Math.max(0, Math.min(100, (used / limit) * 100));
}

function renderTokenUsageChart(keys) {
  const chart = document.getElementById("latency-chart");
  if (!chart) return;
  chart.className = "ops-chart ops-chart--tokens";
  if (!keys.length) {
    chart.innerHTML = `<p class="ops-empty">No API keys yet. Add a user to see token usage.</p>`;
    return;
  }

  const rows = [...keys].sort((a, b) => Number(b.token_limit || 0) - Number(a.token_limit || 0));
  chart.innerHTML = `
    <div class="ops-token-legend">
      <span><i class="ops-token-dot ops-token-dot--used"></i>Used</span>
      <span><i class="ops-token-dot ops-token-dot--remaining"></i>Remaining</span>
    </div>
    <div class="ops-token-list">
      ${rows
        .map((row) => {
          const limit = Number(row.token_limit || 0);
          const used = Number(row.tokens_used || row.total_tokens || 0);
          const remaining = Math.max(Number(row.remaining ?? limit - used), 0);
          const usedPct = usagePercent(used, limit);
          return `
            <div class="ops-token-row">
              <div class="ops-token-row__label">
                <strong>${escHtml(row.project || "Project")}</strong>
                <span>${escHtml(row.team || "Team")} / ${escHtml(row.model || "Model")} / ${escHtml(row.user_name || "User")}</span>
              </div>
              <div class="ops-token-row__bar" aria-label="${escAttr(row.project)} token usage">
                <span class="ops-token-row__used" style="width:${usedPct}%"></span>
              </div>
              <div class="ops-token-row__stats">
                <span>Used <strong>${formatNumber(used)}</strong></span>
                <span>Remaining <strong>${formatNumber(remaining)}</strong></span>
                <span>Limit <strong>${formatNumber(limit)}</strong></span>
              </div>
            </div>`;
        })
        .join("")}
    </div>
  `;
}

function renderInfraSummary() {
  const grid = document.getElementById("infra-summary");
  if (!grid) return;
  const src = infra.source || "host";
  const ageSec =
    infra.updated_at != null
      ? Math.max(0, Math.round(Date.now() / 1000 - infra.updated_at))
      : 0;
  const age = ageSec <= 2 ? "live" : `${ageSec}s ago`;
  const gpuCards = gpuDevices().map(
    (gpu) => `
      <div class="ops-meta-card">
        <span>${escHtml(gpuLabel(gpu))} Usage</span>
        <strong>${formatPercent(gpu.usage_percent)}%</strong>
      </div>
    `
  );
  if (!gpuCards.length) {
    gpuCards.push(`
      <div class="ops-meta-card">
        <span>GPU Usage</span>
        <strong>—</strong>
      </div>
    `);
  }
  grid.innerHTML = `
    ${gpuCards.join("")}
    <div class="ops-meta-card"><span>Source</span><strong>${escHtml(src)}</strong></div>
    <div class="ops-meta-card"><span>Sample</span><strong>${escHtml(age)}</strong></div>
  `;
}

function renderDatabaseInfo() {
  const backend = document.getElementById("database-backend");
  const summary = document.getElementById("database-summary");
  if (!backend || !summary) return;

  const tables = databaseInfo.tables || [];
  backend.textContent = databaseInfo.backend
    ? `${databaseInfo.backend} / ${databaseInfo.storage || "database"}`
    : "Loading...";
  const path = databaseInfo.database_file || databaseInfo.database_url || "—";
  summary.innerHTML = `
    <div class="ops-db-path">
      <span>Data Location</span>
      <strong>${escHtml(path)}</strong>
    </div>
    <div class="ops-db-tables">
      ${tables
        .map(
          (table) => `
            <div class="ops-db-table">
              <span>${escHtml(table.name)}</span>
              <strong>${formatNumber(table.rows)} rows</strong>
            </div>`
        )
        .join("")}
    </div>
  `;
}

function dbTableLabel(tableName) {
  const table = (databaseInfo.tables || []).find((item) => item.name === tableName);
  const labels = {
    api_keys: "API Keys / Users",
    teams: "Teams",
    projects: "Projects",
    usage_events: "Usage History",
    request_logs: "Recent Prompts / Request Logs",
  };
  const rowSuffix = table ? ` (${formatNumber(table.rows)})` : "";
  return `${labels[tableName] || tableName}${rowSuffix}`;
}

function syncDbTableOptions() {
  const select = document.getElementById("db-table-select");
  if (!select) return;
  Array.from(select.options).forEach((option) => {
    option.textContent = dbTableLabel(option.value);
  });
  select.value = dbSelectedTable;
}

function formatDbCell(value) {
  if (value == null || value === "") return "—";
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

function renderDatabaseRows() {
  const meta = document.getElementById("db-viewer-meta");
  const head = document.getElementById("db-viewer-head");
  const body = document.getElementById("db-viewer-body");
  if (!meta || !head || !body) return;

  if (!databaseRows.table) {
    meta.textContent = "Select a database table to view stored rows.";
    head.innerHTML = "";
    body.innerHTML = "";
    return;
  }

  const columns = databaseRows.columns || [];
  const rows = databaseRows.rows || [];
  meta.innerHTML = `
    <strong>${escHtml(databaseRows.label || databaseRows.table)}</strong>
    <span>${formatNumber(rows.length)} of ${formatNumber(databaseRows.total_rows || 0)} rows shown</span>
  `;
  head.innerHTML = `<tr>${columns.map((col) => `<th>${escHtml(col)}</th>`).join("")}</tr>`;
  body.innerHTML = rows.length
    ? rows
        .map(
          (row) => `
            <tr>
              ${columns
                .map((col) => {
                  const text = formatDbCell(row[col]);
                  const compact = text.length > 260 ? `${text.slice(0, 260)}...` : text;
                  return `<td title="${escAttr(text)}">${escHtml(compact)}</td>`;
                })
                .join("")}
            </tr>`
        )
        .join("")
    : `<tr><td colspan="${Math.max(columns.length, 1)}">No rows stored yet.</td></tr>`;
}

function filteredKeys() {
  const q = searchQuery.trim().toLowerCase();
  if (!q) return allKeys;
  return allKeys.filter(
    (k) =>
      (k.team || "").toLowerCase().includes(q) ||
      (k.user_name || "").toLowerCase().includes(q) ||
      (k.project || "").toLowerCase().includes(q) ||
      (k.model || "").toLowerCase().includes(q) ||
      (k.key_id || "").toLowerCase().includes(q)
  );
}

async function apiPost(path, body = {}) {
  const res = await fetch(`${API_BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

async function apiDelete(path) {
  const res = await fetch(`${API_BASE}${path}`, { method: "DELETE" });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

async function fetchJson(path) {
  const res = await fetch(`${API_BASE}${path}`, { cache: "no-store" });
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.error || `HTTP ${res.status}`);
  return data;
}

function normalizedName(value) {
  return String(value || "").trim().toLowerCase();
}

function mergeModelChoices(...lists) {
  const seen = new Set();
  const merged = [];
  lists.flat().forEach((model) => {
    const text = String(model || "").trim();
    const key = text.toLowerCase();
    if (!text || seen.has(key)) return;
    seen.add(key);
    merged.push(text);
  });
  return merged.sort((a, b) => a.localeCompare(b));
}

async function loadModelChoices() {
  const observed = allKeys.map((key) => key.model).filter(Boolean);
  try {
    const data = await fetchJson("/api/models");
    modelChoices = mergeModelChoices(data.models || [], observed);
  } catch (err) {
    console.error("models", err);
    modelChoices = mergeModelChoices(observed, ["tinyllama"]);
  }
  if (!modelChoices.length) modelChoices = ["tinyllama"];
  return modelChoices;
}

function showToast(message, tone = "info") {
  const toast = document.getElementById("ops-toast");
  if (!toast) return;
  toast.textContent = message;
  toast.className = `ops-toast ops-toast--${tone === "error" ? "error" : "info"}`;
  toast.hidden = false;
  clearTimeout(showToast.timer);
  showToast.timer = setTimeout(() => {
    toast.hidden = true;
  }, 4500);
}

function modalError(form, message) {
  const error = form?.querySelector(".ops-modal__error");
  if (!error) return;
  error.textContent = message || "";
  error.hidden = !message;
}

function setModalBusy(form, busy) {
  form?.querySelectorAll("button, input, select").forEach((el) => {
    el.disabled = busy;
  });
}

function openModal({ title, body, submitLabel = "OK", cancelLabel = "Cancel", danger = false, onSubmit }) {
  const root = document.getElementById("ops-modal-root");
  if (!root) return Promise.resolve(false);

  return new Promise((resolve) => {
    let resolved = false;
    const finish = (value) => {
      if (resolved) return;
      resolved = true;
      document.removeEventListener("keydown", onKeyDown);
      document.body.classList.remove("ops-modal-open");
      root.hidden = true;
      root.innerHTML = "";
      resolve(value);
    };
    const onKeyDown = (ev) => {
      if (ev.key === "Escape") finish(false);
    };

    root.innerHTML = `
      <div class="ops-modal__backdrop" data-modal-close></div>
      <section class="ops-modal" role="dialog" aria-modal="true" aria-labelledby="ops-modal-title">
        <form class="ops-modal__form">
          <div class="ops-modal__header">
            <h3 id="ops-modal-title">${escHtml(title)}</h3>
            <button type="button" class="ops-modal__close" data-modal-close aria-label="Close">&times;</button>
          </div>
          <div class="ops-modal__body">${body}</div>
          <p class="ops-modal__error" hidden></p>
          <div class="ops-modal__actions">
            <button type="button" class="ops-btn ops-btn--ghost" data-modal-close>${escHtml(cancelLabel)}</button>
            <button type="submit" class="ops-btn ${danger ? "ops-btn--danger" : "ops-btn--primary"}">${escHtml(submitLabel)}</button>
          </div>
        </form>
      </section>
    `;
    root.hidden = false;
    document.body.classList.add("ops-modal-open");
    document.addEventListener("keydown", onKeyDown);

    const form = root.querySelector("form");
    root.querySelectorAll("[data-modal-close]").forEach((el) => {
      el.addEventListener("click", () => finish(false));
    });
    form?.addEventListener("submit", async (ev) => {
      ev.preventDefault();
      modalError(form, "");
      if (!onSubmit) {
        finish(true);
        return;
      }
      const formData = new FormData(form);
      setModalBusy(form, true);
      try {
        const result = await onSubmit(formData, form);
        finish(result ?? true);
      } catch (err) {
        modalError(form, err.message || "Action failed");
      } finally {
        setModalBusy(form, false);
      }
    });

    const firstField = root.querySelector("input, select, button[type='submit']");
    firstField?.focus();
  });
}

function confirmAction(title, message, confirmLabel, danger = false) {
  return openModal({
    title,
    body: `<p class="ops-modal__message">${escHtml(message)}</p>`,
    submitLabel: confirmLabel,
    danger,
  });
}

function showApiKeyModal(key) {
  const secret = key.api_secret || key.secret_preview || "";
  if (!secret) {
    showToast("User created.");
    return Promise.resolve(true);
  }
  return openModal({
    title: "User Created",
    body: `
      <p class="ops-modal__message">API key for ${escHtml(key.user_name || key.project || key.key_id || "new user")}</p>
      <div class="ops-secret">${escHtml(secret)}</div>
    `,
    submitLabel: "Done",
    cancelLabel: "Close",
  });
}

async function openAddTokensModal(keyId) {
  const row = allKeys.find((key) => key.key_id === keyId) || {};
  const result = await openModal({
    title: "Add Tokens",
    body: `
      <div class="ops-form-grid">
        <label class="ops-field">
          <span>API Key</span>
          <input type="text" value="${escAttr(keyId)}" readonly />
        </label>
        <label class="ops-field">
          <span>Current Limit</span>
          <input type="text" value="${escAttr(formatNumber(row.token_limit))}" readonly />
        </label>
        <label class="ops-field ops-field--full">
          <span>Tokens To Add</span>
          <input name="amount" type="number" min="1" step="1" value="10000" required />
        </label>
      </div>
    `,
    submitLabel: "Add Tokens",
    onSubmit: async (data) => {
      const amount = Number(data.get("amount"));
      if (!Number.isFinite(amount) || amount <= 0) {
        throw new Error("Enter a token amount greater than zero.");
      }
      await apiPost(`/api/keys/${keyId}/add-tokens`, { amount: Math.round(amount) });
      return Math.round(amount);
    },
  });
  if (result) showToast(`Added ${formatNumber(result)} tokens.`);
}

async function openAddUserModal() {
  const [teamsData, projectsData, models] = await Promise.all([
    fetchJson("/api/teams"),
    fetchJson("/api/projects"),
    loadModelChoices(),
  ]);
  const teams = teamsData.teams || [];
  const projects = projectsData.projects || [];
  const modelOptions = models
    .map((model) => `<option value="${escAttr(model)}">${escHtml(model)}</option>`)
    .join("");

  const key = await openModal({
    title: "Add User",
    body: `
      <div class="ops-form-grid">
        <label class="ops-field">
          <span>User</span>
          <input name="user_name" type="text" required autocomplete="off" />
        </label>
        <label class="ops-field">
          <span>Project</span>
          <input name="project_name" type="text" required autocomplete="off" />
        </label>
        <label class="ops-field">
          <span>Team Name</span>
          <input name="team_name" type="text" required autocomplete="off" />
        </label>
        <label class="ops-field">
          <span>Model</span>
          <select name="model" required>${modelOptions}</select>
        </label>
        <label class="ops-field">
          <span>Token Limit</span>
          <input name="token_limit" type="number" min="1" step="1" value="1000000" required />
        </label>
      </div>
    `,
    submitLabel: "Create User",
    onSubmit: async (data) => {
      const userName = String(data.get("user_name") || "").trim();
      const teamName = String(data.get("team_name") || "").trim();
      const projectName = String(data.get("project_name") || "").trim();
      const model = String(data.get("model") || "").trim();
      const tokenLimit = Number(data.get("token_limit"));
      if (!userName) throw new Error("Enter a user name.");
      if (!teamName) throw new Error("Enter a team name.");
      if (!projectName) throw new Error("Enter a project name.");
      if (!model) throw new Error("Select a model.");
      if (!Number.isFinite(tokenLimit) || tokenLimit <= 0) {
        throw new Error("Enter a token limit greater than zero.");
      }

      let team = teams.find((item) => normalizedName(item.name) === normalizedName(teamName));
      if (!team) {
        const createdTeam = await apiPost("/api/teams", { name: teamName });
        team = createdTeam.team;
      }
      if (!team?.id) throw new Error("Could not create or find the team.");

      const teamProjects = projects.filter((project) => Number(project.team_id) === Number(team.id));
      let project = teamProjects.find(
        (item) => normalizedName(item.name) === normalizedName(projectName)
      );
      if (!project) {
        const createdProject = await apiPost("/api/projects", {
          team_id: Number(team.id),
          name: projectName,
        });
        project = createdProject.project;
      }
      if (!project?.id) throw new Error("Could not create or find the project.");

      const result = await apiPost("/api/keys", {
        team_id: Number(team.id),
        project_id: Number(project.id),
        user_name: userName,
        model,
        token_limit: Math.round(tokenLimit),
      });
      if (!result.key) throw new Error("Could not create the API key.");
      await loadKeys();
      if (typeof window.loadUsagePanels === "function") window.loadUsagePanels();
      return result.key;
    },
  });

  if (key) await showApiKeyModal(key);
}

function renderTable() {
  const tbody = document.getElementById("keys-tbody");
  const pageInfo = document.getElementById("page-info");
  if (!tbody) return;

  const rows = filteredKeys();
  const totalPages = Math.max(1, Math.ceil(rows.length / pageSize));
  if (currentPage > totalPages) currentPage = totalPages;
  const start = (currentPage - 1) * pageSize;
  const pageRows = rows.slice(start, start + pageSize);

  const gpu = escHtml(gpuUsageSummary());

  tbody.innerHTML = pageRows
    .map((row) => {
      const enableLabel = row.status === "active" ? "Disable" : "Enable";
      const enableClass = row.status === "active" ? "ops-act--red" : "ops-act--green";
      const secret = row.api_secret || row.secret_preview || "";
      return `
      <tr data-key-id="${escAttr(row.key_id)}">
        <td>
          <div class="ops-key-cell">
            <span class="ops-key-mask" data-secret="${escAttr(secret)}">************...</span>
            <button type="button" class="ops-eye" title="Toggle key" aria-label="Show key">&#128065;</button>
          </div>
        </td>
        <td>${escHtml(row.user_name || row.project)}</td>
        <td>${escHtml(row.team)}</td>
        <td>${escHtml(row.project)}</td>
        <td>${escHtml(row.model)}</td>
        <td>${formatNumber(row.token_limit)}</td>
        <td>${formatNumber(row.tokens_used)}</td>
        <td>${formatNumber(row.remaining)}</td>
        <td class="${statusClass(row.status)}">${statusLabel(row.status)}</td>
        <td>${formatNumber(row.prompt_tokens)}</td>
        <td>${formatNumber(row.completion_tokens)}</td>
        <td>${formatNumber(row.total_tokens)}</td>
        <td>${formatNumber(row.request_count)}</td>
        <td>${row.latency_ms} ms</td>
        <td>${gpu}</td>
        <td>
          <div class="ops-actions">
            <button type="button" class="ops-act ops-act--blue" data-action="add-tokens">+ Tokens</button>
            <button type="button" class="ops-act ${enableClass}" data-action="toggle">${enableLabel}</button>
            <button type="button" class="ops-act ops-act--amber" data-action="reset">Reset Data</button>
            <button type="button" class="ops-act ops-act--red" data-action="delete">Delete</button>
          </div>
        </td>
      </tr>`;
    })
    .join("");

  if (pageInfo) {
    pageInfo.textContent = `Page ${currentPage} of ${totalPages}`;
  }
}

function setupTableActions() {
  const tbody = document.getElementById("keys-tbody");
  if (!tbody) return;

  tbody.addEventListener("click", async (ev) => {
    const eye = ev.target.closest(".ops-eye");
    if (eye) {
      const mask = eye.parentElement.querySelector(".ops-key-mask");
      const secret = mask.dataset.secret || "";
      mask.textContent = mask.textContent.includes("***") ? secret : "************...";
      return;
    }

    const btn = ev.target.closest("[data-action]");
    if (!btn) return;
    const row = btn.closest("tr");
    const keyId = row?.dataset.keyId;
    if (!keyId) return;

    const action = btn.dataset.action;
    btn.disabled = true;
    try {
      if (action === "add-tokens") {
        await openAddTokensModal(keyId);
      } else if (action === "toggle") {
        await apiPost(`/api/keys/${keyId}/toggle`, {});
      } else if (action === "reset") {
        const confirmed = await confirmAction(
          "Reset Usage",
          `Reset all usage data for ${keyId}?`,
          "Reset Data",
          true
        );
        if (!confirmed) return;
        await apiPost(`/api/keys/${keyId}/reset`, {});
      } else if (action === "delete") {
        const confirmed = await confirmAction(
          "Delete API Key",
          `Delete API key ${keyId}?`,
          "Delete",
          true
        );
        if (!confirmed) return;
        await apiDelete(`/api/keys/${keyId}`);
      }
      await loadKeys();
      if (typeof window.loadUsagePanels === "function") window.loadUsagePanels();
    } catch (err) {
      showToast(err.message || "Action failed", "error");
    } finally {
      btn.disabled = false;
    }
  });
}

async function loadInfra() {
  try {
    const res = await fetch(`${API_BASE}/api/infra`, { cache: "no-store" });
    if (!res.ok) return;
    infra = await res.json();
    renderInfraSummary();
    renderTable();
  } catch (err) {
    console.error("infra", err);
  }
}

async function loadKeys() {
  try {
    const res = await fetch(`${API_BASE}/api/keys`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.json();
    allKeys = data.keys || [];
    renderTokenUsageChart(allKeys);
    renderTable();
  } catch (err) {
    console.error("Failed to load API keys", err);
  }
}

async function loadDatabaseInfo() {
  try {
    databaseInfo = await fetchJson("/api/database");
    renderDatabaseInfo();
    syncDbTableOptions();
  } catch (err) {
    console.error("database", err);
  }
}

async function loadDatabaseRows() {
  const meta = document.getElementById("db-viewer-meta");
  if (meta) meta.textContent = "Loading database rows...";
  try {
    const params = new URLSearchParams({
      table: dbSelectedTable,
      limit: String(dbSelectedLimit),
    });
    databaseRows = await fetchJson(`/api/database/table?${params.toString()}`);
    renderDatabaseRows();
  } catch (err) {
    console.error("database rows", err);
    if (meta) meta.textContent = err.message || "Could not load database rows.";
  }
}

function setupTabs() {
  const tabs = document.querySelectorAll(".ops-tab");
  const panels = document.querySelectorAll(".ops-panel");
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const id = tab.dataset.panel;
      tabs.forEach((t) => t.classList.toggle("is-active", t === tab));
      panels.forEach((p) => {
        const active = p.id === id;
        p.classList.toggle("is-active", active);
        p.hidden = !active;
      });
      if (id === "panel-models" && typeof window.loadGrafanaFrame === "function") {
        window.loadGrafanaFrame();
      }
      if (id === "panel-prompts") loadPrompts();
      if (id === "panel-database") loadDatabaseRows();
    });
  });
}

function setupToolbar() {
  const search = document.getElementById("user-search");
  if (search) {
    search.addEventListener("input", () => {
      searchQuery = search.value;
      currentPage = 1;
      renderTable();
    });
  }
  document.getElementById("page-prev")?.addEventListener("click", () => {
    if (currentPage > 1) {
      currentPage -= 1;
      renderTable();
    }
  });
  document.getElementById("page-next")?.addEventListener("click", () => {
    const totalPages = Math.max(1, Math.ceil(filteredKeys().length / pageSize));
    if (currentPage < totalPages) {
      currentPage += 1;
      renderTable();
    }
  });

  document.getElementById("add-user-btn")?.addEventListener("click", async () => {
    try {
      await openAddUserModal();
    } catch (err) {
      showToast(err.message || "Failed to add user", "error");
    }
  });

  document.getElementById("db-table-select")?.addEventListener("change", (ev) => {
    dbSelectedTable = ev.target.value;
    loadDatabaseRows();
  });

  document.getElementById("db-limit-select")?.addEventListener("change", (ev) => {
    dbSelectedLimit = Number(ev.target.value) || 200;
    loadDatabaseRows();
  });

  document.getElementById("db-refresh")?.addEventListener("click", () => {
    loadDatabaseInfo();
    loadDatabaseRows();
  });
}

async function loadPrompts() {
  const tbody = document.getElementById("prompts-tbody");
  if (!tbody) return;
  try {
    const res = await fetch(`${API_BASE}/api/logs?limit=25`);
    if (!res.ok) return;
    const data = await res.json();
    const rows = data.requests || [];
    tbody.innerHTML = rows
      .map((r) => {
        const promptText = r.prompt_preview || r.prompt || r.prompt_hash || "—";
        return `
        <tr>
          <td>${escHtml(r.timestamp || r.created_at || "")}</td>
          <td>${escHtml(r.project_name || r.project || "")}</td>
          <td>${escHtml(r.model || "")}</td>
          <td class="${r.status === "success" ? "ops-status--active" : "ops-status--disabled"}">${escHtml(r.status || "")}</td>
          <td title="${escHtml(r.prompt || promptText)}">${escHtml(promptText)}</td>
          <td>${formatNumber(r.total_tokens)}</td>
          <td>${r.latency_ms || 0} ms</td>
        </tr>`;
      })
      .join("");
  } catch (err) {
    console.error("prompts", err);
  }
}

document.addEventListener("DOMContentLoaded", () => {
  setupTabs();
  setupToolbar();
  setupTableActions();
  loadInfra();
  loadKeys();
  loadDatabaseInfo();
  loadDatabaseRows();
  setInterval(loadInfra, INFRA_REFRESH_MS);
  setInterval(loadKeys, REFRESH_MS);
  setInterval(loadDatabaseInfo, REFRESH_MS * 5);
  setInterval(loadPrompts, REFRESH_MS * 2);
});
