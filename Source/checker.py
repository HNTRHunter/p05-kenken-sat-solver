"""Independent solution checker for KenKen puzzles."""

from __future__ import annotations

from typing import Any, Dict, List

from .cage_utils import check_cage_values
from .models import Grid, Puzzle


def verify_solution(puzzle: Puzzle, grid: Grid) -> Dict[str, Any]:
    """Verify independently that a candidate grid satisfies all KenKen rules."""
    n = puzzle.size
    errors: List[str] = []

    if not isinstance(grid, list) or len(grid) != n:
        return {
            "valid": False,
            "row_ok": False,
            "col_ok": False,
            "cages_ok": False,
            "cage_results": [],
            "errors": [f"Số hàng phải là {n}, nhận được {len(grid) if isinstance(grid, list) else 'N/A'}."],
        }

    expected_set = set(range(1, n + 1))
    row_ok = True
    col_ok = True

    for r in range(n):
        row = grid[r]
        if not isinstance(row, list) or len(row) != n:
            row_ok = False
            errors.append(f"Hàng {r} không đủ {n} phần tử.")
            continue
        if any(not isinstance(v, int) or isinstance(v, bool) or not (1 <= v <= n) for v in row):
            row_ok = False
            errors.append(f"Hàng {r} chứa giá trị ngoài miền 1..{n}: {row}.")
            continue
        if set(row) != expected_set:
            row_ok = False
            errors.append(f"Hàng {r} bị lặp hoặc thiếu số 1..{n}: {row}.")

    if row_ok:
        for c in range(n):
            col_vals = [grid[r][c] for r in range(n)]
            if set(col_vals) != expected_set:
                col_ok = False
                errors.append(f"Cột {c} bị lặp hoặc thiếu số 1..{n}: {col_vals}.")
    else:
        col_ok = False

    cages_ok = True
    cage_results: List[Dict[str, Any]] = []
    for cage in puzzle.cages:
        try:
            vals = [grid[r][c] for r, c in cage.cells]
        except Exception as exc:
            cages_ok = False
            errors.append(f"Không truy xuất được cage {cage.id}: {exc}")
            cage_results.append(
                {
                    "id": cage.id,
                    "op": cage.op,
                    "target": cage.target,
                    "values": [],
                    "ok": False,
                }
            )
            continue

        ok = check_cage_values(cage.op, cage.target, vals)
        if not ok:
            cages_ok = False
            errors.append(
                f"Cage {cage.id} ({cage.op}{cage.target}) không thỏa với giá trị {vals}."
            )
        cage_results.append(
            {
                "id": cage.id,
                "op": cage.op,
                "target": cage.target,
                "values": vals,
                "ok": ok,
            }
        )

    valid = row_ok and col_ok and cages_ok and not errors
    return {
        "valid": valid,
        "row_ok": row_ok,
        "col_ok": col_ok,
        "cages_ok": cages_ok,
        "cage_results": cage_results,
        "errors": errors,
    }
