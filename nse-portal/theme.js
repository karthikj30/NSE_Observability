/** Theme toggle + Grafana embed via portal proxy (/grafana). */

const THEME_KEY = "nse-portal-theme";
// Direct Grafana URL (anonymous + allow_embedding). Portal /grafana proxy is fallback only.
const GRAFANA_DASH =
  "http://127.0.0.1:3000/d/llm-all-models?orgId=1&refresh=5s&kiosk=tv";
const GRAFANA_DASH_PROXY =
  "/grafana/d/llm-all-models?orgId=1&refresh=5s&kiosk=tv";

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
    if (hint) {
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
}

applyTheme(getTheme());
document.addEventListener("DOMContentLoaded", initTheme);
window.loadGrafanaFrame = loadGrafanaFrame;
window.applyTheme = applyTheme;
