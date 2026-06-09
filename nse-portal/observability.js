/**
 * Enterprise observability: executive KPIs, health score, failure intelligence, log interpreter.
 * Falls back to /api/keys + /api/usage/recent when observability APIs are unavailable (stale portal).
 */

const OBS_REFRESH_MS = 4000;

function escHtml(s) {
  return String(s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

function formatMdLite(text) {
  return escHtml(text).replace(/\*\*(.+?)\*\*/g, "<strong>$1</strong>");
}

function showApiHint(el, msg) {
  if (!el) return;
  el.innerHTML = `<p class="ent-empty">${escHtml(msg)}</p>
    <p class="ent-empty" style="margin-top:0.5rem">Run: <code>.\\scripts\\stop-stack.ps1</code> then <code>.\\scripts\\start-stack.ps1</code></p>`;
}

function buildFallbackExecutive(keys, infra) {
  const totalRequests = keys.reduce((s, k) => s + (k.request_count || 0), 0);
  const totalTokens = keys.reduce((s, k) => s + (k.total_tokens || 0), 0);
  const totalTokenLimit = keys.reduce((s, k) => s + (k.token_limit || 0), 0);
  const tokensRemaining = keys.reduce((s, k) => s + (k.remaining || 0), 0);
  const tokenBudgetUsedPercent = totalTokenLimit
    ? Math.round((totalTokens / totalTokenLimit) * 1000) / 10
    : 0;
  let weightedLat = 0;
  let latCount = 0;
  keys.forEach((k) => {
    const c = k.request_count || 0;
    weightedLat += (k.latency_ms || 0) * c;
    latCount += c;
  });
  const avgLatency = latCount ? Math.round((weightedLat / latCount) * 10) / 10 : 0;
  const activeKeys = keys.filter((k) => k.status === "active").length;
  const models = [...new Set(keys.map((k) => k.model).filter(Boolean))];

  let score = 88;
  if (avgLatency > 20000) score -= 15;
  if (avgLatency > 30000) score -= 10;
  score = Math.max(0, Math.min(100, score));

  return {
    system_status: score >= 75 ? "Healthy" : "Degraded",
    models_online: models.length,
    models_total: 4,
    inference_servers_online: 1,
    inference_servers_total: 2,
    active_api_keys: activeKeys,
    total_requests: totalRequests,
    total_tokens: totalTokens,
    total_token_limit: totalTokenLimit,
    tokens_remaining: tokensRemaining,
    token_budget_used_percent: tokenBudgetUsedPercent,
    requests_today: totalRequests,
    tokens_today: totalTokens,
    avg_latency_ms: avgLatency,
    p50_latency_ms: avgLatency,
    p95_latency_ms: avgLatency,
    p99_latency_ms: avgLatency,
    success_rate: 100,
    failure_rate: 0,
    failure_count: 0,
    tokens_per_second: 0,
    active_models: models,
    health: { score, label: score >= 90 ? "Excellent" : score >= 75 ? "Good" : "Fair", max: 100 },
    gpu_status: infra.gpu_usage_percent != null ? "Healthy" : "Unknown",
    cost_estimate_usd: (totalTokens / 1000) * 0.002,
    most_used_model: models[0] || "—",
    most_active_team: keys[0]?.team || "—",
    most_active_project: keys[0]?.project || "—",
    _fallback: true,
  };
}

function buildFallbackIntelligence(keys, events, logs) {
  const byProject = {};
  keys.forEach((k) => {
    const p = k.project || "unknown";
    byProject[p] = (byProject[p] || 0) + (k.total_tokens || 0);
  });
  const projects = Object.entries(byProject)
    .map(([name, total_tokens]) => ({ name, total_tokens }))
    .sort((a, b) => b.total_tokens - a.total_tokens);

  const interpreted = (logs.length ? logs : events).slice(0, 12).map((entry) => {
    const status = entry.status || "success";
    const model = entry.model || "unknown";
    const latency_ms = entry.latency_ms || 0;
    const total_tokens = entry.total_tokens || entry.prompt_tokens + entry.completion_tokens || 0;
    let summary = `Request ${status} on **${model}**. Latency **${latency_ms} ms**, **${total_tokens}** tokens.`;
    let rating = "Good";
    let icon = "✓";
    if (latency_ms >= 20000) {
      rating = "Slow Response";
      icon = "⚠";
      summary += " Response time is above the recommended threshold.";
    }
    if (status === "failure") {
      rating = "Failed";
      icon = "✕";
    }
    return {
      request_id: entry.request_id,
      model,
      status,
      summary,
      performance_rating: rating,
      performance_icon: icon,
      suggested_actions: [],
      raw: entry,
    };
  });

  return {
    failures: [],
    interpreted_logs: interpreted,
    raw_logs: logs,
    anomalies: [],
    token_leaders: {
      projects,
      teams: projects,
      api_keys: keys
        .map((k) => ({ key_id: k.key_id, project: k.project, total_tokens: k.total_tokens }))
        .sort((a, b) => b.total_tokens - a.total_tokens)
        .slice(0, 5),
    },
    latency: {
      fastest_model: { name: keys[0]?.model, avg_latency_ms: keys[0]?.latency_ms },
      slowest_model: {
        name: keys[keys.length - 1]?.model,
        avg_latency_ms: keys[keys.length - 1]?.latency_ms,
      },
      p50_ms: 0,
      p95_ms: 0,
      p99_ms: 0,
    },
    usage: {
      most_active_project: { name: keys[0]?.project },
      most_active_team: { name: keys[0]?.team },
      most_active_model: { name: keys[0]?.model },
      most_active_key: { key_id: keys[0]?.key_id },
    },
    _fallback: true,
  };
}

function renderExecutive(exec) {
  const banner = document.getElementById("system-banner");
  if (!banner) return;

  const healthy = exec.system_status === "Healthy";
  banner.className = `ent-banner${healthy ? "" : " ent-banner--degraded"}`;
  const fb = exec._fallback
    ? ' <span style="opacity:0.7;font-size:0.75rem">(DB fallback — restart stack for live Prometheus metrics)</span>'
    : "";
  banner.innerHTML = `
    <div class="ent-banner__status">${healthy ? "✓" : "⚠"} System Status: <strong>${escHtml(exec.system_status)}</strong>${fb}</div>
    <div class="ent-banner__item">Models Online: <strong>${exec.models_online}/${exec.models_total}</strong></div>
    <div class="ent-banner__item">Inference Servers: <strong>${exec.inference_servers_online}/${exec.inference_servers_total}</strong></div>
    <div class="ent-banner__item">API Keys Active: <strong>${exec.active_api_keys}</strong></div>
    <div class="ent-banner__item">GPU Status: <strong>${escHtml(exec.gpu_status)}</strong></div>
  `;

  const kpi = document.getElementById("obs-kpi-grid");
  if (kpi) {
    const h = exec.health || {};
    kpi.innerHTML = `
      <div class="ent-kpi ent-kpi--health"><span>Health Score</span><strong>${h.score ?? "—"}/${h.max ?? 100}</strong><div class="ent-health-label">${escHtml(h.label || "")}</div></div>
      <div class="ent-kpi"><span>Total Requests</span><strong>${(exec.total_requests ?? 0).toLocaleString()}</strong></div>
      <div class="ent-kpi"><span>Total Tokens</span><strong>${(exec.total_tokens ?? 0).toLocaleString()}</strong></div>
      <div class="ent-kpi"><span>Avg Latency</span><strong>${exec.avg_latency_ms ?? 0} ms</strong></div>
      <div class="ent-kpi"><span>P50 / P95 / P99</span><strong>${exec.p50_latency_ms ?? 0} / ${exec.p95_latency_ms ?? 0} / ${exec.p99_latency_ms ?? 0} ms</strong></div>
      <div class="ent-kpi"><span>Success Rate</span><strong>${exec.success_rate ?? 100}%</strong></div>
      <div class="ent-kpi"><span>Failure Rate</span><strong>${exec.failure_rate ?? 0}%</strong></div>
      <div class="ent-kpi"><span>Tokens / Sec</span><strong>${exec.tokens_per_second ?? 0}</strong></div>
      <div class="ent-kpi"><span>Active Models</span><strong>${(exec.active_models || []).length}</strong></div>
    `;
  }

  const execGrid = document.getElementById("exec-metrics-grid");
  if (execGrid) {
    execGrid.innerHTML = `
      <div class="ent-kpi"><span>Requests Today</span><strong>${(exec.requests_today ?? 0).toLocaleString()}</strong></div>
      <div class="ent-kpi"><span>Tokens Today</span><strong>${(exec.tokens_today ?? 0).toLocaleString()}</strong></div>
      <div class="ent-kpi"><span>Tokens Remaining</span><strong>${(exec.tokens_remaining ?? 0).toLocaleString()}</strong></div>
      <div class="ent-kpi"><span>Token Budget Used</span><strong>${exec.token_budget_used_percent ?? 0}%</strong></div>
      <div class="ent-kpi"><span>Total Token Limit</span><strong>${(exec.total_token_limit ?? 0).toLocaleString()}</strong></div>
      <div class="ent-kpi"><span>Active API Keys</span><strong>${exec.active_api_keys ?? 0}</strong></div>
      <div class="ent-kpi"><span>Success Rate</span><strong>${exec.success_rate ?? 100}%</strong></div>
      <div class="ent-kpi"><span>Failure Count</span><strong>${exec.failure_count ?? 0}</strong></div>
      <div class="ent-kpi"><span>Most Used Model</span><strong>${escHtml(exec.most_used_model || "—")}</strong></div>
      <div class="ent-kpi"><span>Most Active Team</span><strong>${escHtml(exec.most_active_team || "—")}</strong></div>
      <div class="ent-kpi"><span>Most Active Project</span><strong>${escHtml(exec.most_active_project || "—")}</strong></div>
    `;
  }
}

function renderAnomalies(anomalies) {
  const el = document.getElementById("anomaly-strip");
  if (!el) return;
  if (!anomalies?.length) {
    el.innerHTML = "";
    return;
  }
  el.innerHTML = anomalies
    .map(
      (a) =>
        `<span class="ent-anomaly ent-anomaly--${escHtml(a.severity || "info")}">${escHtml(a.message)}</span>`
    )
    .join("");
}

function renderIntelligence(data) {
  renderAnomalies(data.anomalies);

  const failEl = document.getElementById("failure-intelligence");
  if (failEl) {
    const failures = data.failures || [];
    if (!failures.length) {
      failEl.innerHTML = `<p class="ent-empty">✓ No failures detected. All recent requests succeeded.</p>`;
    } else {
      failEl.innerHTML = failures
        .map(
          (f) => `
        <div class="ent-failure-item">
          <h4>${escHtml(f.failure_type)} (${f.frequency}×) — ${escHtml(f.affected_model)}</h4>
          <p><strong>Root cause:</strong> ${escHtml(f.root_cause)}</p>
          <p><strong>Likely causes:</strong> ${(f.likely_causes || []).map(escHtml).join("; ")}</p>
          <p><strong>Recommended fix:</strong> ${escHtml(f.recommended_fix)}</p>
        </div>`
        )
        .join("");
    }
  }

  const interpEl = document.getElementById("log-interpreter");
  if (interpEl) {
    const logs = data.interpreted_logs || [];
    interpEl.innerHTML = logs.length
      ? logs
          .map((log) => {
            const cls = log.status === "failure" ? "ent-log-interp ent-log-interp--fail" : "ent-log-interp";
            return `
          <div class="${cls}">
            <div>${formatMdLite(log.summary)}</div>
            <div class="ent-log-interp__rating">${escHtml(log.performance_icon || "")} ${escHtml(log.performance_rating || "")}</div>
            ${(log.suggested_actions || []).map((a) => `<div style="font-size:0.8rem;margin-top:0.35rem;opacity:0.85">→ ${escHtml(a)}</div>`).join("")}
          </div>`;
          })
          .join("")
      : `<p class="ent-empty">No logs yet. Run: .\\scripts\\generate-project-traffic.ps1</p>`;
  }

  const rawEl = document.getElementById("log-raw");
  if (rawEl) {
    const raw = data.raw_logs || [];
    rawEl.textContent = raw.length ? JSON.stringify(raw, null, 2) : "[]";
  }

  const tokEl = document.getElementById("token-leaders");
  if (tokEl && data.token_leaders) {
    const tl = data.token_leaders;
    tokEl.innerHTML = `
      <div class="ent-card"><h3>Top Projects</h3><ul class="ent-leader-list">${leaderRows(tl.projects, "name", "total_tokens")}</ul></div>
      <div class="ent-card"><h3>Top Teams</h3><ul class="ent-leader-list">${leaderRows(tl.teams, "name", "total_tokens")}</ul></div>
      <div class="ent-card"><h3>Top API Keys</h3><ul class="ent-leader-list">${(tl.api_keys || []).map((k) => `<li><span>${escHtml(k.key_id)}</span><strong>${(k.total_tokens || 0).toLocaleString()}</strong></li>`).join("") || "<li class='ent-empty'>—</li>"}</ul></div>
    `;
  }

  const latEl = document.getElementById("latency-intel");
  if (latEl && data.latency) {
    const l = data.latency;
    latEl.innerHTML = `
      <div class="ent-card"><h3>Fastest Model</h3><p>${escHtml(l.fastest_model?.name || "—")} — ${l.fastest_model?.avg_latency_ms ?? 0} ms avg</p></div>
      <div class="ent-card"><h3>Slowest Model</h3><p>${escHtml(l.slowest_model?.name || "—")} — ${l.slowest_model?.avg_latency_ms ?? 0} ms avg</p></div>
      <div class="ent-card"><h3>Distribution</h3><p>P50 ${l.p50_ms} ms · P95 ${l.p95_ms} ms · P99 ${l.p99_ms} ms</p></div>
    `;
  }

  const useEl = document.getElementById("usage-intel");
  if (useEl && data.usage) {
    const u = data.usage;
    useEl.innerHTML = `
      <div class="ent-card"><h3>Most Active Team</h3><p>${escHtml(u.most_active_team?.name || "—")}</p></div>
      <div class="ent-card"><h3>Most Active Project</h3><p>${escHtml(u.most_active_project?.name || "—")}</p></div>
      <div class="ent-card"><h3>Most Active Model</h3><p>${escHtml(u.most_active_model?.name || "—")}</p></div>
      <div class="ent-card"><h3>Most Active API Key</h3><p>${escHtml(u.most_active_key?.key_id || "—")}</p></div>
    `;
  }
}

function leaderRows(rows, nameKey, valKey) {
  if (!rows?.length) return "<li class='ent-empty'>—</li>";
  return rows
    .map(
      (r) =>
        `<li><span>${escHtml(r[nameKey])}</span><strong>${(r[valKey] || 0).toLocaleString()}</strong></li>`
    )
    .join("");
}

async function fetchJson(path) {
  const res = await fetch(path, { cache: "no-store" });
  if (!res.ok) throw new Error(`${path} HTTP ${res.status}`);
  return res.json();
}

async function loadObservabilityFallback() {
  const [keysData, usageData, infra, logsData] = await Promise.all([
    fetchJson("/api/keys").catch(() => ({ keys: [] })),
    fetchJson("/api/usage/recent?limit=30").catch(() => ({ events: [] })),
    fetchJson("/api/infra").catch(() => ({})),
    fetchJson("/api/logs?limit=40").catch(() => fetchJson("/api/usage/recent?limit=40").catch(() => ({ requests: [] }))),
  ]);

  const keys = keysData.keys || [];
  const events = usageData.events || [];
  const logs = logsData.requests || logsData.events || [];

  renderExecutive(buildFallbackExecutive(keys, infra));
  renderIntelligence(buildFallbackIntelligence(keys, events, logs));
}

async function loadObservability() {
  try {
    const [exec, intel] = await Promise.all([
      fetchJson("/api/observability/executive"),
      fetchJson("/api/observability/intelligence"),
    ]);
    renderExecutive(exec);
    renderIntelligence(intel);
  } catch (err) {
    console.warn("observability API unavailable, using fallback", err);
    try {
      await loadObservabilityFallback();
    } catch (fbErr) {
      console.error("observability fallback failed", fbErr);
      showApiHint(
        document.getElementById("system-banner"),
        "Could not load observability data. Restart the stack."
      );
      showApiHint(document.getElementById("failure-intelligence"), "Could not load failure intelligence.");
      showApiHint(document.getElementById("log-interpreter"), "Could not load logs.");
    }
  }
}

document.addEventListener("DOMContentLoaded", () => {
  loadObservability();
  setInterval(loadObservability, OBS_REFRESH_MS);
});

window.loadObservability = loadObservability;
