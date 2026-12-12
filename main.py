"""CLI entry point for P05 KenKen SAT & Logic Puzzle Solver."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
import sys

from Source.backtracking_solver import solve_kenken_backtracking
from Source.benchmark import run_benchmark
from Source.dpll_solver import solve_kenken_dpll
from Source.gui_server import serve_gui
from Source.validator import load_and_validate_puzzle


def _print_grid(grid: list[list[int]]) -> None:
    for row in grid:
        print("  [" + ", ".join(str(x) for x in row) + "]")


def _positive_int(value: str) -> int:
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("--repeat phải là số nguyên >= 1.")
    return number


def _finite_timeout(value: str) -> float:
    timeout = float(value)
    if not math.isfinite(timeout):
        raise argparse.ArgumentTypeError("--timeout phải là số hữu hạn.")
    return timeout


def _write_result(path: str, payload: object) -> None:
    if path:
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"Saved JSON result to {out_path}")


def _cmd_validate(args: argparse.Namespace) -> int:
    ok, errs, puzzle = load_and_validate_puzzle(args.json_path)
    if ok and puzzle is not None:
        print(f"STATUS: VALID ({puzzle.size}x{puzzle.size}, {len(puzzle.cages)} cages)")
        return 0
    print("STATUS: INVALID")
    for err in errs:
        print(f"  - {err}")
    return 1


def _cmd_solve(args: argparse.Namespace) -> int:
    ok, errs, puzzle = load_and_validate_puzzle(args.json_path)
    if not ok or puzzle is None:
        payload = {"status": "INVALID", "errors": errs}
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        _write_result(args.out, payload)
        return 1

    check_unique = args.mode == "check-unique"
    solvers = ["dpll", "backtracking"] if args.solver == "both" else [args.solver]
    outputs = []

    for sv in solvers:
        if sv == "dpll":
            res = solve_kenken_dpll(
                puzzle,
                encoding=args.encoding,
                check_unique=check_unique,
                timeout=args.timeout,
                use_pure_literal=args.pure_literal,
                record_trace=args.trace,
            )
        else:
            res = solve_kenken_backtracking(
                puzzle,
                check_unique=check_unique,
                timeout=args.timeout,
                record_trace=args.trace,
            )
        outputs.append(res)

        print(f"=== Solver: {res.solver.upper()} ({res.stats.encoding_used}) ===")
        print(f"Status     : {res.status}")
        if check_unique or res.uniqueness != "N/A":
            print(f"Uniqueness : {res.uniqueness}")
        if res.grid is not None:
            print("Grid:")
            _print_grid(res.grid)
        if res.uniqueness == "MULTIPLE" and res.second_grid is not None:
            print("Second grid:")
            _print_grid(res.second_grid)
        if res.verification is not None:
            v = res.verification
            print(
                f"Checker    : valid={v['valid']} | row_ok={v['row_ok']} | "
                f"col_ok={v['col_ok']} | cages_ok={v['cages_ok']}"
            )
        st = res.stats
        print(
            f"Stats      : vars={st.num_vars} (base={st.base_vars}, aux={st.aux_vars}), "
            f"clauses={st.num_clauses}, decisions={st.decisions}, "
            f"propagations={st.propagations}, backtracks={st.backtracks}, "
            f"time={st.time_ms}ms, peak_ram={st.peak_ram_kb}KB"
        )
        if res.error:
            print(f"Note       : {res.error}")
        print()

    if args.out:
        out_data = outputs[0].to_dict() if len(outputs) == 1 else [r.to_dict() for r in outputs]
        _write_result(args.out, out_data)

    return int(any(res.status == "INVALID" for res in outputs))


def _cmd_benchmark(args: argparse.Namespace) -> int:
    rows = run_benchmark(
        tests_dir=args.tests_dir,
        outputs_dir=args.outputs_dir,
        timeout=args.timeout,
        make_charts=args.charts,
        repeat=args.repeat,
    )
    print(f"Benchmark completed: {len(rows)} runs recorded in {args.outputs_dir}")
    for r in rows:
        print(
            f"  {r['puzzle']:30s} | {r['solver_label']:24s} | "
            f"{r['status']:7s} | {r['uniqueness']:8s} | "
            f"vars={r['vars']:4d} cl={r['clauses']:5d} dec={r['decisions']:4d} "
            f"bt={r['backtracks']:4d} | {r['time_ms']:8.2f}ms"
        )
    return 0


def _cmd_gui(args: argparse.Namespace) -> int:
    serve_gui(
        host=args.host,
        port=args.port,
        tests_dir=args.tests_dir,
        open_browser=not args.no_browser,
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="P05 KenKen SAT (DPLL) & CSP Backtracking Solver")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="Validate a KenKen JSON puzzle")
    p_val.add_argument("json_path", help="Path to puzzle JSON")
    p_val.set_defaults(func=_cmd_validate)

    p_solve = sub.add_parser("solve", help="Solve a KenKen JSON puzzle")
    p_solve.add_argument("json_path", help="Path to puzzle JSON")
    p_solve.add_argument("--solver", choices=["dpll", "backtracking", "both"], default="both")
    p_solve.add_argument("--encoding", choices=["auto", "forbidden", "selector"], default="auto")
    p_solve.add_argument("--mode", choices=["find-one", "check-unique"], default="check-unique")
    p_solve.add_argument("--timeout", type=_finite_timeout, default=15.0)
    p_solve.add_argument("--pure-literal", action="store_true", help="Enable Pure Literal Elimination in DPLL")
    p_solve.add_argument("--trace", action="store_true", help="Include step-by-step trace in JSON output")
    p_solve.add_argument("--out", default="", help="Optional path to save output JSON")
    p_solve.set_defaults(func=_cmd_solve)

    p_bench = sub.add_parser("benchmark", help="Run batch experiments on tests/")
    p_bench.add_argument("--tests-dir", default="tests")
    p_bench.add_argument("--outputs-dir", default="outputs")
    p_bench.add_argument("--timeout", type=_finite_timeout, default=15.0)
    p_bench.add_argument("--charts", action="store_true", help="Generate matplotlib comparison charts")
    p_bench.add_argument(
        "--repeat",
        type=_positive_int,
        default=1,
        help="Time each run N extra times without tracemalloc and report the median time_ms",
    )
    p_bench.set_defaults(func=_cmd_benchmark)

    p_gui = sub.add_parser("gui", help="Launch interactive KenKen Web GUI + Trace Replay")
    p_gui.add_argument("--host", default="127.0.0.1")
    p_gui.add_argument("--port", type=int, default=8505)
    p_gui.add_argument("--tests-dir", default="tests")
    p_gui.add_argument("--no-browser", action="store_true")
    p_gui.set_defaults(func=_cmd_gui)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    sys.exit(main())
