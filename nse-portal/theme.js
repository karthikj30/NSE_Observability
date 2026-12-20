/** Theme toggle + Grafana embed via portal proxy (/grafana). */

const THEME_KEY = "nse-portal-theme";
// Direct Grafana URL (anonymous + allow_embedding). Portal /grafana proxy is fallback only.
const GRAFANA_DASH =
  "http://127.0.0.1:3000/d/llm-all-models?orgId=1&refresh=5s&kiosk=tv";
const GRAFANA_DASH_PROXY =
  "/grafana/d/llm-all-models?orgId=1&refresh=5s&kiosk=tv";
// On a hosted demo (e.g. Vercel) only the portal runs: Prometheus and Grafana
// live in the full stack, so links to them are swapped for in-app views.
const IS_LOCAL = /^(localhost|127\.0\.0\.1|\[::1\])$/.test(location.hostname);

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);

/** Hosted demo: per-model numbers straight from the portal database, in place of the Grafana embed. */
async function renderHostedModelMetrics(status) {
  status.innerHTML = "<em>Loading per-model metrics…</em>";
  try {
    const res = await fetch("/api/usage/aggregate?group_by=model", { cache: "no-store" });
    const rows = (await res.json()).rows || [];
    const body = rows.length
      ? rows
          .map(
            (r) => `<tr><td>${esc(r.name)}</td><td>${Number(r.request_count || 0).toLocaleString()}</td>
              <td>${Number(r.prompt_tokens || 0).toLocaleString()}</td><td>${Number(r.completion_tokens || 0).toLocaleString()}</td>
              <td>${Number(r.total_tokens || 0).toLocaleString()}</td><td>${Number(r.avg_latency_ms || 0).toFixed(1)} ms</td></tr>`
          )
          .join("")
      : '<tr><td colspan="6">No usage recorded yet.</td></tr>';
    status.innerHTML = `
      <p style="margin:0 0 .75rem"><strong>Per-model metrics.</strong> In the full stack these come from
      Prometheus and a Grafana dashboard. This hosted demo runs only the portal, so the same numbers
      are read from its database. Raw Prometheus metrics: <a href="/metrics" target="_blank" rel="noopener">/metrics</a>.</p>
      <div class="ops-table-wrap"><table class="ops-table">
        <thead><tr><th>Model</th><th>Requests</th><th>Prompt tokens</th><th>Completion tokens</th><th>Total tokens</th><th>Avg latency</th></tr></thead>
        <tbody>${body}</tbody></table></div>`;
  } catch {
    status.innerHTML = "<strong>Could not load model metrics.</strong> Try the Models tab again.";
  }
}

function openModelsTab() {
  const tab = document.querySelector('.ops-tab[data-panel="panel-models"]');
  if (!tab) return;
  tab.click();
  tab.scrollIntoView({ behavior: "smooth", block: "start" });
}

function adaptNavForHostedDemo() {
  if (IS_LOCAL) return;
  const heading = document.querySelector("#panel-models h2");
  if (heading) heading.textContent = "Model Metrics";
  document.querySelectorAll(".nse-nav__link").forEach((a) => {
    const href = a.getAttribute("href") || "";
    if (href.includes("localhost:9090")) {
      a.href = "/metrics";
      a.title = "Prometheus metrics exported by this portal (the Prometheus server runs in the full stack)";
    } else if (href.startsWith("/grafana")) {
      a.href = "#models";
      a.removeAttribute("target");
      a.title = "Per-model metrics (Grafana runs in the full stack)";
      a.addEventListener("click", (e) => {
        e.preventDefault();
        openModelsTab();
      });
    }
  });
}

function getTheme() {
  const stored = localStorage.getItem(THEME_KEY);
  if (stored === "light" || stored === "dark") return stored;
  return "dark";
}

function grafanaUrl(theme) {
  const base = frameUsesProxy() ? GRAFANA_DASH_PROXY : GRAFANA_DASH;
  return `${base}&theme=${theme === "light" ? "light" : "dark"}`;
}

function frameUsesProxy() {
  const frame = document.getElementById("grafana-frame");
  return frame?.src?.startsWith("/grafana") ?? false;
}

function applyTheme(theme) {
  const isLight = theme === "light";
  document.documentElement.setAttribute("data-theme", theme);
  document.documentElement.style.colorScheme = isLight ? "light" : "dark";
  localStorage.setItem(THEME_KEY, theme);

  const switchEl = document.getElementById("theme-switch");
  if (switchEl) {
    switchEl.setAttribute("aria-checked", isLight ? "true" : "false");
    switchEl.setAttribute(
      "aria-label",
      isLight ? "Switch to dark mode" : "Switch to light mode"
    );
    const label = switchEl.querySelector(".nse-theme-switch__label");
    if (label) label.textContent = isLight ? "Light" : "Dark";
    const thumb = switchEl.querySelector(".nse-theme-switch__thumb");
    if (thumb) thumb.textContent = isLight ? "☀" : "☾";
  }

  const frame = document.getElementById("grafana-frame");
  if (frame && frame.dataset.loaded === "true") {
    frame.src = grafanaUrl(theme);
  }
}

async function checkGrafanaHealth() {
  try {
    const res = await fetch("/api/grafana/health", { cache: "no-store" });
    const data = await res.json();
    return Boolean(data.up && data.embed_ready);
  } catch {
    return false;
  }
}

function showGrafanaOffline(status, frame, hint) {
  if (status) {
    status.classList.add("is-visible");
    if (!IS_LOCAL) {
      renderHostedModelMetrics(status);
    } else if (hint) {
      status.innerHTML = hint;
    }
  }
  frame?.classList.add("is-hidden");
  if (frame) frame.removeAttribute("src");
}

async function loadGrafanaFrame() {
  const frame = document.getElementById("grafana-frame");
  const status = document.getElementById("grafana-offline");
  if (!frame) return;

  const health = await fetch("/api/grafana/health", { cache: "no-store" })
    .then((r) => r.json())
    .catch(() => ({ up: false, embed_ready: false }));

  if (!health.up) {
    showGrafanaOffline(status, frame);
    frame.dataset.loaded = "";
    return;
  }

  const base = health.embed_ready ? GRAFANA_DASH : GRAFANA_DASH_PROXY;
  const url = `${base}&theme=${getTheme() === "light" ? "light" : "dark"}`;

  if (status) status.classList.remove("is-visible");
  frame.classList.remove("is-hidden");
  frame.dataset.loaded = "true";
  if (frame.src !== url) {
    frame.removeAttribute("src");
    frame.src = url;
  }

  frame.onerror = () => showGrafanaOffline(status, frame);
}

function initTheme() {
  applyTheme(getTheme());

  const switchEl = document.getElementById("theme-switch");
  const toggle = () => applyTheme(getTheme() === "dark" ? "light" : "dark");
  switchEl?.addEventListener("click", toggle);
  switchEl?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" || e.key === " ") {
      e.preventDefault();
      toggle();
    }
  });

  document.querySelectorAll(".ops-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      if (tab.dataset.panel === "panel-models") {
        loadGrafanaFrame();
      }
    });
  });

  if (document.getElementById("panel-models")?.classList.contains("is-active")) {
    loadGrafanaFrame();
  }

  adaptNavForHostedDemo();
  if (location.hash === "#models") setTimeout(openModelsTab, 300);
}

applyTheme(getTheme());
document.addEventListener("DOMContentLoaded", initTheme);
window.loadGrafanaFrame = loadGrafanaFrame;
window.applyTheme = applyTheme;
