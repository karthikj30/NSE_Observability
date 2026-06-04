const clock = document.getElementById("clock");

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

async function loadUsagePanels() {
  try {
    const [recentRes, aggRes] = await Promise.all([
      fetch("/api/usage/recent?limit=15"),
      fetch("/api/usage/aggregate?group_by=project"),
    ]);
    if (recentRes.ok) {
      const data = await recentRes.json();
      const tbody = document.getElementById("usage-tbody");
      if (tbody) {
        tbody.innerHTML = (data.events || [])
          .map(
            (e) => `
          <tr>
            <td>${e.created_at || ""}</td>
            <td>${e.key_id || ""}</td>
            <td>${e.team_name || ""}</td>
            <td>${e.project_name || ""}</td>
            <td>${e.model || ""}</td>
            <td>${Number(e.prompt_tokens || 0).toLocaleString("en-IN")}</td>
            <td>${Number(e.completion_tokens || 0).toLocaleString("en-IN")}</td>
            <td>${Number(e.total_tokens || 0).toLocaleString("en-IN")}</td>
            <td>${e.latency_ms || 0} ms</td>
          </tr>`
          )
          .join("");
      }
    }
    if (aggRes.ok) {
      const data = await aggRes.json();
      const tbody = document.getElementById("top-tbody");
      if (tbody) {
        tbody.innerHTML = (data.rows || [])
          .map(
            (r) => `
          <tr>
            <td>${r.name || ""}</td>
            <td>—</td>
            <td>${Number(r.total_tokens || 0).toLocaleString("en-IN")}</td>
            <td>${Number(r.request_count || 0).toLocaleString("en-IN")}</td>
            <td>${Math.round(r.avg_latency_ms || 0)} ms</td>
          </tr>`
          )
          .join("");
      }
    }
  } catch {
    /* optional panels */
  }
}

async function checkStackHealth() {
  const checks = [
    { id: "grafana", url: "http://127.0.0.1:3000/api/health" },
    { id: "prometheus", url: "http://127.0.0.1:9090/-/ready" },
    { id: "exporter", url: "http://127.0.0.1:8000/health" },
    { id: "portal", url: "/api/health" },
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

loadUsagePanels();
setInterval(loadUsagePanels, 15000);
checkStackHealth();
setInterval(checkStackHealth, 15000);
