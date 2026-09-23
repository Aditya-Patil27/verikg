/**
 * VeriKG Platform & Review Workbench
 * Frontend reactive controller for review queue, interactive graph, and constraint verifier.
 */

// Global State
const state = {
  currentTab: "review",
  queueItems: [],
  selectedCandidate: null,
  stopwatch: {
    seconds: 0,
    intervalId: null,
    isRunning: false,
  },
  adjudication: {
    grounded: null,
    correct: null,
  },
  graph: {
    nodes: [],
    edges: [],
    transform: { x: 0, y: 0, k: 1 },
    selectedEdge: null,
    isPhysicsRunning: true,
  },
};

// ---------------------------------------------------------------------------
// Initialization
// ---------------------------------------------------------------------------
document.addEventListener("DOMContentLoaded", () => {
  initNavigation();
  initStopwatch();
  initAdjudicationForm();
  initVerifierPlayground();
  initGraphCanvas();

  // Load initial tab data
  loadReviewQueue();
});

// ---------------------------------------------------------------------------
// Tab Navigation
// ---------------------------------------------------------------------------
function initNavigation() {
  const tabs = document.querySelectorAll(".nav-tab");
  tabs.forEach((tab) => {
    tab.addEventListener("click", () => {
      const target = tab.dataset.tab;
      switchTab(target);
    });
  });
}

function switchTab(tabId) {
  state.currentTab = tabId;

  // Update tabs UI
  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabId);
  });

  // Update content panes
  document.querySelectorAll(".tab-pane").forEach((pane) => {
    pane.classList.toggle("active", pane.id === `tab-${tabId}`);
  });

  // Trigger tab-specific loads
  if (tabId === "review") {
    loadReviewQueue();
  } else if (tabId === "graph") {
    loadGraphElements();
  } else if (tabId === "verify") {
    loadConstraintRules();
  } else if (tabId === "tables") {
    loadPipelineStatus();
  }
}

// ---------------------------------------------------------------------------
// Stopwatch Timer (FR-9.3: Workload Measurement)
// ---------------------------------------------------------------------------
function initStopwatch() {
  const btnPause = document.getElementById("btnPauseTimer");
  const btnReset = document.getElementById("btnResetTimer");

  btnPause.addEventListener("click", () => {
    if (state.stopwatch.isRunning) {
      pauseTimer();
      btnPause.textContent = "▶️";
    } else {
      startTimer();
      btnPause.textContent = "⏸️";
    }
  });

  btnReset.addEventListener("click", () => {
    resetTimer();
  });
}

function startTimer() {
  if (state.stopwatch.isRunning) return;
  state.stopwatch.isRunning = true;
  state.stopwatch.intervalId = setInterval(() => {
    state.stopwatch.seconds++;
    updateTimerDisplay();
  }, 1000);
}

function pauseTimer() {
  state.stopwatch.isRunning = false;
  if (state.stopwatch.intervalId) {
    clearInterval(state.stopwatch.intervalId);
    state.stopwatch.intervalId = null;
  }
}

function resetTimer() {
  pauseTimer();
  state.stopwatch.seconds = 0;
  updateTimerDisplay();
  startTimer();
  document.getElementById("btnPauseTimer").textContent = "⏸️";
}

function updateTimerDisplay() {
  const mins = Math.floor(state.stopwatch.seconds / 60);
  const secs = state.stopwatch.seconds % 60;
  const formatted = `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  const el = document.getElementById("stopwatchDisplay");
  if (el) el.textContent = formatted;
}

// ---------------------------------------------------------------------------
// TAB 1: Human Review Queue (FR-9)
// ---------------------------------------------------------------------------
async function loadReviewQueue() {
  try {
    const res = await fetch("/api/review/queue");
    if (!res.ok) throw new Error("Failed to fetch review queue");
    const data = await res.json();
    state.queueItems = data;

    const countBadge = document.getElementById("queueCount");
    if (countBadge) countBadge.textContent = `${data.length} Items`;

    renderQueueSidebar();

    if (data.length > 0 && !state.selectedCandidate) {
      selectCandidate(data[0]);
    }
  } catch (err) {
    console.error("Queue load error:", err);
  }
}

function renderQueueSidebar() {
  const listEl = document.getElementById("queueList");
  if (!listEl) return;
  listEl.innerHTML = "";

  state.queueItems.forEach((cand, idx) => {
    const card = document.createElement("div");
    card.className = "queue-card" + (state.selectedCandidate?.cand_id === cand.cand_id ? " selected" : "");
    card.id = `card-${cand.cand_id.replace(":", "-")}`;

    const isRetried = cand.attempt_index > 0;
    const isAdjudicated = cand.is_adjudicated;

    card.innerHTML = `
      <div class="queue-card-top">
        <span class="badge ${isAdjudicated ? 'badge-adjudicated' : (isRetried ? 'badge-retry' : 'badge-pending')}">
          ${isAdjudicated ? 'Adjudicated' : (isRetried ? `Retry #${cand.attempt_index}` : 'Attempt 0')}
        </span>
        <span style="font-size: 0.7rem; color: var(--text-muted); font-family: monospace;">
          ${cand.passage_id.slice(0, 10)}...
        </span>
      </div>
      <div class="triple-preview">
        ${cand.subject.surface}
        <span class="rel">➔ ${cand.predicate.surface} ➔</span>
        ${cand.object.surface}
      </div>
      <div class="queue-card-snippet">
        ${cand.span_text}
      </div>
    `;

    card.addEventListener("click", () => {
      selectCandidate(cand);
    });

    listEl.appendChild(card);
  });
}

function selectCandidate(cand) {
  state.selectedCandidate = cand;

  // Highlight card in sidebar
  document.querySelectorAll(".queue-card").forEach((c) => c.classList.remove("selected"));
  const activeCard = document.getElementById(`card-${cand.cand_id.replace(":", "-")}`);
  if (activeCard) activeCard.classList.add("selected");

  // Reset & start timer for this item
  resetTimer();

  // Reset adjudication selections
  state.adjudication.grounded = null;
  state.adjudication.correct = null;
  document.querySelectorAll("#groupGrounded .radio-btn").forEach((b) => b.classList.remove("selected"));
  document.querySelectorAll("#groupCorrect .radio-btn").forEach((b) => b.classList.remove("selected"));

  // Header badges
  document.getElementById("docIdBadge").textContent = cand.doc_id || "doc:pubmed:unknown";
  document.getElementById("attemptBadge").textContent = `Attempt ${cand.attempt_index}`;
  const retryBadge = document.getElementById("retryBadge");
  if (cand.attempt_index > 0) {
    retryBadge.style.display = "inline-block";
    retryBadge.textContent = `Conditioned on: ${cand.verdicts[0]?.reason_code || 'RETRY'}`;
  } else {
    retryBadge.style.display = "none";
  }

  // Passage Text with highlighted span
  renderHighlightedPassage(cand);

  // Triple Terms
  document.getElementById("subjectSurface").textContent = cand.subject.surface;
  document.getElementById("subjectType").textContent = cand.subject.type || "Entity";
  document.getElementById("subjectUri").textContent = cand.subject.uri || "Unlinked";

  document.getElementById("predicateSurface").textContent = cand.predicate.surface;

  document.getElementById("objectSurface").textContent = cand.object.surface;
  document.getElementById("objectType").textContent = cand.object.type || "Entity";
  document.getElementById("objectUri").textContent = cand.object.uri || "Unlinked";

  // Retry Trajectory (FR-9.1)
  renderTrajectory(cand.trajectory || []);
}

function renderHighlightedPassage(cand) {
  const container = document.getElementById("passageTextContainer");
  const fullText = cand.passage_text || cand.span_text;
  const spanText = cand.span_text;

  if (!spanText || !fullText.includes(spanText)) {
    container.innerHTML = `<mark class="evidence-highlight">${fullText}</mark>`;
    return;
  }

  const idx = fullText.indexOf(spanText);
  const before = fullText.slice(0, idx);
  const highlighted = `<mark class="evidence-highlight">${spanText}</mark>`;
  const after = fullText.slice(idx + spanText.length);

  container.innerHTML = before + highlighted + after;
  document.getElementById("spanMatchScoreBadge").textContent = `Match Score: ${(cand.span_match_score ?? 1.0).toFixed(2)}`;
}

function renderTrajectory(trajectory) {
  const container = document.getElementById("trajectoryContainer");
  container.innerHTML = "";

  if (!trajectory || trajectory.length === 0) {
    container.innerHTML = `<div style="font-size: 0.8rem; color: var(--text-muted);">First extraction attempt (no prior failures).</div>`;
    return;
  }

  trajectory.forEach((step, idx) => {
    const isLatest = idx === trajectory.length - 1;
    const hasFail = step.verdicts.some((v) => v.decision === "fail");
    const failReason = step.triggering_reason || step.verdicts.find((v) => v.reason_code)?.reason_code;

    const stepEl = document.createElement("div");
    stepEl.className = `traj-step ${hasFail ? 'failed' : 'passed'}`;
    stepEl.innerHTML = `
      <span class="step-badge ${hasFail ? 'badge-pending' : 'badge-adjudicated'}">
        Attempt ${step.attempt_index}
      </span>
      <div class="step-content">
        <div class="step-title">
          ${step.subject.surface} ➔ ${step.predicate.surface} ➔ ${step.object.surface}
          ${hasFail ? `<span style="color: var(--color-danger); font-size: 0.74rem; margin-left: 0.5rem;">[${failReason}]</span>` : '<span style="color: var(--color-success); font-size: 0.74rem; margin-left: 0.5rem;">[PASSED GATES]</span>'}
        </div>
        <div class="step-desc">
          ${hasFail ? `Violation detected. Targeted prompt conditioned on ${failReason} for next retry.` : 'Candidate passed all detector & verifier gates successfully.'}
        </div>
      </div>
    `;
    container.appendChild(stepEl);
  });
}

function initAdjudicationForm() {
  // Grounded radio buttons
  document.querySelectorAll("#groupGrounded .radio-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#groupGrounded .radio-btn").forEach((b) => b.classList.remove("selected"));
      btn.classList.add("selected");
      state.adjudication.grounded = btn.dataset.value;
    });
  });

  // Correct radio buttons
  document.querySelectorAll("#groupCorrect .radio-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#groupCorrect .radio-btn").forEach((b) => b.classList.remove("selected"));
      btn.classList.add("selected");
      state.adjudication.correct = btn.dataset.value;
    });
  });

  // Submit Adjudication
  const btnSubmit = document.getElementById("btnSubmitAdjudication");
  btnSubmit.addEventListener("click", submitAdjudication);
}

async function submitAdjudication() {
  const cand = state.selectedCandidate;
  if (!cand) return;

  if (!state.adjudication.grounded) {
    alert("Please select a label for the Grounded axis (text-side).");
    return;
  }
  if (!state.adjudication.correct) {
    alert("Please select a label for the Correct axis (KG-side).");
    return;
  }

  const reviewerId = document.getElementById("reviewerIdInput").value.trim() || "Sanket Kolhe";
  const notes = document.getElementById("reviewNotesInput").value.trim();

  const payload = {
    cand_id: cand.cand_id,
    passage_id: cand.passage_id,
    subject_surface: cand.subject.surface,
    subject_uri: cand.subject.uri,
    subject_type: cand.subject.type,
    predicate_surface: cand.predicate.surface,
    predicate_uri: cand.predicate.uri,
    object_surface: cand.object.surface,
    object_uri: cand.object.uri,
    object_type: cand.object.type,
    grounded: state.adjudication.grounded,
    correct: state.adjudication.correct,
    reviewer_id: reviewerId,
    review_duration_seconds: state.stopwatch.seconds,
    notes: notes || null,
  };

  try {
    const res = await fetch("/api/review/submit", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) throw new Error("Submission failed");
    const result = await res.json();

    // Mark current candidate as adjudicated in state
    cand.is_adjudicated = true;
    renderQueueSidebar();

    // Show visual confirmation on button
    const btn = document.getElementById("btnSubmitAdjudication");
    const originalText = btn.innerHTML;
    btn.innerHTML = `<span>✅</span> Saved to gold.jsonl! (${payload.review_duration_seconds}s)`;
    btn.style.background = "var(--color-success)";

    setTimeout(() => {
      btn.innerHTML = originalText;
      btn.style.background = "";

      // Advance to next unadjudicated candidate
      const nextCand = state.queueItems.find((c) => !c.is_adjudicated);
      if (nextCand) {
        selectCandidate(nextCand);
      }
    }, 1200);

  } catch (err) {
    console.error("Adjudication submission error:", err);
    alert("Error saving adjudication to gold.jsonl");
  }
}

// ---------------------------------------------------------------------------
// TAB 2: Knowledge Graph Browser (FR-10.2)
// ---------------------------------------------------------------------------
let canvas, ctx;
let simulationNodes = [];
let simulationEdges = [];
let draggedNode = null;

function initGraphCanvas() {
  canvas = document.getElementById("graphCanvas");
  if (!canvas) return;
  ctx = canvas.getContext("2d");

  // Resize canvas to parent
  function resizeCanvas() {
    canvas.width = canvas.parentElement.clientWidth;
    canvas.height = canvas.parentElement.clientHeight;
  }
  window.addEventListener("resize", resizeCanvas);
  resizeCanvas();

  // Mouse interaction for pan, zoom, drag
  let isPanning = false;
  let startX = 0, startY = 0;

  canvas.addEventListener("mousedown", (e) => {
    const rect = canvas.getBoundingClientRect();
    const mouseX = (e.clientX - rect.left - state.graph.transform.x) / state.graph.transform.k;
    const mouseY = (e.clientY - rect.top - state.graph.transform.y) / state.graph.transform.k;

    // Check node drag
    draggedNode = simulationNodes.find((n) => {
      const dx = n.x - mouseX;
      const dy = n.y - mouseY;
      return Math.sqrt(dx * dx + dy * dy) < (n.radius || 20);
    });

    if (!draggedNode) {
      // Check edge click
      const clickedEdge = findEdgeAt(mouseX, mouseY);
      if (clickedEdge) {
        inspectEdgeProvenance(clickedEdge.id);
      } else {
        isPanning = true;
        startX = e.clientX - state.graph.transform.x;
        startY = e.clientY - state.graph.transform.y;
      }
    }
  });

  window.addEventListener("mousemove", (e) => {
    if (draggedNode) {
      const rect = canvas.getBoundingClientRect();
      draggedNode.x = (e.clientX - rect.left - state.graph.transform.x) / state.graph.transform.k;
      draggedNode.y = (e.clientY - rect.top - state.graph.transform.y) / state.graph.transform.k;
    } else if (isPanning) {
      state.graph.transform.x = e.clientX - startX;
      state.graph.transform.y = e.clientY - startY;
    }
  });

  window.addEventListener("mouseup", () => {
    draggedNode = null;
    isPanning = false;
  });

  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    const zoomFactor = e.deltaY < 0 ? 1.1 : 0.9;
    state.graph.transform.k = Math.max(0.3, Math.min(3, state.graph.transform.k * zoomFactor));
  });

  // Toolbar
  document.getElementById("btnZoomIn").addEventListener("click", () => {
    state.graph.transform.k = Math.min(3, state.graph.transform.k * 1.2);
  });
  document.getElementById("btnZoomOut").addEventListener("click", () => {
    state.graph.transform.k = Math.max(0.3, state.graph.transform.k / 1.2);
  });
  document.getElementById("btnResetGraph").addEventListener("click", () => {
    state.graph.transform = { x: canvas.width / 2, y: canvas.height / 2, k: 1 };
  });
  document.getElementById("btnTogglePhysics").addEventListener("click", (e) => {
    state.graph.isPhysicsRunning = !state.graph.isPhysicsRunning;
    e.target.textContent = state.graph.isPhysicsRunning ? "⏸️ Pause Force" : "▶️ Resume Force";
  });

  // Start graph rendering loop
  requestAnimationFrame(graphRenderLoop);
}

async function loadGraphElements() {
  try {
    const res = await fetch("/api/graph/elements");
    if (!res.ok) throw new Error("Failed to fetch graph");
    const data = await res.json();

    state.graph.nodes = data.nodes;
    state.graph.edges = data.edges;

    // Initialize layout positions
    const width = canvas.width || 800;
    const height = canvas.height || 600;
    state.graph.transform = { x: width / 2, y: height / 2, k: 1 };

    const angleStep = (2 * Math.PI) / (data.nodes.length || 1);
    const radius = Math.min(width, height) * 0.35;

    simulationNodes = data.nodes.map((node, i) => {
      const angle = i * angleStep;
      return {
        ...node,
        x: Math.cos(angle) * radius,
        y: Math.sin(angle) * radius,
        vx: 0,
        vy: 0,
        radius: 24,
      };
    });

    const nodeMap = new Map(simulationNodes.map((n) => [n.id, n]));
    simulationEdges = data.edges
      .map((edge) => {
        const sourceNode = nodeMap.get(edge.source);
        const targetNode = nodeMap.get(edge.target);
        if (!sourceNode || !targetNode) return null;
        return {
          ...edge,
          sourceNode,
          targetNode,
        };
      })
      .filter(Boolean);

    // Auto-select first edge for provenance demo
    if (data.edges.length > 0) {
      inspectEdgeProvenance(data.edges[0].id);
    }
  } catch (err) {
    console.error("Graph load error:", err);
  }
}

function findEdgeAt(x, y) {
  for (const edge of simulationEdges) {
    const sx = edge.sourceNode.x;
    const sy = edge.sourceNode.y;
    const tx = edge.targetNode.x;
    const ty = edge.targetNode.y;

    // Distance from point to line segment
    const l2 = (tx - sx) ** 2 + (ty - sy) ** 2;
    if (l2 === 0) continue;
    let t = ((x - sx) * (tx - sx) + (y - sy) * (ty - sy)) / l2;
    t = Math.max(0, Math.min(1, t));
    const projX = sx + t * (tx - sx);
    const projY = sy + t * (ty - sy);
    const dist = Math.hypot(x - projX, y - projY);

    if (dist < 12) return edge;
  }
  return null;
}

function graphRenderLoop() {
  if (canvas && ctx) {
    updatePhysics();
    drawGraph();
  }
  requestAnimationFrame(graphRenderLoop);
}

function updatePhysics() {
  if (!state.graph.isPhysicsRunning) return;

  // Node repulsion
  for (let i = 0; i < simulationNodes.length; i++) {
    for (let j = i + 1; j < simulationNodes.length; j++) {
      const n1 = simulationNodes[i];
      const n2 = simulationNodes[j];
      const dx = n2.x - n1.x;
      const dy = n2.y - n1.y;
      const dist = Math.hypot(dx, dy) || 1;
      if (dist < 220) {
        const force = (220 - dist) / dist * 0.4;
        n1.vx -= dx * force * 0.05;
        n1.vy -= dy * force * 0.05;
        n2.vx += dx * force * 0.05;
        n2.vy += dy * force * 0.05;
      }
    }
  }

  // Edge spring attraction
  for (const edge of simulationEdges) {
    const s = edge.sourceNode;
    const t = edge.targetNode;
    const dx = t.x - s.x;
    const dy = t.y - s.y;
    const dist = Math.hypot(dx, dy) || 1;
    const force = (dist - 140) * 0.02;
    s.vx += dx * force * 0.05;
    s.vy += dy * force * 0.05;
    t.vx -= dx * force * 0.05;
    t.vy -= dy * force * 0.05;
  }

  // Centering gravity and damping
  for (const n of simulationNodes) {
    if (n === draggedNode) continue;
    n.vx += -n.x * 0.005;
    n.vy += -n.y * 0.005;
    n.vx *= 0.85;
    n.vy *= 0.85;
    n.x += n.vx;
    n.y += n.vy;
  }
}

function drawGraph() {
  ctx.clearRect(0, 0, canvas.width, canvas.height);

  ctx.save();
  ctx.translate(state.graph.transform.x, state.graph.transform.y);
  ctx.scale(state.graph.transform.k, state.graph.transform.k);

  // Draw Edges
  for (const edge of simulationEdges) {
    const isSelected = state.graph.selectedEdge === edge.id;
    ctx.strokeStyle = isSelected ? "var(--color-cyan)" : "rgba(255, 255, 255, 0.2)";
    ctx.lineWidth = isSelected ? 3 : 1.5;

    ctx.beginPath();
    ctx.moveTo(edge.sourceNode.x, edge.sourceNode.y);
    ctx.lineTo(edge.targetNode.x, edge.targetNode.y);
    ctx.stroke();

    // Edge Label
    const midX = (edge.sourceNode.x + edge.targetNode.x) / 2;
    const midY = (edge.sourceNode.y + edge.targetNode.y) / 2;

    ctx.fillStyle = isSelected ? "#06b6d4" : "#94a3b8";
    ctx.font = "600 11px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(edge.label, midX, midY - 6);
  }

  // Draw Nodes
  for (const node of simulationNodes) {
    const color = getNodeColor(node.type);

    // Node Glow
    ctx.beginPath();
    ctx.arc(node.x, node.y, node.radius + 4, 0, Math.PI * 2);
    ctx.fillStyle = `${color}22`;
    ctx.fill();

    // Node Circle
    ctx.beginPath();
    ctx.arc(node.x, node.y, node.radius, 0, Math.PI * 2);
    ctx.fillStyle = "#161f33";
    ctx.fill();
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.5;
    ctx.stroke();

    // Node Text
    ctx.fillStyle = "#f8fafc";
    ctx.font = "600 12px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(node.label, node.x, node.y + 4);

    // Node Type subtext
    ctx.fillStyle = "#64748b";
    ctx.font = "500 9px Inter, sans-serif";
    ctx.fillText(node.type, node.x, node.y + node.radius + 14);
  }

  ctx.restore();
}

function getNodeColor(type) {
  const t = (type || "").toLowerCase();
  if (t.includes("drug") || t.includes("substance")) return "#06b6d4";
  if (t.includes("disease")) return "#f43f5e";
  if (t.includes("symptom")) return "#a855f7";
  if (t.includes("gene")) return "#f59e0b";
  return "#6366f1";
}

async function inspectEdgeProvenance(edgeId) {
  state.graph.selectedEdge = edgeId;
  const container = document.getElementById("provenanceContent");
  if (!container) return;

  container.innerHTML = `<div style="text-align: center; color: var(--text-muted); margin-top: 2rem;">Loading provenance chain...</div>`;

  try {
    const res = await fetch(`/api/graph/edge/${edgeId}`);
    if (!res.ok) throw new Error("Failed to fetch provenance");
    const data = await res.json();

    const provList = data.provenance.map((p) => `
      <div style="background: var(--bg-surface); padding: 0.85rem; border-radius: var(--radius-md); border: 1px solid var(--border-glass); margin-bottom: 0.75rem;">
        <div style="display: flex; justify-content: space-between; font-size: 0.74rem; color: var(--text-muted); margin-bottom: 0.4rem;">
          <span style="color: var(--color-cyan); font-family: monospace;">${p.doc_id}</span>
          <span>Attempt ${p.attempt_index}</span>
        </div>
        <div style="font-size: 0.85rem; color: #fff; font-weight: 600; margin-bottom: 0.3rem;">
          ${p.doc_meta?.title || 'PubMed Article'}
        </div>
        <div style="font-size: 0.82rem; line-height: 1.5; color: var(--text-secondary); background: rgba(0,0,0,0.25); padding: 0.5rem; border-radius: 4px;">
          "${p.span_text}"
        </div>
      </div>
    `).join("");

    container.innerHTML = `
      <div style="background: rgba(6, 182, 212, 0.1); border: 1px solid var(--border-active); padding: 0.75rem; border-radius: var(--radius-md); margin-bottom: 1rem;">
        <div style="font-size: 0.72rem; color: var(--color-cyan); text-transform: uppercase; font-weight: 700;">Committed Relation</div>
        <div style="font-size: 0.95rem; font-weight: 700; color: #fff; margin-top: 0.2rem;">
          ${data.predicate_uri}
        </div>
        <div style="font-size: 0.72rem; color: var(--text-muted); font-family: monospace; word-break: break-all; margin-top: 0.2rem;">
          ${data.edge_id}
        </div>
      </div>

      <div class="confidence-meter">
        <span style="font-size: 0.78rem; font-weight: 600; color: var(--text-secondary);">Confidence:</span>
        <div class="meter-bar">
          <div class="meter-fill" style="width: ${Math.round(data.confidence * 100)}%;"></div>
        </div>
        <span style="font-size: 0.85rem; font-weight: 700; color: var(--color-success);">${Math.round(data.confidence * 100)}%</span>
      </div>

      <div style="font-size: 0.78rem; font-weight: 700; text-transform: uppercase; color: var(--text-muted); margin: 1rem 0 0.5rem 0;">
        Source Provenance (${data.provenance.length} Citations)
      </div>
      ${provList}
    `;
  } catch (err) {
    console.error("Provenance load error:", err);
    container.innerHTML = `<div style="color: var(--color-danger); font-size: 0.85rem;">Failed to load provenance for ${edgeId}</div>`;
  }
}

// ---------------------------------------------------------------------------
// TAB 3: Constraint Verifier Playground (FR-5)
// ---------------------------------------------------------------------------
function initVerifierPlayground() {
  const btnRun = document.getElementById("btnRunVerify");
  if (btnRun) {
    btnRun.addEventListener("click", runVerificationTest);
  }

  // Presets
  const presets = {
    valid_treats: {
      subj: "Metformin",
      subjType: "Drug",
      pred: "treats",
      obj: "Diabetes",
      objType: "Disease",
    },
    invalid_domain: {
      subj: "Diabetes",
      subjType: "Disease",
      pred: "treats",
      obj: "Metformin",
      objType: "Drug",
    },
    valid_causes: {
      subj: "Aspirin",
      subjType: "Drug",
      pred: "causes",
      obj: "Gastrointestinal Bleeding",
      objType: "Disease",
    },
    invalid_range: {
      subj: "Lisinopril",
      subjType: "Drug",
      pred: "treats",
      obj: "BRCA1",
      objType: "Gene",
    },
  };

  document.querySelectorAll(".preset-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      const p = presets[btn.dataset.preset];
      if (p) {
        document.getElementById("verifySubj").value = p.subj;
        document.getElementById("verifySubjType").value = p.subjType;
        document.getElementById("verifyPred").value = p.pred;
        document.getElementById("verifyObj").value = p.obj;
        document.getElementById("verifyObjType").value = p.objType;
        runVerificationTest();
      }
    });
  });
}

async function runVerificationTest() {
  const subj = document.getElementById("verifySubj").value.trim() || "Aspirin";
  const subjType = document.getElementById("verifySubjType").value;
  const pred = document.getElementById("verifyPred").value;
  const obj = document.getElementById("verifyObj").value.trim() || "Headache";
  const objType = document.getElementById("verifyObjType").value;

  const payload = {
    schema_name: "umls",
    subject_surface: subj,
    subject_type: subjType,
    predicate_surface: pred,
    object_surface: obj,
    object_type: objType,
  };

  const box = document.getElementById("verdictBox");
  box.className = "verdict-box show";
  box.innerHTML = `<div style="text-align: center; color: var(--text-muted);">Evaluating against UMLS Semantic Network rules...</div>`;

  try {
    const res = await fetch("/api/verify/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) throw new Error("Verification failed");
    const data = await res.json();

    const isPass = data.decision === "pass";
    box.className = `verdict-box show ${isPass ? 'pass' : 'fail'}`;

    box.innerHTML = `
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.5rem;">
        <span style="font-size: 1rem; font-weight: 800; color: ${isPass ? 'var(--color-success)' : 'var(--color-danger)'};">
          ${isPass ? '✅ VERIFIED PASS' : '❌ VERIFICATION FAILED'}
        </span>
        ${data.reason_code ? `<span class="badge" style="background: rgba(239, 68, 68, 0.2); color: #f87171; border: 1px solid #ef4444;">${data.reason_code}</span>` : ''}
      </div>
      <div style="font-size: 0.88rem; color: #fff; margin-bottom: 0.3rem;">
        ${data.detail}
      </div>
      <div style="font-size: 0.74rem; color: var(--text-muted); margin-top: 0.5rem; font-family: monospace;">
        Verifier: ${data.verifier_id} | Calibrated Score: ${(data.score ?? 1.0).toFixed(2)}
      </div>
    `;
  } catch (err) {
    console.error("Verification test error:", err);
    box.className = "verdict-box show fail";
    box.innerHTML = `<div style="color: var(--color-danger);">Network error testing constraints.</div>`;
  }
}

async function loadConstraintRules() {
  const container = document.getElementById("rulesListContainer");
  if (!container) return;

  try {
    const res = await fetch("/api/verify/rules?schema_name=umls");
    if (!res.ok) throw new Error("Failed to load rules");
    const data = await res.json();

    container.innerHTML = data.shapes.map((s) => `
      <div style="background: var(--bg-surface); padding: 0.75rem; border-radius: var(--radius-sm); border: 1px solid var(--border-glass);">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.25rem;">
          <span style="font-size: 0.82rem; font-weight: 700; color: var(--color-cyan);">${s.targetRelation} (${s.constraint})</span>
          <span class="badge badge-pending" style="font-size: 0.65rem;">${s.reason_code}</span>
        </div>
        <div style="font-size: 0.75rem; color: var(--text-secondary);">
          Allowed types: <span style="color: #fff;">${s.allowedTypes.join(", ") || 'Any'}</span>
        </div>
      </div>
    `).join("");
  } catch (err) {
    console.error("Rules load error:", err);
  }
}

// ---------------------------------------------------------------------------
// TAB 4: System Tables & Pipeline Status
// ---------------------------------------------------------------------------
async function loadPipelineStatus() {
  const grid = document.getElementById("tablesGrid");
  if (!grid) return;

  grid.innerHTML = `<div style="color: var(--text-muted);">Fetching table status...</div>`;

  try {
    const res = await fetch("/api/pipeline/status");
    if (!res.ok) throw new Error("Failed to fetch pipeline status");
    const data = await res.json();

    grid.innerHTML = data.tables.map((t) => `
      <div class="table-card">
        <div style="display: flex; justify-content: space-between; align-items: center;">
          <span style="font-size: 0.95rem; font-weight: 700; color: #fff;">${t.filename}</span>
          <span class="badge ${t.exists ? 'badge-adjudicated' : 'badge-pending'}">
            ${t.exists ? 'Append-Only' : 'Missing'}
          </span>
        </div>
        <div class="table-count-badge">${t.row_count} <span style="font-size: 0.8rem; font-weight: 500; color: var(--text-muted);">records</span></div>
        <p style="font-size: 0.8rem; color: var(--text-secondary); line-height: 1.4;">
          ${t.description}
        </p>
        <div style="font-size: 0.72rem; color: var(--text-muted); margin-top: 0.6rem; font-family: monospace;">
          Size: ${(t.size_bytes / 1024).toFixed(1)} KB
        </div>
      </div>
    `).join("");
  } catch (err) {
    console.error("Pipeline status error:", err);
    grid.innerHTML = `<div style="color: var(--color-danger);">Failed to load pipeline status.</div>`;
  }
}
