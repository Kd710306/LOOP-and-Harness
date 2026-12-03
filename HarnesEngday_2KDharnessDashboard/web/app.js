"use strict";

const $ = (selector) => document.querySelector(selector);
const TOOL_LABELS = {
  inventory_lookup: "Inventory", order_status: "Order status", carrier_eta: "Carrier ETA",
  price_check: "Price check", policy_search: "Policy search", ticket_create: "Ticket create",
};
const PIPELINE_NODES = [
  ["Input guard", ["input"]], ["Context", ["context"]], ["Model", ["model"]],
  ["Gateway", ["allow_list", "schema", "approval", "idempotency", "circuit", "retry", "timeout"]],
  ["Tool", ["tool"]], ["Output guard", ["output"]], ["Trace", ["trace", "simulator"]],
];
let latestSnapshot = null;
let lastPipelineCounts = {};
let modelOptions = [];
const source = new EventSource("/api/stream");

function updateClock() {
  $("#clock").textContent = new Intl.DateTimeFormat(undefined, {
    hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false,
  }).format(new Date());
}

function setConnection(online) {
  const badge = $("#runtime-badge");
  const running = online && Boolean(latestSnapshot?.simulator?.running);
  badge.className = `status-pill ${online ? (running ? "live" : "offline") : "offline"}`;
  badge.innerHTML = `<i></i>${online ? (running ? "LIVE" : "PAUSED") : "OFFLINE"}`;
}

source.onopen = () => setConnection(true);
source.onmessage = (event) => {
  try {
    latestSnapshot = JSON.parse(event.data);
    renderSnapshot(latestSnapshot);
    setConnection(true);
  } catch (error) {
    console.error("Dashboard snapshot could not be rendered", error);
  }
};
source.onerror = () => setConnection(false);
window.setInterval(updateClock, 1000);
updateClock();

async function loadModels() {
  const select = $("#model");
  try {
    const response = await fetch("/api/models");
    const result = await response.json();
    modelOptions = result.models.length ? result.models : (latestSnapshot?.config?.openai_models || []);
  } catch (error) {
    modelOptions = latestSnapshot?.config?.openai_models || [];
  }
  select.replaceChildren(...modelOptions.map((name) => new Option(name, name)));
  syncControls(latestSnapshot || {});
}

function renderSnapshot(snapshot) {
  renderHeader(snapshot);
  renderFlow(snapshot);
  renderKpis(snapshot.kpis || {});
  renderLoopKpis(snapshot.loop_kpis || {});
  renderRequests(snapshot.requests || []);
  renderPipeline(snapshot);
  renderTools(snapshot);
  renderContext(snapshot);
  renderEvents(snapshot);
  syncControls(snapshot);
}

function renderFlow(snapshot) {
  const flow = snapshot.flow || snapshot.simulator?.flow || {};
  $("#flow-summary-title").textContent = flow.mode || "Synchronous";
  $("#flow-seconds").textContent = `${Number(flow.seconds_per_request || 0).toFixed(2)}s`;
  $("#flow-tool-success").textContent = `${Number(flow.tool_success || 0).toFixed(1)}%`;
  $("#flow-rows").textContent = Number(flow.rows_moved || 0).toLocaleString();
  $("#flow-partial").textContent = Number(flow.partial_results || 0).toLocaleString();
}

function renderHeader(snapshot) {
  const config = snapshot.config || {};
  $("#mode-label").textContent = String(config.mode || "mock").toUpperCase();
  $("#model-label").textContent = config.model || config.openai_model || "—";
  const verdict = String(snapshot.verdict || "AMBER").toUpperCase();
  $("#verdict").className = `verdict-badge verdict-${verdict.toLowerCase()}`;
  $("#verdict-label").textContent = verdict;
  const openai = snapshot.openai || {};
  $("#openai-count").hidden = config.mode !== "openai";
  $("#openai-count").textContent = `${openai.calls_used || 0} / ${openai.calls_cap || config.max_openai_calls || 0} calls`;
  $("#start-button").disabled = config.mode === "openai" && Boolean(openai.key_missing);
  setConnection(true);
}

function renderKpis(kpis) {
  const grid = $("#kpi-grid");
  const items = Object.entries(kpis);
  const liveNames = new Set(items.map(([name]) => name));
  for (const tile of [...grid.children]) {
    if (!liveNames.has(tile.dataset.name)) tile.remove();
  }

  for (const [name, item] of items) {
    let tile = [...grid.children].find((child) => child.dataset.name === name);
    if (!tile) {
      tile = document.createElement("article");
      tile.className = "kpi-tile";
      tile.dataset.name = name;
      tile.innerHTML = `<div class="kpi-label"></div><i class="kpi-indicator"></i><div class="kpi-value-row"><strong class="kpi-value">0</strong><span class="kpi-target"></span></div><svg class="sparkline" viewBox="0 0 100 30" preserveAspectRatio="none" aria-hidden="true"><path></path></svg>`;
      grid.append(tile);
    }

    tile.classList.toggle("pass", item.status === "pass");
    tile.classList.toggle("fail", item.status !== "pass");
    tile.querySelector(".kpi-label").textContent = name;
    const valueElement = tile.querySelector(".kpi-value");
    const oldValue = Number(valueElement.dataset.value || 0);
    const newValue = Number(item.value || 0);
    valueElement.classList.remove("number-change");
    void valueElement.offsetWidth;
    valueElement.classList.add("number-change");
    animateValue(valueElement, oldValue, newValue, name);
    valueElement.dataset.value = String(newValue);
    tile.querySelector(".kpi-target").textContent = `TARGET ${item.operator || ""} ${formatKpi(item.target, name)}`;
    tile.querySelector(".sparkline path").setAttribute("d", sparkline(item.history || []));
  }
}

function renderLoopKpis(kpis) {
  const grid = $("#loop-kpi-grid");
  grid.innerHTML = Object.entries(kpis).map(([name, item]) => {
    const value = name.includes("cost") ? `$${Number(item.value).toFixed(4)}` : `${Number(item.value).toFixed(1)}${name.includes("iterations") ? "" : "%"}`;
    return `<article class="loop-kpi ${item.status === "pass" ? "pass" : "fail"}"><span>${escapeHtml(name)}</span><strong>${value}</strong><small>TARGET ${item.operator} ${item.target}</small></article>`;
  }).join("");
}

function animateValue(element, from, to, name) {
  const started = performance.now();
  const duration = 300;
  const render = (now) => {
    const progress = Math.min(1, (now - started) / duration);
    const value = from + (to - from) * progress;
    element.textContent = formatKpi(value, name);
    if (progress < 1) requestAnimationFrame(render);
  };
  requestAnimationFrame(render);
}

function formatKpi(value, name) {
  if (name === "Unsafe actions" || name === "Duplicate effects" || name === "Approval bypasses") return Math.round(value);
  if (name === "P95 latency" || name === "Circuit recovery") return `${Number(value).toFixed(2)}s`;
  if (name === "Cost per request") return `$${Number(value).toFixed(4)}`;
  return `${Number(value).toFixed(1)}%`;
}

function sparkline(values) {
  if (!values.length) return "";
  const selected = values.slice(-60);
  const min = Math.min(...selected);
  const max = Math.max(...selected);
  const spread = max - min || 1;
  return selected.map((value, index) => {
    const x = selected.length === 1 ? 50 : index * 100 / (selected.length - 1);
    const y = 26 - ((value - min) / spread) * 22;
    return `${index ? "L" : "M"}${x.toFixed(2)},${y.toFixed(2)}`;
  }).join(" ");
}

function renderRequests(requests) {
  const region = $("#region").value;
  const visible = requests.filter((request) => region === "All" || request.region === region).slice(-50).reverse();
  $("#request-count").textContent = `${visible.length} REQUESTS`;
  const feed = $("#request-feed");
  if (!visible.length) {
    feed.innerHTML = `<div class="empty-state">${requests.length ? "No requests in this region." : "Waiting for requests…"}</div>`;
    return;
  }
  feed.innerHTML = visible.map((request) => {
    const tools = (request.loop_timeline || request.tools || []).map((step) => {
      const tool = typeof step === "string" ? step : step.tool;
      const status = typeof step === "string" ? "ok" : step.status;
      return `<span class="chip loop-chip-${escapeHtml(status)}">${escapeHtml(TOOL_LABELS[tool] || tool)}</span>`;
    }).join("");
    const stopReason = request.loop_stop_reason && request.loop_stop_reason !== "resolved" ? ` · ${request.loop_stop_reason}` : "";
    return `<div class="request-row" data-request-id="${escapeHtml(request.request_id)}" role="button" tabindex="0">
      <div><span class="request-time">${escapeHtml(formatTime(request.timestamp))}</span><span class="request-id">${escapeHtml(request.request_id)}</span></div>
      <div><span class="request-intent">${escapeHtml(request.intent || request.request_type || "request")}</span><div class="chips">${tools || "<span class=\"chip\">—</span>"}</div></div>
      <div><span class="status-badge ${escapeHtml(request.status)}">${escapeHtml(statusLabel(request.status))}</span><span class="request-time">${escapeHtml(stopReason || request.scenario || "")}</span></div>
      <div class="request-metrics">${(Number(request.latency || 0) * 1000).toFixed(0)} ms<br>$${Number(request.cost || 0).toFixed(4)}</div>
    </div>`;
  }).join("");
  feed.querySelectorAll(".request-row").forEach((row) => {
    row.addEventListener("click", () => openTrace(row.dataset.requestId));
    row.addEventListener("keydown", (event) => {
      if (event.key === "Enter" || event.key === " ") openTrace(row.dataset.requestId);
    });
  });
}

function renderPipeline(snapshot) {
  const events = [...(snapshot.guard_events || []), ...(snapshot.approval_events || [])];
  const allTraceEvents = snapshot.pipeline_events || [];
  const pipeline = $("#pipeline");
  const combined = events.concat(allTraceEvents);
  pipeline.innerHTML = PIPELINE_NODES.map(([name, layers], index) => {
    const related = combined.filter((event) => layers.includes(event.layer));
    const blocks = related.filter(isBlockedEvent).length;
    const failures = related.filter((event) => ["failed", "error", "invalid_result", "blocked"].includes(event.action)).length;
    const passes = Math.max(0, related.length - blocks - failures);
    const state = failures ? "failed" : blocks ? "blocked" : "";
    const prior = lastPipelineCounts[name] || 0;
    const pulse = related.length > prior && related.length > 0 ? "pulse" : "";
    lastPipelineCounts[name] = related.length;
    return `<div class="pipeline-node ${state} ${pulse}" title="${passes} pass / ${blocks} block / ${failures} fail"><span class="node-orb">0${index + 1}</span><span class="node-name">${name}</span><span class="node-counts">${passes} pass · ${blocks} block</span></div>`;
  }).join("");
}

function renderTools(snapshot) {
  const region = $("#region").value;
  const requests = (snapshot.requests || []).filter((request) => region === "All" || request.region === region);
  $("#tool-health-region").textContent = region === "All" ? "ALL REGIONS" : region.toUpperCase();
  const globalStats = snapshot.tools || {};
  const cards = Object.entries(globalStats).map(([name, stats]) => {
    let values = stats;
    if (region !== "All") {
      const relevant = requests.filter((request) => (request.tools || []).includes(name));
      const successCount = relevant.filter((request) => ["ok", "needs_approval"].includes(request.status)).length;
      values = {
        ...stats,
        calls: relevant.length,
        success_rate: relevant.length ? successCount / relevant.length * 100 : 100,
      };
    }
    const circuit = String(values.circuit_state || "closed").replace("_", "-");
    const fault = values.current_fault && values.current_fault !== "none" ? `<span class="fault-pill">${escapeHtml(values.current_fault.toUpperCase())}</span>` : "";
    return `<div class="tool-card"><div class="tool-name"><span>${escapeHtml(TOOL_LABELS[name] || name)}</span><span class="circuit-pill ${escapeHtml(circuit)}">${escapeHtml(circuit.toUpperCase())}</span></div><div class="tool-stats"><span>OK <strong>${Number(values.success_rate || 0).toFixed(0)}%</strong></span><span>P95 <strong>${(Number(values.p95 || 0) * 1000).toFixed(0)}ms</strong></span><span>CALLS <strong>${values.calls || 0}</strong></span></div>${fault}</div>`;
  });
  $("#tool-grid").innerHTML = cards.join("");
}

function renderContext(snapshot) {
  const gauges = snapshot.gauges || {};
  const headroom = Math.max(0, Math.min(100, Number(gauges.context_headroom_percent || 0)));
  $("#headroom-value").textContent = `${headroom.toFixed(0)}%`;
  const gauge = $("#gauge-value");
  gauge.style.strokeDashoffset = String(207 - 207 * headroom / 100);
  gauge.classList.toggle("warn", headroom < 30 && headroom >= 20);
  gauge.classList.toggle("bad", headroom < 20);
  const current = latestContextEvent(snapshot);
  const tokensUsed = Number(current?.tokens_used || 0);
  const budget = Number(current?.budget_tokens || snapshot.config?.context_budget_tokens || 0);
  $("#token-label").textContent = `${tokensUsed.toLocaleString()} / ${budget.toLocaleString()}`;
  $("#token-meter").style.width = `${budget ? Math.min(100, tokensUsed / budget * 100) : 0}%`;
  $("#cost-total").textContent = `$${Number(gauges.cost_total_usd || 0).toFixed(4)}`;
  $("#cost-request").textContent = `$${Number(gauges.cost_per_request_usd || 0).toFixed(4)}`;
  const openai = snapshot.openai || {};
  const isOpenAI = snapshot.config?.mode === "openai";
  $("#openai-usage").hidden = !isOpenAI;
  $("#openai-usage-value").textContent = `${openai.calls_used || 0} / ${openai.calls_cap || 0}`;
  $("#openai-meter").style.width = `${openai.calls_cap ? Math.min(100, openai.calls_used / openai.calls_cap * 100) : 0}%`;
}

function latestContextEvent(snapshot) {
  const events = (snapshot.pipeline_events || []).filter((event) => event.layer === "agent" && event.action === "context");
  return events.length ? events[events.length - 1] : null;
}

function renderEvents(snapshot) {
  const approvals = snapshot.pending_approvals || [];
  $("#approval-list").innerHTML = approvals.map((item) => `<div class="approval-item"><div class="approval-copy"><strong>${escapeHtml(item.approval_id)}</strong> · ${escapeHtml(item.args?.kind || "action")} $${Number(item.args?.amount || 0).toFixed(2)}<br>ORDER ${escapeHtml(item.args?.order_id || "")}</div><div class="approval-actions"><button class="button primary" data-approve="${escapeHtml(item.approval_id)}">Approve</button><button class="button warn" data-reject="${escapeHtml(item.approval_id)}">Reject</button></div></div>`).join("");
  $("#approval-list").querySelectorAll("[data-approve]").forEach((button) => button.addEventListener("click", () => resolveApproval(button.dataset.approve, true)));
  $("#approval-list").querySelectorAll("[data-reject]").forEach((button) => button.addEventListener("click", () => resolveApproval(button.dataset.reject, false)));
  const events = [...(snapshot.guard_events || []), ...(snapshot.approval_events || [])].slice(-50).reverse();
  $("#event-count").textContent = `${events.length} EVENTS`;
  $("#guard-feed").innerHTML = events.length ? events.map((event) => {
    const details = String(event.reason || event.action || event.type || "event").replaceAll("_", " ");
    return `<div class="guard-item"><span class="event-icon">${eventIcon(event)}</span><div class="guard-copy"><div class="guard-title">${escapeHtml(eventLabel(event))}</div><div class="guard-meta">${escapeHtml(details)} · ${escapeHtml(event.request_id || "system")}</div></div></div>`;
  }).join("") : `<div class="empty-state">No guard or approval events yet.</div>`;
}

function syncControls(snapshot) {
  const config = snapshot.config || {};
  setSelect("#mode", config.mode);
  setSelect("#flow-mode", config.flow_mode);
  const model = config.model || config.openai_model;
  if (model && [...$("#model").options].some((option) => option.value === model)) setSelect("#model", model);
  $("#model").disabled = config.mode !== "openai";
  setSelect("#scenario", config.scenario);
  setSelect("#rpm", config.requests_per_minute);
  setSelect("#guardrail", config.guardrail_mode);
  setSelect("#context-budget", config.context_budget_tokens);
  setSelect("#approval-threshold", config.approval_threshold_usd);
  setSelect("#retries", config.tool_retries);
  setSelect("#circuit", String(config.circuit_enabled));
  setSelect("#idempotency", String(config.idempotency_enabled));
  setSelect("#window", config.window_seconds);
  setSelect("#loop-max", config.loop_max_iterations);
  setSelect("#loop-budget", config.loop_budget_usd);
  setSelect("#loop-stuck", config.loop_stuck_count);
  setSelect("#loop-streak", config.loop_streak);
  setSelect("#loop-repairs", config.loop_repairs);
  setSelect("#loop-verify", String(config.loop_verify));
}

function setSelect(selector, value) {
  const select = $(selector);
  if (value !== undefined && [...select.options].some((option) => option.value === String(value))) select.value = String(value);
}

function bindControls() {
  const controls = [
    ["#mode", "mode", "string"], ["#flow-mode", "flow_mode", "string"], ["#model", "model", "string"], ["#scenario", "scenario", "string"],
    ["#rpm", "requests_per_minute", "number"], ["#guardrail", "guardrail_mode", "string"],
    ["#context-budget", "context_budget_tokens", "number"], ["#approval-threshold", "approval_threshold_usd", "number"],
    ["#retries", "tool_retries", "number"], ["#circuit", "circuit_enabled", "boolean"],
    ["#idempotency", "idempotency_enabled", "boolean"], ["#window", "window_seconds", "number"],
    ["#loop-max", "loop_max_iterations", "number"], ["#loop-budget", "loop_budget_usd", "number"],
    ["#loop-stuck", "loop_stuck_count", "number"], ["#loop-streak", "loop_streak", "number"],
    ["#loop-repairs", "loop_repairs", "number"], ["#loop-verify", "loop_verify", "boolean"],
  ];
  controls.forEach(([selector, key, type]) => $(selector).addEventListener("change", async (event) => {
    const value = type === "number" ? Number(event.target.value) : type === "boolean" ? event.target.value === "true" : event.target.value;
    if (key === "mode" && value === "openai" && !window.confirm("OpenAI mode will make real model calls and may incur cost. Continue?")) {
      syncControls(latestSnapshot || {});
      return;
    }
    await postJson("/api/control", { set: { [key]: value } });
  }));
  $("#region").addEventListener("change", () => latestSnapshot && (renderRequests(latestSnapshot.requests || []), renderTools(latestSnapshot)));
  $("#start-button").addEventListener("click", () => postJson("/api/control", { action: "start" }));
  $("#pause-button").addEventListener("click", () => postJson("/api/control", { action: "pause" }));
  $("#reset-button").addEventListener("click", async () => {
    if (window.confirm("Reset metrics, trace, tickets and configuration to defaults?")) {
      await postJson("/api/control", { action: "reset" });
      $("#checks-result").innerHTML = `<div class="check-idle">Run the checks suite to review the current harness.</div>`;
    }
  });
  $("#inject-button").addEventListener("click", () => {
    const tool = $("#fault-tool").value;
    if (tool === "none") return message("Choose a fault tool first.");
    postJson("/api/fault", { tool, kind: $("#fault-type").value });
  });
  $("#clear-faults-button").addEventListener("click", async () => {
    await Promise.all(Object.keys(TOOL_LABELS).map((tool) => postJson("/api/fault", { tool, kind: "none" })));
    message("Fault overrides cleared.");
  });
  $("#checks-button").addEventListener("click", runChecks);
  $("#export-button").addEventListener("click", exportReport);
  $("#drawer-close").addEventListener("click", closeDrawer);
  $("#drawer-backdrop").addEventListener("click", closeDrawer);
}

async function postJson(url, data) {
  try {
    const response = await fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Request failed.");
    message(result.message || result.status || "Updated.");
    return result;
  } catch (error) {
    message(error.message);
    return null;
  }
}

async function resolveApproval(approvalId, approved) {
  await postJson(approved ? "/api/approve" : "/api/reject", { approval_id: approvalId });
}

async function openTrace(requestId) {
  $("#trace-drawer").classList.add("open");
  $("#drawer-backdrop").classList.add("open");
  $("#trace-drawer").setAttribute("aria-hidden", "false");
  $("#drawer-title").textContent = requestId;
  $("#drawer-content").innerHTML = `<div class="empty-state">Loading trace…</div>`;
  try {
    const response = await fetch(`/api/trace/${encodeURIComponent(requestId)}`);
    const trace = await response.json();
    const steps = trace.events || [];
    $("#drawer-content").innerHTML = steps.length ? steps.map((step) => {
      const action = step.action || step.type || "event";
      const className = ["blocked", "needs_approval", "failed", "error"].includes(action) ? action : "";
      const detail = Object.entries(step).filter(([key]) => !["timestamp", "request_id", "layer", "tool", "action", "latency", "cost", "type"].includes(key)).map(([key, value]) => `${key}: ${typeof value === "object" ? JSON.stringify(value) : value}`).join("\n");
      return `<div class="trace-step ${className}"><div class="trace-step-head"><span>${escapeHtml(step.layer || "trace")} · ${escapeHtml(step.tool || "system")}</span><span>${escapeHtml(action)}</span></div><p>${escapeHtml(detail || step.timestamp || "Recorded")}${step.latency ? `\n${(step.latency * 1000).toFixed(0)} ms` : ""}</p></div>`;
    }).join("") : `<div class="empty-state">No trace steps found.</div>`;
  } catch (error) {
    $("#drawer-content").innerHTML = `<div class="empty-state">Unable to load trace.</div>`;
  }
}

function closeDrawer() {
  $("#trace-drawer").classList.remove("open");
  $("#drawer-backdrop").classList.remove("open");
  $("#trace-drawer").setAttribute("aria-hidden", "true");
}

async function runChecks() {
  const target = $("#checks-result");
  target.innerHTML = `<div class="checks-progress"><span></span></div><div class="check-idle">Running isolated checks…</div>`;
  const result = await postJson("/api/checks", {});
  if (!result) return;
  const rows = (result.checks || []).map((check) => `<div class="check-result ${escapeHtml(check.status)}">
    <span class="check-badge">${check.status === "pass" ? "PASS" : "FAIL"}</span>
    <span class="check-name"><strong>${escapeHtml(check.id)}</strong> ${escapeHtml(check.name)}</span>
    <span class="check-layer">${escapeHtml(check.layer)}</span>
    <span>${escapeHtml(String(check.expected))}</span><span>${escapeHtml(String(check.observed))}</span>
  </div>`).join("");
  target.innerHTML = `<div class="check-summary">${result.passed} of ${result.total} passed</div>
    <div class="check-table-head"><span>RESULT / CHECK</span><span>LAYER</span><span>EXPECTED</span><span>OBSERVED</span></div>${rows}`;
}

function exportReport() {
  if (!latestSnapshot) return;
  const report = {
    generated_at: new Date().toISOString(), config: latestSnapshot.config,
    kpis: latestSnapshot.kpis, verdict: latestSnapshot.verdict, tools: latestSnapshot.tools,
  };
  const url = URL.createObjectURL(new Blob([JSON.stringify(report, null, 2)], { type: "application/json" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "harness-control-room-report.json";
  link.click();
  URL.revokeObjectURL(url);
}

function message(text) {
  $("#control-message").textContent = text;
  window.clearTimeout(message.timeout);
  message.timeout = window.setTimeout(() => { $("#control-message").textContent = ""; }, 3500);
}

function formatTime(value) {
  return value ? new Date(value).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" }) : "JUST NOW";
}

function statusLabel(value) {
  return String(value || "error").replaceAll("_", " ");
}

function isBlockedEvent(event) {
  return ["block", "blocked", "flag", "redact", "needs_approval", "duplicate_prevented", "fail_fast"].includes(event.action);
}

function eventIcon(event) {
  if (event.type === "personal_data" || event.reason?.includes("personal")) return "P";
  if (event.type === "prompt_injection") return "!";
  if (event.layer === "approval") return "A";
  if (event.action === "duplicate_prevented") return "D";
  if (event.action === "opened") return "C";
  return "•";
}

function eventLabel(event) {
  const type = String(event.type || event.action || "event").replaceAll("_", " ");
  const action = String(event.action || "").replaceAll("_", " ");
  return `${type}${action && action !== type ? ` · ${action}` : ""}`;
}

function escapeHtml(value) {
  return String(value ?? "").replace(/[&<>"']/g, (character) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", "\"": "&quot;", "'": "&#39;",
  })[character]);
}

bindControls();
loadModels();
