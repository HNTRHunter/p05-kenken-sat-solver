"""Batch benchmark runner and chart generator for P05 KenKen experiments."""

from __future__ import annotations

import csv
from functools import partial
import json
from pathlib import Path
from statistics import median
from typing import Any, Callable, Dict, List, Tuple

from .backtracking_solver import solve_kenken_backtracking
from .dpll_solver import solve_kenken_dpll
from .models import SolveResult
from .solver_resources import memory_tracing
from .validator import validate_puzzle_data


def _timed_samples(
    run: Callable[[], SolveResult],
    repeat: int,
    expected_status: str | None = None,
    expected_uniqueness: str | None = None,
) -> Tuple[List[float], int]:
    """Re-run a solver ``repeat`` times without tracemalloc and keep consistent timings."""
    samples: List[float] = []
    skipped = 0
    with memory_tracing(False):
        for _ in range(repeat):
            sample = run()
            status_ok = expected_status is None or sample.status == expected_status
            uniq_ok = expected_uniqueness is None or sample.uniqueness == expected_uniqueness
            if status_ok and uniq_ok and not sample.error:
                samples.append(sample.stats.time_ms)
            else:
                skipped += 1
    return samples, skipped


def run_benchmark(
    tests_dir: str | Path,
    outputs_dir: str | Path,
    timeout: float = 15.0,
    make_charts: bool = True,
    repeat: int = 1,
) -> List[Dict[str, Any]]:
    """Run all test JSONs across DPLL encodings and CSP Backtracking, saving CSV/JSON/charts.

    With ``repeat > 1`` each configuration is first run once with tracemalloc (for
    peak RAM and counters), then timed ``repeat`` more times without it; ``time_ms``
    becomes the median of those timed runs, which removes most single-run noise.
    """
    if repeat < 1:
        raise ValueError("repeat phải >= 1.")
    tdir = Path(tests_dir)
    odir = Path(outputs_dir)
    results_dir = odir / "results"
    charts_dir = odir / "charts"
    odir.mkdir(parents=True, exist_ok=True)
    results_dir.mkdir(parents=True, exist_ok=True)
    charts_dir.mkdir(parents=True, exist_ok=True)

    json_files = sorted(tdir.glob("test_*.json"))
    rows: List[Dict[str, Any]] = []

    configs = [
        ("dpll", "auto", False, "DPLL (Auto)"),
        ("dpll", "forbidden", False, "DPLL (Forbidden-Tuple)"),
        ("dpll", "selector", False, "DPLL (Selector/Tseitin)"),
        ("dpll", "auto", True, "DPLL (Auto + PureLit)"),
        ("backtracking", "csp_domains", False, "CSP Backtracking"),
    ]

    for jf in json_files:
        raw: Dict[str, Any] = {}
        try:
            parsed = json.loads(jf.read_text(encoding="utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("JSON gốc phải là một object.")
            raw = parsed
        except (OSError, ValueError, RecursionError) as exc:
            ok, errs, puz = False, [f"Không đọc được puzzle: {exc}"], None
        else:
            try:
                ok, errs, puz = validate_puzzle_data(raw, fallback_name=jf.stem)
            except Exception as exc:
                ok, errs, puz = False, [f"Lỗi khi kiểm tra cấu trúc puzzle: {exc}"], None

        meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
        expected_status = str(meta.get("expected_status") or "")
        expected_unique = str(meta.get("expected_uniqueness") or "")
        if not ok or puz is None:
            rows.append(
                {
                    "puzzle": jf.stem,
                    "size": raw.get("size", 0),
                    "num_cages": len(raw.get("cages", [])) if isinstance(raw.get("cages"), list) else 0,
                    "expected_status": expected_status or "INVALID",
                    "expected_uniqueness": expected_unique or "N/A",
                    "solver_label": "Validator",
                    "solver": "validator",
                    "encoding": "-",
                    "status": "INVALID",
                    "uniqueness": "N/A",
                    "verified": expected_status == "INVALID",
                    "vars": 0,
                    "base_vars": 0,
                    "aux_vars": 0,
                    "clauses": 0,
                    "decisions": 0,
                    "propagations": 0,
                    "backtracks": 0,
                    "time_ms": 0.0,
                    "peak_ram_kb": 0.0,
                    "notes": "; ".join(errs),
                }
            )
            continue

        per_puzzle_payload: Dict[str, Any] = {
            "puzzle": jf.stem,
            "size": puz.size,
            "num_cages": len(puz.cages),
            "expected_status": expected_status,
            "expected_uniqueness": expected_unique,
            "runs": {},
        }

        for solver_name, enc, use_pl, label in configs:
            if solver_name == "dpll":
                run: Callable[[], SolveResult] = partial(
                    solve_kenken_dpll,
                    puz,
                    encoding=enc,
                    check_unique=True,
                    timeout=timeout,
                    use_pure_literal=use_pl,
                    record_trace=False,
                )
            else:
                run = partial(
                    solve_kenken_backtracking,
                    puz,
                    check_unique=True,
                    timeout=timeout,
                    record_trace=False,
                )

            res = run()
            timing_note = ""
            if repeat > 1 and res.status in ("SAT", "UNSAT") and not res.error:
                samples, skipped = _timed_samples(
                    run,
                    repeat,
                    expected_status=res.status,
                    expected_uniqueness=res.uniqueness,
                )
                if samples:
                    res.stats.time_ms = round(median(samples), 3)
                    timing_note = (
                        f"time_ms = trung vị {len(samples)}/{repeat} lần chạy không bật tracemalloc"
                        if skipped
                        else f"time_ms = trung vị {len(samples)} lần chạy không bật tracemalloc"
                    )
                else:
                    timing_note = f"bỏ qua {skipped}/{repeat} lần chạy lặp không khớp trạng thái"

            verified = bool(res.verification and res.verification.get("valid"))
            row = {
                "puzzle": jf.stem,
                "size": puz.size,
                "num_cages": len(puz.cages),
                "expected_status": expected_status,
                "expected_uniqueness": expected_unique,
                "solver_label": label,
                "solver": solver_name,
                "encoding": enc,
                "status": res.status,
                "uniqueness": res.uniqueness,
                "verified": verified if res.status == "SAT" else (res.status == expected_status),
                "vars": res.stats.num_vars,
                "base_vars": res.stats.base_vars,
                "aux_vars": res.stats.aux_vars,
                "clauses": res.stats.num_clauses,
                "decisions": res.stats.decisions,
                "propagations": res.stats.propagations,
                "backtracks": res.stats.backtracks,
                "time_ms": res.stats.time_ms,
                "peak_ram_kb": res.stats.peak_ram_kb,
                "notes": "; ".join(
                    part for part in (res.error or res.stats.notes, timing_note) if part
                ),
            }
            rows.append(row)
            per_puzzle_payload["runs"][label] = res.to_dict()

        (results_dir / f"{jf.stem}_result.json").write_text(
            json.dumps(per_puzzle_payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    csv_path = odir / "benchmark_summary.csv"
    if rows:
        fieldnames = list(rows[0].keys())
        with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
            writer = csv.DictWriter(f, fieldnames=fieldnames)
            writer.writeheader()
            writer.writerows(rows)

    (odir / "benchmark_summary.json").write_text(
        json.dumps(rows, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )

    if make_charts:
        _generate_charts(rows, charts_dir)

    return rows


def _short_name(puzzle_stem: str) -> str:
    parts = puzzle_stem.split("_")
    if len(parts) >= 3:
        return f"{parts[1]}_{parts[2]}"
    return puzzle_stem


def _generate_charts(rows: List[Dict[str, Any]], charts_dir: Path) -> None:
    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except Exception:
        return

    valid_rows = [r for r in rows if r["status"] != "INVALID"]
    puzzles_order: List[str] = []
    for r in valid_rows:
        if r["puzzle"] not in puzzles_order:
            puzzles_order.append(r["puzzle"])

    if not puzzles_order:
        return

    x_labels = [_short_name(p) for p in puzzles_order]
    x_idx = list(range(len(puzzles_order)))

    def _lookup(puz: str, label: str, key: str) -> float:
        for r in valid_rows:
            if r["puzzle"] == puz and r["solver_label"] == label:
                return float(r[key])
        return 0.0

    # Chart 1: Runtime comparison (DPLL Auto vs DPLL Forbidden vs CSP Backtracking)
    fig, ax = plt.subplots(figsize=(11, 5.2), dpi=150)
    w = 0.26
    t_auto = [_lookup(p, "DPLL (Auto)", "time_ms") for p in puzzles_order]
    t_forb = [_lookup(p, "DPLL (Forbidden-Tuple)", "time_ms") for p in puzzles_order]
    t_csp = [_lookup(p, "CSP Backtracking", "time_ms") for p in puzzles_order]

    ax.bar([i - w for i in x_idx], t_auto, width=w, label="DPLL (Auto: Pairwise + Selector >=3)", color="#1D4ED8")
    ax.bar(x_idx, t_forb, width=w, label="DPLL (Forbidden-Tuple thuần)", color="#D97706")
    ax.bar([i + w for i in x_idx], t_csp, width=w, label="CSP Backtracking (MRV + FC + Cage)", color="#15803D")

    ax.set_xticks(x_idx)
    ax.set_xticklabels(x_labels, rotation=28, ha="right", fontsize=8.5)
    ax.set_ylabel("Thời gian giải + check unique (ms)")
    ax.set_title("So sánh thời gian chạy: DPLL (Auto / Forbidden) vs CSP Backtracking")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.legend(frameon=True, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(charts_dir / "runtime_comparison.png")
    plt.close(fig)

    # Chart 2: CNF Clauses & Variables scaling (Forbidden vs Selector)
    fig, ax = plt.subplots(figsize=(11, 5.2), dpi=150)
    c_forb = [_lookup(p, "DPLL (Forbidden-Tuple)", "clauses") for p in puzzles_order]
    c_sel = [_lookup(p, "DPLL (Selector/Tseitin)", "clauses") for p in puzzles_order]
    c_auto = [_lookup(p, "DPLL (Auto)", "clauses") for p in puzzles_order]

    ax.plot(x_idx, c_forb, marker="o", linewidth=2, color="#B91C1C", label="Forbidden-Tuple clauses")
    ax.plot(x_idx, c_sel, marker="s", linewidth=2, color="#0F766E", label="Selector / Tseitin clauses")
    ax.plot(x_idx, c_auto, marker="^", linewidth=2, linestyle="--", color="#1D4ED8", label="Auto clauses")

    ax.set_xticks(x_idx)
    ax.set_xticklabels(x_labels, rotation=28, ha="right", fontsize=8.5)
    ax.set_ylabel("Số mệnh đề CNF (Clauses)")
    ax.set_title("Độ tăng kích thước KB (CNF Clauses): Forbidden-Tuple vs Selector/Tseitin")
    ax.grid(True, linestyle="--", alpha=0.4)
    ax.legend(frameon=True, fontsize=8.5)
    fig.tight_layout()
    fig.savefig(charts_dir / "cnf_scaling_forbidden_vs_selector.png")
    plt.close(fig)

    # Chart 3: Decisions & Backtracks (DPLL Auto vs CSP Backtracking)
    fig, ax = plt.subplots(figsize=(11, 5.2), dpi=150)
    d_dpll = [_lookup(p, "DPLL (Auto)", "decisions") for p in puzzles_order]
    d_csp = [_lookup(p, "CSP Backtracking", "decisions") for p in puzzles_order]
    b_dpll = [_lookup(p, "DPLL (Auto)", "backtracks") for p in puzzles_order]
    b_csp = [_lookup(p, "CSP Backtracking", "backtracks") for p in puzzles_order]

    w2 = 0.20
    ax.bar([i - 1.5 * w2 for i in x_idx], d_dpll, width=w2, label="DPLL Decisions", color="#2563EB")
    ax.bar([i - 0.5 * w2 for i in x_idx], b_dpll, width=w2, label="DPLL Backtracks", color="#93C5FD")
    ax.bar([i + 0.5 * w2 for i in x_idx], d_csp, width=w2, label="CSP Decisions", color="#15803D")
    ax.bar([i + 1.5 * w2 for i in x_idx], b_csp, width=w2, label="CSP Backtracks", color="#86EFAC")

    ax.set_xticks(x_idx)
    ax.set_xticklabels(x_labels, rotation=28, ha="right", fontsize=8.5)
    ax.set_ylabel("Số lượng (Decisions / Backtracks)")
    ax.set_title("So sánh số nhánh quyết định và số lần quay lui: DPLL vs CSP Backtracking")
    ax.grid(axis="y", linestyle="--", alpha=0.4)
    ax.legend(frameon=True, fontsize=8.5, ncol=2)
    fig.tight_layout()
    fig.savefig(charts_dir / "decisions_backtracks.png")
    plt.close(fig)
