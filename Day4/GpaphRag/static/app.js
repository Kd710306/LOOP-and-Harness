const questionForm = document.querySelector("#question-form");
const questionInput = document.querySelector("#question");
const chatMode = document.querySelector("#chat-mode");
const askButton = document.querySelector("#ask-button");
const answerPanel = document.querySelector("#answer");
const workflowForm = document.querySelector("#workflow-form");
const workflowQuestion = document.querySelector("#workflow-question");
const workflowRunButton = document.querySelector("#workflow-run");
const workflowResult = document.querySelector("#workflow-result");
const benchmarkButton = document.querySelector("#run-benchmark");
const benchmarkProgress = document.querySelector("#benchmark-progress");
const benchmarkError = document.querySelector("#benchmark-error");
const graphCanvas = document.querySelector("#graph-canvas");
const graphNodeSelect = document.querySelector("#graph-node-select");

const workflowOptions = { graph_expansion: true, llm_synthesis: true };
const workflowNames = {
  vector_retrieval: "Vector retrieval",
  graph_expansion: "Graph expansion",
  context_assembly: "Assemble evidence",
  local_llm_synthesis: "Local LLM synthesis",
  context_only: "Evidence only",
};

let sampleGraph = null;
let lastWorkflowTrace = [];
let nodePositions = [];
let selectedNodeId = null;
let rotationX = -0.25;
let rotationY = 0.35;
let dragState = null;
const visibleNodeTypes = new Set([
  "store",
  "department",
  "product",
  "supplier",
  "document",
  "chunk",
]);
let benchmarkPollTimer = null;
let indexPollTimer = null;

async function request(path, options = {}) {
  const response = await fetch(path, {
    headers: { "Content-Type": "application/json", ...options.headers },
    ...options,
  });
  const data = await response.json();
  if (!response.ok) throw new Error(data.detail || "The request failed.");
  return data;
}

function getWorkflowOptions() {
  return { ...workflowOptions };
}

function renderWorkflowOptions() {
  document.querySelectorAll("[data-workflow-toggle]").forEach((toggle) => {
    const name = toggle.dataset.workflowToggle;
    const enabled = workflowOptions[name];
    toggle.setAttribute("aria-checked", String(enabled));
    toggle.setAttribute(
      "aria-label",
      `${enabled ? "Disable" : "Enable"} ${name.replaceAll("_", " ")}`,
    );
    const node = toggle.closest(".workflow-node");
    node.classList.toggle("is-disabled", !enabled);
    node.classList.toggle("was-executed", enabled && lastWorkflowTrace.includes(name));
    node.querySelector("[data-node-status]").textContent = enabled ? "Enabled" : "Disabled";
  });
}

function setActiveTab(tabName) {
  document.querySelectorAll(".tab-button").forEach((button) => {
    const selected = button.dataset.tab === tabName;
    button.classList.toggle("active", selected);
    button.setAttribute("aria-selected", String(selected));
    button.tabIndex = selected ? 0 : -1;
  });
  document.querySelectorAll(".tab-panel").forEach((panel) => {
    panel.classList.toggle("hidden", panel.id !== `${tabName}-panel`);
  });
  if (tabName === "graph") loadGraphData();
}

document.querySelectorAll(".tab-button").forEach((button, index, buttons) => {
  button.addEventListener("click", () => setActiveTab(button.dataset.tab));
  button.addEventListener("keydown", (event) => {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const delta = event.key === "ArrowRight" ? 1 : -1;
    const next = buttons[(index + delta + buttons.length) % buttons.length];
    next.focus();
    setActiveTab(next.dataset.tab);
  });
});

document.querySelectorAll("[data-workflow-toggle]").forEach((toggle) => {
  toggle.addEventListener("click", () => {
    const name = toggle.dataset.workflowToggle;
    workflowOptions[name] = !workflowOptions[name];
    renderWorkflowOptions();
  });
});

function renderContext(context) {
  const details = document.createElement("details");
  details.className = "context-details";
  const summary = document.createElement("summary");
  summary.textContent = "Show retrieved evidence";
  const pre = document.createElement("pre");
  pre.className = "context";
  pre.textContent = context;
  details.append(summary, pre);
  return details;
}

function renderTrace(trace) {
  const list = document.createElement("ol");
  list.className = "trace-list";
  trace.forEach((stage) => {
    const item = document.createElement("li");
    item.textContent = workflowNames[stage] || stage;
    list.append(item);
  });
  return list;
}

async function runQuestion(question, mode, target, button) {
  const workflow = getWorkflowOptions();
  target.classList.remove("hidden", "answer-error");
  target.textContent = "Retrieving evidence and running the local model…";
  button.disabled = true;
  try {
    const result = await request("/api/ask", {
      method: "POST",
      body: JSON.stringify({ question, mode, workflow }),
    });
    target.replaceChildren();
    const title = document.createElement("p");
    title.className = "answer-label";
    title.textContent = `${mode === "graph" ? "GRAPH RAG" : "SIMPLE RAG"} · ${result.model}`;
    const answer = document.createElement("div");
    answer.className = "answer-text";
    answer.textContent = result.answer;
    target.append(title, answer);

    const sources = document.createElement("p");
    sources.className = "source-list";
    sources.textContent = result.pages.length
      ? `PDF pages: ${result.pages.join(", ")} · ${result.latency_ms.toFixed(0)} ms`
      : `No source pages retrieved · ${result.latency_ms.toFixed(0)} ms`;
    target.append(sources);
    if (target === workflowResult) {
      const traceTitle = document.createElement("p");
      traceTitle.className = "trace-title";
      traceTitle.textContent = "Stages executed";
      target.append(traceTitle, renderTrace(result.trace));
    }
    target.append(renderContext(result.context));
    lastWorkflowTrace = result.trace;
    renderWorkflowOptions();
  } catch (error) {
    target.classList.add("answer-error");
    target.textContent = error.message;
  } finally {
    button.disabled = false;
  }
}

questionForm.addEventListener("submit", (event) => {
  event.preventDefault();
  runQuestion(questionInput.value, chatMode.value, answerPanel, askButton);
});

workflowForm.addEventListener("submit", (event) => {
  event.preventDefault();
  runQuestion(workflowQuestion.value, "graph", workflowResult, workflowRunButton);
});

document.querySelectorAll(".suggestion").forEach((button) => {
  button.addEventListener("click", () => {
    questionInput.value = button.textContent;
    questionInput.focus();
  });
});

function formatMetric(name, value) {
  if (name.endsWith("_percent")) return `${value.toFixed(1)}%`;
  if (name === "throughput_qps") return value.toFixed(3);
  return `${Math.round(value).toLocaleString()} ms`;
}

function renderBenchmark(result) {
  const lowerIsBetter = new Set(["wer_percent", "mean_latency_ms"]);
  Object.entries(result.metrics).forEach(([mode, metrics]) => {
    Object.entries(metrics).forEach(([name, value]) => {
      const cell = document.querySelector(`[data-metric="${name}"][data-method="${mode}"]`);
      if (cell) cell.textContent = formatMetric(name, value);
    });
  });
  Object.keys(result.metrics.simple).forEach((name) => {
    if (!document.querySelector(`[data-winner="${name}"]`)) return;
    const simple = result.metrics.simple[name];
    const graph = result.metrics.graph[name];
    const difference = Math.abs(simple - graph);
    const tie = difference < 0.0001;
    const graphWins = lowerIsBetter.has(name) ? graph < simple : graph > simple;
    const winner = document.querySelector(`[data-winner="${name}"]`);
    winner.textContent = tie ? "Tie" : graphWins ? "Graph RAG" : "Simple RAG";
    winner.className = tie ? "" : graphWins ? "graph-winner" : "simple-winner";
  });

  const questions = document.querySelector("#question-results");
  questions.replaceChildren();
  const heading = document.createElement("h3");
  heading.textContent = `Per-question answers · ${result.model}`;
  questions.append(heading);
  result.per_question.forEach((row) => {
    const details = document.createElement("details");
    details.className = "question-result";
    const summary = document.createElement("summary");
    summary.textContent = row.question;
    details.append(summary);
    ["simple", "graph"].forEach((mode) => {
      const group = document.createElement("div");
      group.className = "question-answer";
      const label = document.createElement("strong");
      label.textContent = mode === "simple" ? "Simple RAG" : "Graph RAG";
      const answer = document.createElement("p");
      answer.textContent = row[mode].answer;
      const stats = document.createElement("small");
      stats.textContent =
        `WER ${formatMetric("wer_percent", row[mode].wer * 100)} · ` +
        `accuracy ${row[mode].accuracy ? "pass" : "fail"} · ` +
        `recall ${formatMetric("recall_at_5_percent", row[mode].recall * 100)} · ` +
        `pages ${row[mode].retrieved_pages.join(", ") || "none"}`;
      group.append(label, answer, stats);
      details.append(group);
    });
    questions.append(details);
  });
}

async function pollBenchmark() {
  try {
    const status = await request("/api/benchmark/status");
    const progress = status.total ? status.progress / status.total : 0;
    document.querySelector("#progress-fill").style.width = `${Math.round(progress * 100)}%`;
    document.querySelector("#progress-label").textContent =
      status.state === "running"
        ? `Running ${status.current_mode || ""} · ${status.progress}/${status.total} queries`
        : status.state === "complete"
          ? `Complete · ${status.total / 2} questions per method`
          : status.state;
    if (status.state === "complete") {
      benchmarkProgress.classList.add("hidden");
      benchmarkButton.disabled = false;
      renderBenchmark(status.result);
      return;
    }
    if (status.state === "error") {
      benchmarkProgress.classList.add("hidden");
      benchmarkError.textContent = status.error || "Benchmark failed.";
      benchmarkError.classList.remove("hidden");
      benchmarkButton.disabled = false;
      return;
    }
    benchmarkPollTimer = setTimeout(pollBenchmark, 1500);
  } catch (error) {
    benchmarkError.textContent = error.message;
    benchmarkError.classList.remove("hidden");
    benchmarkButton.disabled = false;
  }
}

benchmarkButton.addEventListener("click", async () => {
  benchmarkError.classList.add("hidden");
  benchmarkProgress.classList.remove("hidden");
  benchmarkButton.disabled = true;
  document.querySelector("#progress-fill").style.width = "0%";
  document.querySelector("#progress-label").textContent = "Starting benchmark…";
  if (benchmarkPollTimer) clearTimeout(benchmarkPollTimer);
  try {
    await request("/api/benchmark/start", { method: "POST" });
    pollBenchmark();
  } catch (error) {
    benchmarkProgress.classList.add("hidden");
    benchmarkError.textContent = error.message;
    benchmarkError.classList.remove("hidden");
    benchmarkButton.disabled = false;
  }
});

async function refreshStatus() {
  try {
    const status = await request("/api/status");
    const runtime = status.runtime;
    const runtimeBadge = document.querySelector("#runtime-badge");
    const runtimeMessage = document.querySelector("#runtime-message");
    document.querySelector("#chat-model-pill").textContent = runtime.chat_model;
    document.querySelector("#embedding-model-pill").textContent = runtime.embedding_model;
    if (!runtime.online) {
      runtimeBadge.textContent = "Ollama offline";
      runtimeBadge.className = "status-badge status-error";
      runtimeMessage.textContent =
        "Install and start Ollama locally. The app does not send prompts or embeddings to a hosted API.";
    } else if (!runtime.chat_model_ready || !runtime.embedding_model_ready) {
      runtimeBadge.textContent = "Models missing";
      runtimeBadge.className = "status-badge status-warn";
      runtimeMessage.textContent = runtime.message;
    } else {
      runtimeBadge.textContent = "Ready";
      runtimeBadge.className = "status-badge status-ready";
      runtimeMessage.textContent = runtime.message;
    }

    const index = status.index;
    const indexStatus = document.querySelector("#index-status");
    const buildButton = document.querySelector("#build-index");
    if (index.state === "building") {
      indexStatus.textContent = "Extracting PDF pages, chunking text, embedding, and indexing…";
      buildButton.disabled = true;
      document.querySelector("#pipeline-state").textContent = "Indexing…";
      if (indexPollTimer) clearTimeout(indexPollTimer);
      indexPollTimer = setTimeout(refreshStatus, 1800);
    } else if (index.ready) {
      indexStatus.textContent = `Ready · ${index.pages || 220} PDF pages · ${index.chunks} indexed chunks.`;
      buildButton.textContent = "Rebuild vector index";
      buildButton.disabled = false;
      document.querySelector("#pipeline-state").textContent = `Index ready · ${index.chunks} chunks`;
    } else if (index.state === "error") {
      indexStatus.textContent = `Index build failed: ${index.error}`;
      buildButton.disabled = !runtime.online || !runtime.embedding_model_ready;
      document.querySelector("#pipeline-state").textContent = "Build failed";
    } else {
      indexStatus.textContent = "220-page synthetic PDF ready. Build the ChromaDB index to start asking questions.";
      buildButton.disabled = !runtime.online || !runtime.embedding_model_ready;
      document.querySelector("#pipeline-state").textContent = "Index required";
    }
    document.querySelector("#pdf-pages").textContent =
      `${index.pages || 220}-page PDF · ${index.benchmark_questions} test questions`;
    const graphPanelVisible = !document.querySelector("#graph-panel").classList.contains("hidden");
    if (
      index.ready
      && graphPanelVisible
      && sampleGraph?.statistics.chunks !== index.chunks
    ) {
      loadGraphData().catch((error) => {
        document.querySelector("#inspector-type").textContent = error.message;
      });
    }
  } catch (error) {
    document.querySelector("#runtime-message").textContent = error.message;
  }
}

document.querySelector("#build-index").addEventListener("click", async () => {
  const button = document.querySelector("#build-index");
  button.disabled = true;
  try {
    await request("/api/index/build", { method: "POST" });
    refreshStatus();
  } catch (error) {
    document.querySelector("#index-status").textContent = error.message;
    button.disabled = false;
  }
});

function renderNodeInspector(node) {
  if (!sampleGraph) return;
  selectedNodeId = node ? node.id : null;
  document.querySelector("#inspector-title").textContent =
    node?.properties.name || "Choose a point on the sphere";
  document.querySelector("#inspector-type").textContent = node
    ? `${node.type} · ${node.id}`
    : `${sampleGraph.nodes.length} entities · ${sampleGraph.edges.length} relationships`;
  graphNodeSelect.value = node?.id || "";
  const properties = document.querySelector("#inspector-properties");
  properties.replaceChildren();
  if (!node) {
    drawSphere();
    return;
  }
  Object.entries(node.properties).forEach(([name, value]) => {
    const term = document.createElement("dt");
    term.textContent = name.replaceAll("_", " ");
    const detail = document.createElement("dd");
    detail.textContent = String(value);
    properties.append(term, detail);
  });
  drawSphere();
}

function buildSpherePositions() {
  const count = sampleGraph.nodes.length;
  const goldenAngle = Math.PI * (3 - Math.sqrt(5));
  const shuffledNodes = [...sampleGraph.nodes].sort(
    (first, second) => stableHash(first.id) - stableHash(second.id),
  );
  nodePositions = shuffledNodes.map((node, index) => {
    const y = 1 - ((index + 0.5) / count) * 2;
    const radius = Math.sqrt(1 - y * y);
    const angle = goldenAngle * index;
    return { node, x: Math.cos(angle) * radius, y, z: Math.sin(angle) * radius };
  });
}

function stableHash(value) {
  let hash = 2166136261;
  for (let index = 0; index < value.length; index += 1) {
    hash ^= value.charCodeAt(index);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

function projectPoint(point, width, height) {
  const cosY = Math.cos(rotationY);
  const sinY = Math.sin(rotationY);
  const x = point.x * cosY + point.z * sinY;
  const z = -point.x * sinY + point.z * cosY;
  const cosX = Math.cos(rotationX);
  const sinX = Math.sin(rotationX);
  const y = point.y * cosX - z * sinX;
  const depth = point.y * sinX + z * cosX;
  const radius = Math.min(width, height) * 0.36;
  const perspective = 0.84 + (depth + 1) * 0.12;
  return {
    x: width / 2 + x * radius * perspective,
    y: height / 2 - y * radius * perspective,
    z: depth,
  };
}

function nodeColor(type) {
  return {
    store: "#0071ce",
    department: "#ffc220",
    product: "#22a06b",
    supplier: "#8b65c7",
    document: "#d07832",
    chunk: "#607d91",
  }[type] || "#64748b";
}

function drawSphere() {
  if (!sampleGraph || !graphCanvas.clientWidth) return;
  const context = graphCanvas.getContext("2d");
  if (!context) return;
  const width = graphCanvas.clientWidth;
  const height = graphCanvas.clientHeight;
  const ratio = window.devicePixelRatio || 1;
  graphCanvas.width = Math.round(width * ratio);
  graphCanvas.height = Math.round(height * ratio);
  context.setTransform(ratio, 0, 0, ratio, 0, 0);
  context.clearRect(0, 0, width, height);

  const sphereRadius = Math.min(width, height) * 0.36;
  const gradient = context.createRadialGradient(
    width / 2 - sphereRadius * 0.36,
    height / 2 - sphereRadius * 0.42,
    sphereRadius * 0.05,
    width / 2,
    height / 2,
    sphereRadius * 1.3,
  );
  gradient.addColorStop(0, "#f7fbff");
  gradient.addColorStop(0.7, "#e8f2fb");
  gradient.addColorStop(1, "#dce9f5");
  context.beginPath();
  context.arc(width / 2, height / 2, sphereRadius, 0, Math.PI * 2);
  context.fillStyle = gradient;
  context.fill();
  context.strokeStyle = "#bfd2e3";
  context.lineWidth = 1;
  context.stroke();

  const visiblePositions = nodePositions.filter((point) =>
    visibleNodeTypes.has(point.node.type),
  );
  const projected = new Map(
    visiblePositions.map((point) => [
      point.node.id,
      { ...projectPoint(point, width, height), node: point.node },
    ]),
  );
  sampleGraph.edges.forEach((edge) => {
    const source = projected.get(edge.source);
    const target = projected.get(edge.target);
    if (!source || !target) return;
    const depth = (source.z + target.z) / 2;
    const highlightsSelection =
      edge.source === selectedNodeId || edge.target === selectedNodeId;
    context.beginPath();
    context.moveTo(source.x, source.y);
    context.lineTo(target.x, target.y);
    context.strokeStyle = highlightsSelection
      ? "rgba(0, 87, 165, 0.85)"
      : `rgba(71, 103, 134, ${0.035 + (depth + 1) * 0.03})`;
    context.lineWidth = highlightsSelection ? 1.8 : 0.45;
    context.stroke();
  });
  [...projected.values()]
    .sort((first, second) => first.z - second.z)
    .forEach((point) => {
      const selected = point.node.id === selectedNodeId;
      const baseRadius = {
        store: 4.2,
        department: 4.2,
        product: 4.2,
        supplier: 4.2,
        document: 2.5,
        chunk: 1.5,
      }[point.node.type] || 2;
      const radius = (selected ? 7 : baseRadius) + (point.z + 1) * 0.75;
      context.beginPath();
      context.arc(point.x, point.y, radius, 0, Math.PI * 2);
      context.fillStyle = nodeColor(point.node.type);
      context.globalAlpha = 0.48 + (point.z + 1) * 0.26;
      context.fill();
      context.globalAlpha = 1;
      context.lineWidth = selected ? 2.5 : point.node.type === "chunk" ? 0.4 : 0.9;
      context.strokeStyle = selected ? "#132337" : "#ffffff";
      context.stroke();
      const isEntity = !["document", "chunk"].includes(point.node.type);
      if ((point.z > 0.35 && isEntity) || selected) {
        context.font = `${selected ? "600 " : ""}10px Segoe UI, sans-serif`;
        context.textAlign = point.x > width * 0.66 ? "right" : "left";
        context.textBaseline = "middle";
        context.fillStyle = "#24384c";
        const labelOffset = point.x > width * 0.66 ? -10 : 10;
        const label = point.node.properties.name;
        context.fillText(
          label.length > 27 ? `${label.slice(0, 25)}…` : label,
          point.x + labelOffset,
          point.y,
        );
      }
    });
}

function selectClosestNode(clientX, clientY) {
  const bounds = graphCanvas.getBoundingClientRect();
  const x = clientX - bounds.left;
  const y = clientY - bounds.top;
  const candidates = nodePositions
    .filter((point) => visibleNodeTypes.has(point.node.type))
    .map((point) => ({ node: point.node, ...projectPoint(point, bounds.width, bounds.height) }))
    .sort((first, second) => second.z - first.z);
  const closest = candidates.find((point) => Math.hypot(point.x - x, point.y - y) < 20);
  if (closest) renderNodeInspector(closest.node);
}

graphCanvas.addEventListener("pointerdown", (event) => {
  dragState = { x: event.clientX, y: event.clientY, moved: false };
  graphCanvas.setPointerCapture(event.pointerId);
  graphCanvas.classList.add("dragging");
});
graphCanvas.addEventListener("pointermove", (event) => {
  if (!dragState) return;
  const deltaX = event.clientX - dragState.x;
  const deltaY = event.clientY - dragState.y;
  if (Math.abs(deltaX) + Math.abs(deltaY) > 2) dragState.moved = true;
  rotationY += deltaX * 0.008;
  rotationX = Math.max(-1.35, Math.min(1.35, rotationX + deltaY * 0.008));
  dragState.x = event.clientX;
  dragState.y = event.clientY;
  drawSphere();
});

function finishSpherePointer(event) {
  if (!dragState) return;
  const moved = dragState.moved;
  dragState = null;
  graphCanvas.classList.remove("dragging");
  if (!moved) selectClosestNode(event.clientX, event.clientY);
}

graphCanvas.addEventListener("pointerup", finishSpherePointer);
graphCanvas.addEventListener("pointercancel", () => {
  dragState = null;
  graphCanvas.classList.remove("dragging");
});
graphNodeSelect.addEventListener("change", () => {
  const node = sampleGraph?.nodes.find((item) => item.id === graphNodeSelect.value);
  if (node && !visibleNodeTypes.has(node.type)) {
    visibleNodeTypes.add(node.type);
    const filter = document.querySelector(`[data-graph-filter="${node.type}"]`);
    if (filter) filter.checked = true;
  }
  renderNodeInspector(node || null);
});
document.querySelectorAll("[data-graph-filter]").forEach((filter) => {
  filter.addEventListener("change", () => {
    if (filter.checked) visibleNodeTypes.add(filter.dataset.graphFilter);
    else visibleNodeTypes.delete(filter.dataset.graphFilter);
    drawSphere();
  });
});
document.querySelector("#reset-sphere").addEventListener("click", () => {
  rotationX = -0.25;
  rotationY = 0.35;
  renderNodeInspector(null);
});
window.addEventListener("resize", drawSphere);
window.setInterval(() => {
  if (document.querySelector("#pipeline-state").textContent !== "Indexing…") {
    refreshStatus();
  }
}, 5000);

async function loadGraphData() {
  const sample = await request("/api/sample");
  sampleGraph = sample;
  selectedNodeId = null;
  document.querySelector("#node-count").textContent =
    `${sample.nodes.length} nodes · ${sample.edges.length} links`;
  document.querySelector("#inspector-title").textContent = "Choose a point on the sphere";
  document.querySelector("#inspector-type").textContent =
    `${sample.statistics.documents} reports · ${sample.statistics.chunks} vector chunks · ${sample.nodes.length} nodes`;
  document.querySelector("#inspector-properties").replaceChildren();
  document.querySelector("#data-list").replaceChildren();
  graphNodeSelect.replaceChildren();
  const placeholder = document.createElement("option");
  placeholder.value = "";
  placeholder.textContent = "Select an entity, report, or chunk…";
  graphNodeSelect.append(placeholder);

  sample.nodes.slice(0, 6).forEach((node) => {
    const item = document.createElement("div");
    item.className = "data-item";
    const title = document.createElement("strong");
    title.textContent = node.properties.name;
    const type = document.createElement("span");
    type.textContent = node.type;
    item.append(title, type);
    document.querySelector("#data-list").append(item);
  });
  sample.nodes.forEach((node) => {
    const option = document.createElement("option");
    option.value = node.id;
    option.textContent = `${node.type}: ${node.properties.name}`;
    graphNodeSelect.append(option);
  });
  buildSpherePositions();
  requestAnimationFrame(drawSphere);
}

async function loadDemo() {
  try {
    await refreshStatus();
    await loadGraphData();
    renderWorkflowOptions();
  } catch (error) {
    document.querySelector("#runtime-message").textContent = error.message;
  }
}

loadDemo();
