(() => {
  "use strict";

  const OP_SYMBOL = { "=": "=", "+": "+", "-": "−", x: "×", "/": "÷", "×": "×", "÷": "÷", "*": "×" };

  const state = {
    puzzles: [],
    currentRaw: null,
    manualGrid: [],
    selectedCell: null, // [r, c]
    lastResults: {},
    activeTrack: "dpll",
    trace: [],
    traceIndex: 0,
    timerId: null,
  };

  const el = {
    puzzleSelect: document.getElementById("puzzleSelect"),
    puzzleMetaBadge: document.getElementById("puzzleMetaBadge"),
    kenkenBoard: document.getElementById("kenkenBoard"),
    statusBanner: document.getElementById("statusBanner"),
    btnClearGrid: document.getElementById("btnClearGrid"),
    btnCheckManual: document.getElementById("btnCheckManual"),
    btnSolve: document.getElementById("btnSolve"),
    solverSelect: document.getElementById("solverSelect"),
    encodingSelect: document.getElementById("encodingSelect"),
    modeSelect: document.getElementById("modeSelect"),
    pureLiteralCheck: document.getElementById("pureLiteralCheck"),
    tabReplayDpll: document.getElementById("tabReplayDpll"),
    tabReplayBt: document.getElementById("tabReplayBt"),
    btnResetTrace: document.getElementById("btnResetTrace"),
    btnPrevStep: document.getElementById("btnPrevStep"),
    btnPlayPause: document.getElementById("btnPlayPause"),
    iconPlay: document.getElementById("iconPlay"),
    iconPause: document.getElementById("iconPause"),
    btnNextStep: document.getElementById("btnNextStep"),
    traceSlider: document.getElementById("traceSlider"),
    stepCounter: document.getElementById("stepCounter"),
    speedSelect: document.getElementById("speedSelect"),
    activeStepDetail: document.getElementById("activeStepDetail"),
    metricsBody: document.getElementById("metricsBody"),
    traceLog: document.getElementById("traceLog"),
    traceTruncatedNote: document.getElementById("traceTruncatedNote"),
    jsonEditor: document.getElementById("jsonEditor"),
    btnValidateJson: document.getElementById("btnValidateJson"),
    btnApplyJson: document.getElementById("btnApplyJson"),
    jsonStatusLabel: document.getElementById("jsonStatusLabel"),
    jsonErrorBox: document.getElementById("jsonErrorBox"),
    checkerSummary: document.getElementById("checkerSummary"),
    checkerBody: document.getElementById("checkerBody"),
  };

  function setBanner(html, tone = "") {
    el.statusBanner.className = "status-strip" + (tone ? ` ${tone}` : "");
    el.statusBanner.innerHTML = html;
  }

  function makeEmptyGrid(n) {
    return Array.from({ length: n }, () => Array(n).fill(0));
  }

  function buildCellCageLookup(raw) {
    const n = Number(raw?.size) || 3;
    const owner = Array.from({ length: n }, () => Array(n).fill(-1));
    const headCell = new Map();
    const cages = Array.isArray(raw?.cages) ? raw.cages : [];
    cages.forEach((cage, idx) => {
      if (!Array.isArray(cage.cells)) return;
      let best = null;
      cage.cells.forEach((pair) => {
        if (!Array.isArray(pair) || pair.length !== 2) return;
        const [r, c] = pair;
        if (r >= 0 && r < n && c >= 0 && c < n) {
          owner[r][c] = idx;
          if (!best || r < best[0] || (r === best[0] && c < best[1])) {
            best = [r, c];
          }
        }
      });
      if (best) headCell.set(`${best[0]},${best[1]}`, cage);
    });
    return { n, owner, headCell };
  }

  function renderBoard(gridToShow = null, highlight = null) {
    const raw = state.currentRaw;
    if (!raw || !raw.size) {
      el.kenkenBoard.innerHTML = "";
      return;
    }
    const { n, owner, headCell } = buildCellCageLookup(raw);
    const cellPx = n <= 3 ? 96 : n === 4 ? 80 : n === 5 ? 68 : 58;
    el.kenkenBoard.style.gridTemplateColumns = `repeat(${n}, ${cellPx}px)`;
    el.kenkenBoard.style.gridTemplateRows = `repeat(${n}, ${cellPx}px)`;
    el.kenkenBoard.innerHTML = "";

    const grid = gridToShow || state.manualGrid;

    for (let r = 0; r < n; r++) {
      for (let c = 0; c < n; c++) {
        const cellDiv = document.createElement("div");
        cellDiv.className = "kk-cell";
        cellDiv.setAttribute("role", "gridcell");
        cellDiv.tabIndex = 0;

        const curCage = owner[r][c];
        if (r === 0 || owner[r - 1][c] !== curCage) cellDiv.classList.add("cage-top");
        if (c === 0 || owner[r][c - 1] !== curCage) cellDiv.classList.add("cage-left");
        if (r === n - 1 || owner[r + 1][c] !== curCage) cellDiv.classList.add("cage-bottom");
        if (c === n - 1 || owner[r][c + 1] !== curCage) cellDiv.classList.add("cage-right");

        if (state.selectedCell && state.selectedCell[0] === r && state.selectedCell[1] === c) {
          cellDiv.classList.add("is-selected");
        }
        if (highlight && highlight.cell && highlight.cell[0] === r && highlight.cell[1] === c) {
          cellDiv.classList.add(`hl-${highlight.kind}`);
        } else if (highlight && highlight.kind === "solution") {
          cellDiv.classList.add("hl-solution");
        }

        const cageMeta = headCell.get(`${r},${c}`);
        if (cageMeta) {
          const badge = document.createElement("span");
          badge.className = "kk-cage-label";
          const sym = OP_SYMBOL[cageMeta.op] || cageMeta.op;
          badge.textContent = cageMeta.op === "=" ? `${cageMeta.target}` : `${cageMeta.target}${sym}`;
          cellDiv.appendChild(badge);
        }

        const val = grid?.[r]?.[c] ?? 0;
        const valSpan = document.createElement("span");
        valSpan.className = "kk-cell-value" + (val === 0 ? " is-empty" : "");
        valSpan.textContent = val === 0 ? "0" : String(val);
        cellDiv.appendChild(valSpan);

        cellDiv.addEventListener("click", () => {
          state.selectedCell = [r, c];
          renderBoard(gridToShow, highlight);
        });

        el.kenkenBoard.appendChild(cellDiv);
      }
    }
  }

  function loadPuzzleObject(raw, metaLabel = "") {
    state.currentRaw = raw;
    const n = Number(raw?.size) || 3;
    state.manualGrid = makeEmptyGrid(n);
    state.selectedCell = null;
    state.lastResults = {};
    resetTraceUI();
    renderBoard(state.manualGrid);
    renderMetrics({});
    renderVerification(null);
    el.jsonEditor.value = JSON.stringify(raw, null, 2);
    el.jsonErrorBox.classList.add("hidden");
    el.puzzleMetaBadge.textContent = metaLabel || `${n}×${n} | ${(raw.cages || []).length} cages`;
  }

  function stopPlayback() {
    if (state.timerId !== null) {
      clearInterval(state.timerId);
      state.timerId = null;
    }
    el.iconPlay.classList.remove("hidden");
    el.iconPause.classList.add("hidden");
  }

  function resetTraceUI() {
    stopPlayback();
    state.trace = [];
    state.traceIndex = 0;
    el.traceSlider.min = "0";
    el.traceSlider.max = "0";
    el.traceSlider.value = "0";
    el.traceSlider.disabled = true;
    el.btnResetTrace.disabled = true;
    el.btnPrevStep.disabled = true;
    el.btnPlayPause.disabled = true;
    el.btnNextStep.disabled = true;
    el.stepCounter.textContent = "0 / 0";
    el.activeStepDetail.textContent = "Chưa có dữ liệu trace.";
    el.traceLog.innerHTML = "";
    el.traceTruncatedNote.textContent = "";
  }

  function applyTraceStep(index) {
    if (!state.trace.length) return;
    const clamped = Math.max(0, Math.min(index, state.trace.length - 1));
    state.traceIndex = clamped;
    const ev = state.trace[clamped];

    el.traceSlider.value = String(clamped);
    el.stepCounter.textContent = `${clamped + 1} / ${state.trace.length}`;
    el.activeStepDetail.textContent = `[Bước ${ev.step} | Depth ${ev.depth} | ${ev.kind.toUpperCase()}] ${ev.detail}`;

    // Reconstruct latest grid snapshot up to clamped index if current event didn't carry one
    let gridSnap = ev.grid;
    if (!gridSnap) {
      for (let i = clamped; i >= 0; i--) {
        if (state.trace[i].grid) {
          gridSnap = state.trace[i].grid;
          break;
        }
      }
    }
    if (gridSnap) {
      state.manualGrid = gridSnap.map((row) => row.slice());
    }
    renderBoard(state.manualGrid, { cell: ev.cell, kind: ev.kind });

    const rows = el.traceLog.querySelectorAll(".trace-row");
    rows.forEach((node, idx) => {
      node.classList.toggle("is-active", idx === clamped);
      if (idx === clamped) {
        node.scrollIntoView({ block: "nearest" });
      }
    });
  }

  function loadTraceTrack(track) {
    stopPlayback();
    state.activeTrack = track;
    el.tabReplayDpll.classList.toggle("active", track === "dpll");
    el.tabReplayBt.classList.toggle("active", track === "backtracking");

    const res = state.lastResults[track];
    if (!res || !Array.isArray(res.trace) || !res.trace.length) {
      resetTraceUI();
      if (res && res.grid) {
        state.manualGrid = res.grid.map((r) => r.slice());
        renderBoard(state.manualGrid, { kind: "solution" });
      }
      renderVerification(res ? res.verification : null);
      return;
    }

    state.trace = res.trace;
    state.traceIndex = 0;
    const maxIdx = res.trace.length - 1;
    el.traceSlider.min = "0";
    el.traceSlider.max = String(maxIdx);
    el.traceSlider.disabled = false;
    el.btnResetTrace.disabled = false;
    el.btnPrevStep.disabled = false;
    el.btnPlayPause.disabled = false;
    el.btnNextStep.disabled = false;
    el.traceTruncatedNote.textContent = res.trace_truncated
      ? `(Đã giới hạn log ở ${res.trace.length} bước đầu)`
      : `(${res.trace.length} bước)`;

    el.traceLog.innerHTML = "";
    res.trace.forEach((ev, idx) => {
      const row = document.createElement("div");
      row.className = "trace-row";
      row.setAttribute("role", "option");
      row.innerHTML = `
        <span class="trace-step-num">#${ev.step}</span>
        <span class="trace-kind kind-${ev.kind}">${ev.kind}</span>
        <span>${escapeHtml(ev.detail)}</span>
      `;
      row.addEventListener("click", () => {
        stopPlayback();
        applyTraceStep(idx);
      });
      el.traceLog.appendChild(row);
    });

    renderVerification(res.verification || null);
    // Start at step 0 or jump to final solution? Start at final step? Let user watch from start OR jump cleanly: start at last step if short? Actually starting at 0 or final? Let's start at final step so grid shows solution immediately, and pressing Play restarts from 0 if already at end!
    applyTraceStep(maxIdx);
  }

  function escapeHtml(s) {
    return String(s)
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;");
  }

  function statusPill(st) {
    if (st === "SAT" || st === "UNIQUE") return `<span class="pill pill-sat">${st}</span>`;
    if (st === "UNSAT" || st === "INVALID") return `<span class="pill pill-unsat">${st}</span>`;
    if (st === "MULTIPLE" || st === "TIMEOUT" || st === "UNKNOWN") return `<span class="pill pill-warn">${st}</span>`;
    return `<span class="pill pill-neutral">${st || "N/A"}</span>`;
  }

  function renderMetrics(results) {
    const keys = Object.keys(results);
    if (!keys.length) {
      el.metricsBody.innerHTML = '<tr><td colspan="9" class="empty-cell">Chưa có kết quả thực thi.</td></tr>';
      return;
    }
    el.metricsBody.innerHTML = keys
      .map((k) => {
        const r = results[k];
        const st = r.stats || {};
        const label = k === "dpll" ? `DPLL (${st.encoding_used || "auto"})` : "CSP Backtracking";
        return `
          <tr>
            <td><strong>${escapeHtml(label)}</strong></td>
            <td>${statusPill(r.status)}</td>
            <td>${statusPill(r.uniqueness)}</td>
            <td class="num">${st.num_vars ?? 0}</td>
            <td class="num">${st.num_clauses ?? 0}</td>
            <td class="num">${st.decisions ?? 0}</td>
            <td class="num">${st.backtracks ?? 0}</td>
            <td class="num">${st.time_ms ?? 0}</td>
            <td class="num">${st.peak_ram_kb ?? 0}</td>
          </tr>
        `;
      })
      .join("");
  }

  function renderVerification(ver) {
    if (!ver) {
      el.checkerSummary.textContent = "Chưa có dữ liệu kiểm chứng nghiệm.";
      el.checkerBody.innerHTML = '<tr><td colspan="5" class="empty-cell">Chưa kiểm chứng nghiệm.</td></tr>';
      return;
    }
    el.checkerSummary.innerHTML = `Trạng thái tổng thể: ${ver.valid ? '<span class="pill pill-sat">HỢP LỆ (VALID)</span>' : '<span class="pill pill-unsat">KHÔNG HỢP LỆ</span>'} | Hàng: ${ver.row_ok ? "OK" : "Lỗi"} | Cột: ${ver.col_ok ? "OK" : "Lỗi"}`;
    const rows = ver.cage_results || [];
    el.checkerBody.innerHTML = rows
      .map(
        (c) => `
        <tr>
          <td><strong>${escapeHtml(c.id)}</strong></td>
          <td>${escapeHtml(OP_SYMBOL[c.op] || c.op)}</td>
          <td class="num">${c.target}</td>
          <td><code>[${(c.values || []).join(", ")}]</code></td>
          <td>${c.ok ? '<span class="pill pill-sat">Đạt</span>' : '<span class="pill pill-unsat">Sai</span>'}</td>
        </tr>`
      )
      .join("");
  }

  async function apiPost(url, payload) {
    const resp = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    });
    return resp.json();
  }

  async function initPuzzles() {
    try {
      const resp = await fetch("/api/puzzles");
      const data = await resp.json();
      state.puzzles = data.puzzles || [];
      el.puzzleSelect.innerHTML = state.puzzles
        .map((p, idx) => {
          const tag = p.expected_status ? ` [${p.expected_status}${p.expected_uniqueness && p.expected_uniqueness !== "N/A" ? "/" + p.expected_uniqueness : ""}]` : "";
          return `<option value="${idx}">${escapeHtml(p.name)}${escapeHtml(tag)}</option>`;
        })
        .join("");
      if (state.puzzles.length > 0) {
        const first = state.puzzles[0];
        loadPuzzleObject(first.raw, `${first.size}×${first.size} | ${first.expected_status || "Preset"}`);
      }
    } catch (err) {
      setBanner(`Không tải được danh sách puzzle: ${err}`, "is-err");
    }
  }

  function syncJsonToCurrentRaw() {
    try {
      const parsed = JSON.parse(el.jsonEditor.value);
      state.currentRaw = parsed;
      return parsed;
    } catch (err) {
      setBanner(`Lỗi cú pháp JSON: ${err.message}`, "is-err");
      el.jsonErrorBox.textContent = `Lỗi JSON: ${err.message}`;
      el.jsonErrorBox.classList.remove("hidden");
      return null;
    }
  }

  // EVENT HANDLERS
  el.puzzleSelect.addEventListener("change", () => {
    const p = state.puzzles[Number(el.puzzleSelect.value)];
    if (!p) return;
    loadPuzzleObject(p.raw, `${p.size}×${p.size} | ${p.expected_status || "Preset"}`);
    setBanner(`Đã nạp <strong>${escapeHtml(p.name)}</strong>. ${escapeHtml(p.description || "")}`);
  });

  el.btnClearGrid.addEventListener("click", () => {
    stopPlayback();
    const n = Number(state.currentRaw?.size) || 3;
    state.manualGrid = makeEmptyGrid(n);
    renderBoard(state.manualGrid);
    setBanner("Đã xóa trắng các giá trị trên bàn cờ.");
  });

  el.btnCheckManual.addEventListener("click", async () => {
    const raw = syncJsonToCurrentRaw();
    if (!raw) return;
    const data = await apiPost("/api/check", { puzzle: raw, grid: state.manualGrid });
    if (data.status === "INVALID") {
      setBanner(`Input INVALID: ${escapeHtml((data.errors || []).join(" | "))}`, "is-err");
      return;
    }
    renderVerification(data.verification);
    if (data.verification?.valid) {
      setBanner("Nghiệm tự điền <strong>HỢP LỆ</strong> toàn bộ hàng, cột và các cage!", "is-sat");
    } else {
      setBanner(`Chưa khớp luật: ${escapeHtml((data.verification?.errors || []).slice(0, 2).join(" | "))}`, "is-warn");
    }
  });

  el.btnValidateJson.addEventListener("click", async () => {
    const raw = syncJsonToCurrentRaw();
    if (!raw) return;
    const res = await apiPost("/api/validate", { puzzle: raw });
    if (res.valid) {
      el.jsonErrorBox.classList.add("hidden");
      el.jsonStatusLabel.textContent = `Hợp lệ (${res.size}×${res.size}, ${res.num_cages} cages)`;
      setBanner(`JSON hợp lệ (${res.size}×${res.size}).`, "is-sat");
    } else {
      el.jsonErrorBox.textContent = (res.errors || []).join("\n");
      el.jsonErrorBox.classList.remove("hidden");
      el.jsonStatusLabel.textContent = "INVALID";
      setBanner(`Puzzle INVALID: ${escapeHtml((res.errors || [])[0] || "")}`, "is-err");
    }
  });

  el.btnApplyJson.addEventListener("click", () => {
    const raw = syncJsonToCurrentRaw();
    if (!raw) return;
    loadPuzzleObject(raw);
    setBanner("Đã áp dụng JSON lên bàn cờ.");
  });

  el.btnSolve.addEventListener("click", async () => {
    const raw = syncJsonToCurrentRaw();
    if (!raw) return;
    stopPlayback();
    el.btnSolve.disabled = true;
    setBanner("Đang grounding CNF và giải bài toán...");
    try {
      const res = await apiPost("/api/solve", {
        puzzle: raw,
        solver: el.solverSelect.value,
        encoding: el.encodingSelect.value,
        mode: el.modeSelect.value,
        use_pure_literal: el.pureLiteralCheck.checked,
        timeout: 15.0,
        record_trace: true,
      });
      if (res.status === "INVALID") {
        renderMetrics({});
        resetTraceUI();
        setBanner(`STATUS = INVALID: ${escapeHtml((res.errors || []).join(" | "))}`, "is-err");
        el.jsonErrorBox.textContent = (res.errors || []).join("\n");
        el.jsonErrorBox.classList.remove("hidden");
        return;
      }

      state.lastResults = res.results || {};
      renderMetrics(state.lastResults);

      const preferredTrack = state.lastResults.dpll ? "dpll" : "backtracking";
      loadTraceTrack(preferredTrack);

      const mainRes = state.lastResults[preferredTrack];
      if (mainRes) {
        const tone = mainRes.status === "SAT" ? "is-sat" : mainRes.status === "UNSAT" ? "is-err" : "is-warn";
        const uniq = mainRes.uniqueness && mainRes.uniqueness !== "N/A" ? ` | Uniqueness: <strong>${mainRes.uniqueness}</strong>` : "";
        setBanner(
          `Kết quả (${mainRes.solver.toUpperCase()}): <strong>${mainRes.status}</strong>${uniq} | Thời gian: ${mainRes.stats.time_ms} ms | Trace: ${mainRes.trace.length} bước.`,
          tone
        );
      }
    } catch (err) {
      setBanner(`Lỗi khi gọi API giải: ${err}`, "is-err");
    } finally {
      el.btnSolve.disabled = false;
    }
  });

  el.tabReplayDpll.addEventListener("click", () => loadTraceTrack("dpll"));
  el.tabReplayBt.addEventListener("click", () => loadTraceTrack("backtracking"));

  el.btnResetTrace.addEventListener("click", () => {
    stopPlayback();
    applyTraceStep(0);
  });

  el.btnPrevStep.addEventListener("click", () => {
    stopPlayback();
    applyTraceStep(state.traceIndex - 1);
  });

  el.btnNextStep.addEventListener("click", () => {
    stopPlayback();
    applyTraceStep(state.traceIndex + 1);
  });

  el.traceSlider.addEventListener("input", () => {
    stopPlayback();
    applyTraceStep(Number(el.traceSlider.value));
  });

  function togglePlay() {
    if (!state.trace.length) return;
    if (state.timerId !== null) {
      stopPlayback();
      return;
    }
    if (state.traceIndex >= state.trace.length - 1) {
      applyTraceStep(0);
    }
    el.iconPlay.classList.add("hidden");
    el.iconPause.classList.remove("hidden");
    const intervalMs = Number(el.speedSelect.value) || 420;
    state.timerId = setInterval(() => {
      if (state.traceIndex >= state.trace.length - 1) {
        stopPlayback();
        return;
      }
      applyTraceStep(state.traceIndex + 1);
    }, intervalMs);
  }

  el.btnPlayPause.addEventListener("click", togglePlay);

  // Inspector tabs
  document.querySelectorAll(".tab-btn").forEach((btn) => {
    btn.addEventListener("click", () => {
      document.querySelectorAll(".tab-btn").forEach((b) => b.classList.remove("active"));
      document.querySelectorAll(".tab-panel").forEach((p) => p.classList.remove("active"));
      btn.classList.add("active");
      document.getElementById(btn.dataset.tab).classList.add("active");
    });
  });

  // Keyboard support for manual entry and trace navigation
  document.addEventListener("keydown", (e) => {
    const activeTag = document.activeElement?.tagName;
    if (activeTag === "TEXTAREA" || activeTag === "INPUT" || activeTag === "SELECT") {
      return;
    }
    if (e.code === "Space" && state.trace.length > 0) {
      e.preventDefault();
      togglePlay();
      return;
    }
    if (e.key === "ArrowLeft" && state.trace.length > 0) {
      e.preventDefault();
      stopPlayback();
      applyTraceStep(state.traceIndex - 1);
      return;
    }
    if (e.key === "ArrowRight" && state.trace.length > 0) {
      e.preventDefault();
      stopPlayback();
      applyTraceStep(state.traceIndex + 1);
      return;
    }
    if (state.selectedCell && state.currentRaw) {
      const n = Number(state.currentRaw.size) || 3;
      const [r, c] = state.selectedCell;
      if (/^[1-9]$/.test(e.key) && Number(e.key) <= n) {
        state.manualGrid[r][c] = Number(e.key);
        renderBoard(state.manualGrid);
      } else if (e.key === "Backspace" || e.key === "Delete" || e.key === "0") {
        state.manualGrid[r][c] = 0;
        renderBoard(state.manualGrid);
      }
    }
  });

  initPuzzles();
})();
