const GRAFANA_ORIGIN = "http://127.0.0.1:3000";

const DASHBOARDS = {
  "llm-phi3-mini": `${GRAFANA_ORIGIN}/d/llm-phi3-mini?orgId=1&refresh=5s&kiosk&theme=light`,
  "llm-tinyllama": `${GRAFANA_ORIGIN}/d/llm-tinyllama?orgId=1&refresh=5s&kiosk&theme=light`,
  "llm-all-models": `${GRAFANA_ORIGIN}/d/llm-all-models?orgId=1&refresh=5s&kiosk&theme=light`,
  "llm-observability-poc": `${GRAFANA_ORIGIN}/d/llm-observability-poc?orgId=1&refresh=5s&kiosk&theme=light`,
};

const frame = document.getElementById("grafana-frame");
const frameStatus = document.getElementById("frame-status");
const tabs = document.querySelectorAll(".nse-tab");
const clock = document.getElementById("clock");

function setActiveTab(tab) {
  tabs.forEach((t) => {
    const active = t === tab;
    t.classList.toggle("is-active", active);
    t.setAttribute("aria-selected", active ? "true" : "false");
  });
}

function hideFrameError() {
  frameStatus.hidden = true;
  frame.classList.remove("nse-dashboard__frame--error");
}

function showFrameError() {
  frameStatus.hidden = false;
  frame.classList.add("nse-dashboard__frame--error");
}

tabs.forEach((tab) => {
  tab.addEventListener("click", () => {
    const uid = tab.dataset.dashboard;
    const url = DASHBOARDS[uid];
    if (!url) return;
    setActiveTab(tab);
    hideFrameError();
    frame.src = url;
  });
});

frame.addEventListener("load", () => {
  hideFrameError();
});

frame.addEventListener("error", () => {
  showFrameError();
});

function tickClock() {
  const now = new Date();
  clock.textContent = now.toLocaleString("en-IN", {
    weekday: "short",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

tickClock();
setInterval(tickClock, 1000);

async function checkStackHealth() {
  const checks = [
    { id: "grafana", url: `${GRAFANA_ORIGIN}/api/health` },
    { id: "prometheus", url: "http://127.0.0.1:9090/-/ready" },
    { id: "exporter", url: "http://127.0.0.1:8000/health" },
  ];
  for (const item of checks) {
    const row = document.querySelector(`[data-service="${item.id}"]`);
    if (!row) continue;
    const dot = row.querySelector(".dot");
    try {
      const res = await fetch(item.url, { mode: "cors" });
      dot.classList.toggle("dot--ok", res.ok);
      dot.classList.toggle("dot--down", !res.ok);
    } catch {
      dot.classList.add("dot--down");
      dot.classList.remove("dot--ok");
    }
  }
}

document.querySelectorAll(".nse-status-list li").forEach((li) => {
  const name = li.textContent.trim().toLowerCase();
  if (name.includes("grafana")) li.dataset.service = "grafana";
  if (name.includes("prometheus")) li.dataset.service = "prometheus";
  if (name.includes("exporter")) li.dataset.service = "exporter";
});

checkStackHealth();
setInterval(checkStackHealth, 15000);
