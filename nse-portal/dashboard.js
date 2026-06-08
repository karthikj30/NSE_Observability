/**
 * NSE operations dashboard — live data from /api/keys, /api/infra, exporter traffic.
 */

const API_BASE = "";
const REFRESH_MS = 3000;
const INFRA_REFRESH_MS = 1000;

let allKeys = [];
let infra = {};
let currentPage = 1;
const pageSize = 10;
let searchQuery = "";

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

function renderLatencyChart(keys) {
  const chart = document.getElementById("latency-chart");
  if (!chart) return;
  chart.innerHTML = "";
  const maxLat = Math.max(...keys.map((k) => k.latency_ms || 0), 1);
  keys.forEach((row) => {
    const pct = Math.max(8, ((row.latency_ms || 0) / maxLat) * 100);
    const group = document.createElement("div");
    group.className = "ops-bar-group";
    group.innerHTML = `
      <div class="ops-bar" style="height:${pct}%"></div>
      <div class="ops-bar-label">${row.project}<br>${row.model}<br>${row.latency_ms || 0} ms</div>
    `;
    chart.appendChild(group);
  });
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

function filteredKeys() {
  const q = searchQuery.trim().toLowerCase();
  if (!q) return allKeys;
  return allKeys.filter(
    (k) =>
      (k.team || "").toLowerCase().includes(q) ||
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
      <tr data-key-id="${row.key_id}">
        <td>
          <div class="ops-key-cell">
            <span class="ops-key-mask" data-secret="${secret}">************...</span>
            <button type="button" class="ops-eye" title="Toggle key" aria-label="Show key">&#128065;</button>
          </div>
        </td>
        <td>${row.team}</td>
        <td>${row.project}</td>
        <td>${row.model}</td>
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
        const amount = prompt("Add how many tokens to the limit?", "10000");
        if (amount === null) return;
        await apiPost(`/api/keys/${keyId}/add-tokens`, { amount: parseInt(amount, 10) || 10000 });
      } else if (action === "toggle") {
        await apiPost(`/api/keys/${keyId}/toggle`, {});
      } else if (action === "reset") {
        if (!confirm(`Reset all usage data for ${keyId}?`)) return;
        await apiPost(`/api/keys/${keyId}/reset`, {});
      } else if (action === "delete") {
        if (!confirm(`Delete API key ${keyId}? Run .\\scripts\\init-db.ps1 to restore seed keys.`)) return;
        await apiDelete(`/api/keys/${keyId}`);
      }
      await loadKeys();
      if (typeof window.loadUsagePanels === "function") window.loadUsagePanels();
    } catch (err) {
      alert(err.message || "Action failed");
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
    renderLatencyChart(allKeys);
    renderTable();
  } catch (err) {
    console.error("Failed to load API keys", err);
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

  document.querySelector(".ops-btn--primary")?.addEventListener("click", async () => {
    try {
      const teamsRes = await fetch(`${API_BASE}/api/teams`);
      const teamsData = await teamsRes.json();
      const teams = teamsData.teams || [];
      if (!teams.length) {
        alert("No teams found. Create a team first via POST /api/teams");
        return;
      }
      const teamList = teams.map((t) => `${t.id}: ${t.name}`).join("\n");
      const teamPick = prompt(`Team ID:\n${teamList}`, String(teams[0].id));
      if (teamPick === null) return;
      const teamId = parseInt(teamPick, 10);
      const projRes = await fetch(`${API_BASE}/api/teams/${teamId}`);
      const projData = await projRes.json();
      const projects = projData.projects || [];
      let projectId = projects[0]?.id;
      if (projects.length) {
        const projList = projects.map((p) => `${p.id}: ${p.name}`).join("\n");
        const projPick = prompt(`Project ID:\n${projList}`, String(projects[0].id));
        if (projPick === null) return;
        projectId = parseInt(projPick, 10);
      } else {
        const projName = prompt("New project name for this team?", "Project New");
        if (!projName) return;
        const created = await apiPost("/api/projects", { team_id: teamId, name: projName });
        projectId = created.project?.id;
      }
      const model = prompt("Model?", "tinyllama") || "tinyllama";
      const limit = parseInt(prompt("Token limit?", "1000000") || "1000000", 10);
      const result = await apiPost("/api/keys", {
        team_id: teamId,
        project_id: projectId,
        model,
        token_limit: limit,
      });
      if (result.key?.api_secret) {
        alert(`User created.\nAPI key: ${result.key.api_secret}\nSave this key — it is shown once.`);
      }
      await loadKeys();
    } catch (err) {
      alert(err.message || "Failed to add user");
    }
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
  setInterval(loadInfra, INFRA_REFRESH_MS);
  setInterval(loadKeys, REFRESH_MS);
  setInterval(loadPrompts, REFRESH_MS * 2);
});
