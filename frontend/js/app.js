/**
 * VeriKG Medical Evidence & Knowledge Graph Workbench
 * Clinical curation logic, interactive graph explorer, and UMLS constraint validator.
 */

const state = {
  currentTab: "review",
  queueItems: [],
  currentIndex: 0,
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
// Lifecycle & Initialization
// ---------------------------------------------------------------------------
document.addEventListener("DOMContentLoaded", () => {
  initNavigation();
  initStopwatch();
  initStepper();
  initAdjudicationForm();
  initVerifierPlayground();
  initGraphCanvas();

  loadReviewQueue();
});

// ---------------------------------------------------------------------------
// Navigation Tabs
// ---------------------------------------------------------------------------
function initNavigation() {
  document.querySelectorAll(".nav-tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      switchTab(tab.dataset.tab);
    });
  });
}

function switchTab(tabId) {
  state.currentTab = tabId;

  document.querySelectorAll(".nav-tab").forEach((btn) => {
    btn.classList.toggle("active", btn.dataset.tab === tabId);
  });

  document.querySelectorAll(".tab-pane").forEach((pane) => {
    pane.classList.toggle("active", pane.id === `tab-${tabId}`);
  });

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
// Stepper Navigation (Previous / Next / Quick Select)
// ---------------------------------------------------------------------------
function initStepper() {
  const btnPrev = document.getElementById("btnPrevCandidate");
  const btnNext = document.getElementById("btnNextCandidate");
  const selectQuick = document.getElementById("quickCandidateSelect");

  if (btnPrev) {
    btnPrev.addEventListener("click", () => {
      if (state.currentIndex > 0) {
        selectCandidateByIndex(state.currentIndex - 1);
      }
    });
  }

  if (btnNext) {
    btnNext.addEventListener("click", () => {
      if (state.currentIndex < state.queueItems.length - 1) {
        selectCandidateByIndex(state.currentIndex + 1);
      }
    });
  }

  if (selectQuick) {
    selectQuick.addEventListener("change", (e) => {
      const idx = parseInt(e.target.value, 10);
      if (!isNaN(idx) && idx >= 0 && idx < state.queueItems.length) {
        selectCandidateByIndex(idx);
      }
    });
  }
}

function selectCandidateByIndex(index) {
  if (index < 0 || index >= state.queueItems.length) return;
  state.currentIndex = index;
  selectCandidate(state.queueItems[index]);
}

// ---------------------------------------------------------------------------
// Stopwatch Timer (FR-9.3)
// ---------------------------------------------------------------------------
function initStopwatch() {
  const btnPause = document.getElementById("btnPauseTimer");
  const btnReset = document.getElementById("btnResetTimer");

  if (btnPause) {
    btnPause.addEventListener("click", () => {
      if (state.stopwatch.isRunning) {
        pauseTimer();
        btnPause.textContent = "▶";
      } else {
        startTimer();
        btnPause.textContent = "⏸";
      }
    });
  }

  if (btnReset) {
    btnReset.addEventListener("click", () => {
      resetTimer();
    });
  }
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
  const btn = document.getElementById("btnPauseTimer");
  if (btn) btn.textContent = "⏸";
}

function updateTimerDisplay() {
  const mins = Math.floor(state.stopwatch.seconds / 60);
  const secs = state.stopwatch.seconds % 60;
  const formatted = `${String(mins).padStart(2, "0")}:${String(secs).padStart(2, "0")}`;
  const el = document.getElementById("stopwatchDisplay");
  if (el) el.textContent = formatted;
}

// ---------------------------------------------------------------------------
// Clinical Review Queue (FR-9)
// ---------------------------------------------------------------------------
async function loadReviewQueue() {
  try {
    const res = await fetch("/api/review/queue");
    if (!res.ok) throw new Error("Failed to load queue");
    const data = await res.json();
    state.queueItems = data;

    populateQuickSelect();

    if (data.length > 0) {
      selectCandidateByIndex(state.currentIndex);
    }
  } catch (err) {
    console.error("Queue load error:", err);
  }
}

function populateQuickSelect() {
  const selectEl = document.getElementById("quickCandidateSelect");
  if (!selectEl) return;
  selectEl.innerHTML = "";

  state.queueItems.forEach((cand, idx) => {
    const opt = document.createElement("option");
    opt.value = idx;
    opt.textContent = `${idx + 1}. ${cand.subject.surface} → ${cand.predicate.surface} → ${cand.object.surface}${cand.is_adjudicated ? ' (✓ Adjudicated)' : ''}`;
    selectEl.appendChild(opt);
  });
}

function selectCandidate(cand) {
  state.selectedCandidate = cand;
  resetTimer();

  // Update Stepper Counter & Dropdown
  const stepperCounter = document.getElementById("stepperCounter");
  if (stepperCounter) {
    stepperCounter.textContent = `Citation ${state.currentIndex + 1} of ${state.queueItems.length}`;
  }
  const quickSelect = document.getElementById("quickCandidateSelect");
  if (quickSelect) {
    quickSelect.value = state.currentIndex;
  }

  // Reset Adjudication Choices
  state.adjudication.grounded = null;
  state.adjudication.correct = null;
  document.querySelectorAll("#groupGrounded .choice-chip").forEach((b) => b.classList.remove("selected"));
  document.querySelectorAll("#groupCorrect .choice-chip").forEach((b) => b.classList.remove("selected"));

  // Document Badges & Title
  const pmid = cand.doc_external_id || (cand.doc_id ? cand.doc_id.replace("doc:pubmed:", "") : "31089853");
  document.getElementById("docIdBadge").textContent = `PMID: ${pmid}`;

  const title = cand.doc_meta?.title || (
    pmid === "31089853" ? "Metformin in the treatment of Type 2 Diabetes" :
    pmid === "29432849" ? "Antiplatelet therapy with Aspirin in Cardiovascular Disease" :
    "ACE inhibitors in arterial hypertension management"
  );
  document.getElementById("docTitleHeading").textContent = title;

  const statusHeader = document.getElementById("statusBadgeHeader");
  if (cand.attempt_index > 0) {
    statusHeader.textContent = `Retried (Attempt ${cand.attempt_index})`;
    statusHeader.className = "step-indicator pass";
  } else if (cand.is_adjudicated) {
    statusHeader.textContent = "Adjudicated";
    statusHeader.className = "step-indicator pass";
  } else {
    statusHeader.textContent = "Attempt 0";
    statusHeader.className = "step-indicator fail";
  }

  // Render Highlighted Passage
  renderHighlightedPassage(cand);

  // Triple Cards
  document.getElementById("subjectSurface").textContent = cand.subject.surface;
  document.getElementById("subjectUri").textContent = cand.subject.uri || "UMLS:C0000000";
  document.getElementById("subjectType").textContent = cand.subject.type || "Pharmacologic Substance";

  document.getElementById("predicateSurface").textContent = cand.predicate.surface;

  document.getElementById("objectSurface").textContent = cand.object.surface;
  document.getElementById("objectUri").textContent = cand.object.uri || "UMLS:C0000001";
  document.getElementById("objectType").textContent = cand.object.type || "Disease or Syndrome";

  const matchEl = document.getElementById("spanMatchBadge");
  if (matchEl) {
    matchEl.textContent = `Evidence Match: ${(cand.span_match_score ?? 1.0).toFixed(2)}`;
  }

  // Render Verification Audit Trail
  renderVerificationAudit(cand);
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
}

function renderVerificationAudit(cand) {
  const container = document.getElementById("trajectoryContainer");
  container.innerHTML = "";

  const traj = cand.trajectory || [];
  if (traj.length === 0) {
    container.innerHTML = `
      <div class="audit-step">
        <span class="step-indicator pass">PASS</span>
        <div class="audit-details">
          <div class="audit-text">Initial Extraction (Attempt 0)</div>
          <div class="audit-feedback">Extracted triple satisfies UMLS domain and range constraints on first pass.</div>
        </div>
      </div>
    `;
    return;
  }

  traj.forEach((step) => {
    const hasFail = step.verdicts.some((v) => v.decision === "fail");
    const failReason = step.triggering_reason || step.verdicts.find((v) => v.reason_code)?.reason_code;

    const stepEl = document.createElement("div");
    stepEl.className = "audit-step";
    stepEl.innerHTML = `
      <span class="step-indicator ${hasFail ? 'fail' : 'pass'}">${hasFail ? 'VIOLATION' : 'PASS'}</span>
      <div class="audit-details">
        <div class="audit-text">
          Attempt ${step.attempt_index}: ${step.subject.surface} → ${step.predicate.surface} → ${step.object.surface}
          ${hasFail ? `<span style="color: var(--med-red); font-size: 0.75rem; margin-left: 0.5rem; font-family: var(--font-mono);">[${failReason}]</span>` : ''}
        </div>
        <div class="audit-feedback">
          ${hasFail
            ? `Schema validator emitted ${failReason}. Prompt conditioned with constraint for targeted re-extraction.`
            : 'Candidate triple passed all NLI detector and UMLS schema validator gates.'}
        </div>
      </div>
    `;
    container.appendChild(stepEl);
  });
}

function initAdjudicationForm() {
  document.querySelectorAll("#groupGrounded .choice-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#groupGrounded .choice-chip").forEach((b) => b.classList.remove("selected"));
      btn.classList.add("selected");
      state.adjudication.grounded = btn.dataset.value;
    });
  });

  document.querySelectorAll("#groupCorrect .choice-chip").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll("#groupCorrect .choice-chip").forEach((b) => b.classList.remove("selected"));
      btn.classList.add("selected");
      state.adjudication.correct = btn.dataset.value;
    });
  });

  const btnSubmit = document.getElementById("btnSubmitAdjudication");
  if (btnSubmit) {
    btnSubmit.addEventListener("click", submitAdjudication);
  }
}

async function submitAdjudication() {
  const cand = state.selectedCandidate;
  if (!cand) return;

  if (!state.adjudication.grounded) {
    alert("Please rate whether the relation is grounded in the cited text.");
    return;
  }
  if (!state.adjudication.correct) {
    alert("Please rate clinical factuality per medical knowledge.");
    return;
  }

  const reviewerId = document.getElementById("reviewerIdInput").value.trim() || "Dr. Sanket Kolhe";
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

    if (!res.ok) throw new Error("Submission error");

    cand.is_adjudicated = true;
    populateQuickSelect();

    const btn = document.getElementById("btnSubmitAdjudication");
    const origText = btn.textContent;
    btn.textContent = `Adjudication Committed (${payload.review_duration_seconds}s)`;
    btn.style.background = "var(--med-green)";

    setTimeout(() => {
      btn.textContent = origText;
      btn.style.background = "";

      // Move to next candidate in stepper
      if (state.currentIndex < state.queueItems.length - 1) {
        selectCandidateByIndex(state.currentIndex + 1);
      }
    }, 900);

  } catch (err) {
    console.error("Adjudication submission error:", err);
    alert("Failed to save adjudication");
  }
}

// ---------------------------------------------------------------------------
// Knowledge Graph Explorer (FR-10.2)
// ---------------------------------------------------------------------------
let canvas, ctx;
let simulationNodes = [];
let simulationEdges = [];
let draggedNode = null;

function initGraphCanvas() {
  canvas = document.getElementById("graphCanvas");
  if (!canvas) return;
  ctx = canvas.getContext("2d");

  function resizeCanvas() {
    canvas.width = canvas.parentElement.clientWidth;
    canvas.height = canvas.parentElement.clientHeight;
  }
  window.addEventListener("resize", resizeCanvas);
  resizeCanvas();

  let isPanning = false;
  let startX = 0, startY = 0;

  canvas.addEventListener("mousedown", (e) => {
    const rect = canvas.getBoundingClientRect();
    const mouseX = (e.clientX - rect.left - state.graph.transform.x) / state.graph.transform.k;
    const mouseY = (e.clientY - rect.top - state.graph.transform.y) / state.graph.transform.k;

    draggedNode = simulationNodes.find((n) => {
      const dx = n.x - mouseX;
      const dy = n.y - mouseY;
      return Math.sqrt(dx * dx + dy * dy) < (n.radius || 20);
    });

    if (!draggedNode) {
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
    const zoomFactor = e.deltaY < 0 ? 1.08 : 0.92;
    state.graph.transform.k = Math.max(0.4, Math.min(2.5, state.graph.transform.k * zoomFactor));
  });

  document.getElementById("btnZoomIn").addEventListener("click", () => {
    state.graph.transform.k = Math.min(2.5, state.graph.transform.k * 1.2);
  });
  document.getElementById("btnZoomOut").addEventListener("click", () => {
    state.graph.transform.k = Math.max(0.4, state.graph.transform.k / 1.2);
  });
  document.getElementById("btnResetGraph").addEventListener("click", () => {
    state.graph.transform = { x: canvas.width / 2, y: canvas.height / 2, k: 1 };
  });
  document.getElementById("btnTogglePhysics").addEventListener("click", (e) => {
    state.graph.isPhysicsRunning = !state.graph.isPhysicsRunning;
    e.target.textContent = state.graph.isPhysicsRunning ? "Pause" : "Resume";
  });

  requestAnimationFrame(graphRenderLoop);
}

async function loadGraphElements() {
  try {
    const res = await fetch("/api/graph/elements");
    if (!res.ok) throw new Error("Graph load failure");
    const data = await res.json();

    state.graph.nodes = data.nodes;
    state.graph.edges = data.edges;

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

    if (data.edges.length > 0) {
      inspectEdgeProvenance(data.edges[0].id);
    }
  } catch (err) {
    console.error("Graph fetch error:", err);
  }
}

function findEdgeAt(x, y) {
  for (const edge of simulationEdges) {
    const sx = edge.sourceNode.x;
    const sy = edge.sourceNode.y;
    const tx = edge.targetNode.x;
    const ty = edge.targetNode.y;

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

  for (let i = 0; i < simulationNodes.length; i++) {
    for (let j = i + 1; j < simulationNodes.length; j++) {
      const n1 = simulationNodes[i];
      const n2 = simulationNodes[j];
      const dx = n2.x - n1.x;
      const dy = n2.y - n1.y;
      const dist = Math.hypot(dx, dy) || 1;
      if (dist < 200) {
        const force = (200 - dist) / dist * 0.35;
        n1.vx -= dx * force * 0.05;
        n1.vy -= dy * force * 0.05;
        n2.vx += dx * force * 0.05;
        n2.vy += dy * force * 0.05;
      }
    }
  }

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

  // Edges
  for (const edge of simulationEdges) {
    const isSelected = state.graph.selectedEdge === edge.id;
    ctx.strokeStyle = isSelected ? "#0284c7" : "#cbd5e1";
    ctx.lineWidth = isSelected ? 3 : 1.5;

    ctx.beginPath();
    ctx.moveTo(edge.sourceNode.x, edge.sourceNode.y);
    ctx.lineTo(edge.targetNode.x, edge.targetNode.y);
    ctx.stroke();

    const midX = (edge.sourceNode.x + edge.targetNode.x) / 2;
    const midY = (edge.sourceNode.y + edge.targetNode.y) / 2;

    ctx.fillStyle = isSelected ? "#0284c7" : "#475569";
    ctx.font = "600 11px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(edge.label, midX, midY - 6);
  }

  // Nodes
  for (const node of simulationNodes) {
    const color = getNodeColor(node.type);

    ctx.beginPath();
    ctx.arc(node.x, node.y, node.radius, 0, Math.PI * 2);
    ctx.fillStyle = "#ffffff";
    ctx.fill();
    ctx.strokeStyle = color;
    ctx.lineWidth = 2.5;
    ctx.stroke();

    ctx.fillStyle = "#0f172a";
    ctx.font = "600 12px Inter, sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(node.label, node.x, node.y + 4);
  }

  ctx.restore();
}

function getNodeColor(type) {
  const t = (type || "").toLowerCase();
  if (t.includes("drug") || t.includes("substance")) return "#0284c7"; // Medical Blue
  if (t.includes("disease")) return "#dc2626"; // Crimson
  if (t.includes("symptom")) return "#7c3aed"; // Purple
  if (t.includes("gene")) return "#d97706"; // Amber
  return "#0f766e"; // Teal
}

async function inspectEdgeProvenance(edgeId) {
  state.graph.selectedEdge = edgeId;
  const container = document.getElementById("provenanceContent");
  if (!container) return;

  container.innerHTML = `<div style="color: var(--text-muted); font-size: 0.85rem; text-align: center; margin-top: 2rem;">Loading provenance...</div>`;

  try {
    const res = await fetch(`/api/graph/edge/${edgeId}`);
    if (!res.ok) throw new Error("Provenance error");
    const data = await res.json();

    const provList = data.provenance.map((p) => `
      <div style="background: var(--bg-card-subtle); padding: 0.85rem; border-radius: var(--radius-md); border: 1px solid var(--border-light); margin-bottom: 0.75rem;">
        <div style="display: flex; justify-content: space-between; font-size: 0.75rem; color: var(--text-muted); margin-bottom: 0.4rem;">
          <span style="font-family: var(--font-mono); color: var(--med-blue); font-weight: 600;">${p.doc_id}</span>
          <span>Attempt ${p.attempt_index}</span>
        </div>
        <div style="font-size: 0.88rem; font-weight: 600; color: var(--text-title); margin-bottom: 0.4rem;">
          ${p.doc_meta?.title || 'PubMed Clinical Study'}
        </div>
        <div style="font-size: 0.82rem; line-height: 1.5; color: var(--text-body); padding: 0.5rem; background: #fff; border: 1px solid var(--border-light); border-radius: 4px;">
          "${p.span_text}"
        </div>
      </div>
    `).join("");

    container.innerHTML = `
      <div style="padding: 1rem; background: var(--bg-card-subtle); border-radius: var(--radius-md); border: 1px solid var(--border-light); margin-bottom: 1rem;">
        <div style="font-size: 0.72rem; color: var(--text-muted); text-transform: uppercase; font-weight: 700;">Relation</div>
        <div style="font-size: 1rem; font-weight: 700; color: var(--text-title); margin-top: 0.2rem;">
          ${data.predicate_uri}
        </div>
        <div style="font-size: 0.75rem; color: var(--text-muted); font-family: var(--font-mono); word-break: break-all; margin-top: 0.2rem;">
          ${data.edge_id}
        </div>
        <div style="font-size: 0.85rem; font-weight: 700; color: var(--med-green); margin-top: 0.5rem;">
          Verification Confidence: ${Math.round(data.confidence * 100)}%
        </div>
      </div>

      <div style="font-size: 0.75rem; font-weight: 700; text-transform: uppercase; color: var(--text-muted); margin: 1rem 0 0.5rem 0;">
        Source Citations (${data.provenance.length})
      </div>
      ${provList}
    `;
  } catch (err) {
    container.innerHTML = `<div style="color: var(--med-red); font-size: 0.85rem;">Failed to load provenance.</div>`;
  }
}

// ---------------------------------------------------------------------------
// Constraint Verifier Playground (FR-5)
// ---------------------------------------------------------------------------
function initVerifierPlayground() {
  const btnRun = document.getElementById("btnRunVerify");
  if (btnRun) {
    btnRun.addEventListener("click", runVerificationTest);
  }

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

  document.querySelectorAll(".preset-chip").forEach((btn) => {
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
  box.className = "result-card show";
  box.innerHTML = `<div style="color: var(--text-muted); font-size: 0.85rem;">Checking UMLS Semantic Network rules...</div>`;

  try {
    const res = await fetch("/api/verify/test", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });

    if (!res.ok) throw new Error("Verification failed");
    const data = await res.json();

    const isPass = data.decision === "pass";
    box.className = `result-card show ${isPass ? 'pass' : 'fail'}`;

    box.innerHTML = `
      <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.4rem;">
        <span style="font-weight: 700; font-size: 0.95rem; color: ${isPass ? 'var(--med-green)' : 'var(--med-red)'};">
          ${isPass ? '✓ VERIFIED PASS' : '✗ CONSTRAINT VIOLATION'}
        </span>
        ${data.reason_code ? `<span class="step-indicator fail">${data.reason_code}</span>` : ''}
      </div>
      <div style="font-size: 0.85rem; color: var(--text-title); line-height: 1.5;">
        ${data.detail}
      </div>
    `;
  } catch (err) {
    box.className = "result-card show fail";
    box.innerHTML = `<div style="color: var(--med-red); font-size: 0.85rem;">Evaluation error.</div>`;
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
      <div style="background: var(--bg-card-subtle); padding: 0.75rem; border-radius: var(--radius-md); border: 1px solid var(--border-light);">
        <div style="display: flex; justify-content: space-between; align-items: center; margin-bottom: 0.2rem;">
          <span style="font-size: 0.82rem; font-weight: 700; font-family: var(--font-mono); color: var(--med-blue-dark);">${s.targetRelation} (${s.constraint})</span>
          <span class="step-indicator fail" style="font-size: 0.65rem;">${s.reason_code}</span>
        </div>
        <div style="font-size: 0.75rem; color: var(--text-muted);">
          Allowed Semantic Types: <span style="color: var(--text-title); font-weight: 600;">${s.allowedTypes.join(", ") || 'Any'}</span>
        </div>
      </div>
    `).join("");
  } catch (err) {
    console.error("Rules fetch error:", err);
  }
}

// ---------------------------------------------------------------------------
// Pipeline Registry Status (Tab 4)
// ---------------------------------------------------------------------------
async function loadPipelineStatus() {
  const grid = document.getElementById("tablesGrid");
  if (!grid) return;

  grid.innerHTML = `<div style="color: var(--text-muted); font-size: 0.85rem;">Loading data registry...</div>`;

  try {
    const res = await fetch("/api/pipeline/status");
    if (!res.ok) throw new Error("Status fetch error");
    const data = await res.json();

    grid.innerHTML = data.tables.map((t) => `
      <div class="registry-card">
        <div style="display: flex; justify-content: space-between; align-items: center;">
          <span class="registry-title">${t.filename}</span>
          <span class="step-indicator pass">Append-Only</span>
        </div>
        <div class="registry-count">${t.row_count} <span style="font-size: 0.85rem; font-weight: 500; color: var(--text-muted);">records</span></div>
        <p class="registry-desc">${t.description}</p>
      </div>
    `).join("");
  } catch (err) {
    console.error("Pipeline fetch error:", err);
  }
}
