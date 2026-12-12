"""Independent solution checker for KenKen puzzles."""

from __future__ import annotations

from typing import Any, Dict, List, Sequence

from .models import Puzzle


def cage_arithmetic_ok(op: str, target: int, values: Sequence[int]) -> bool:
    """Re-check one cage's arithmetic without reusing the CNF encoder's code.

    The encoder enumerates cage tuples with ``cage_utils.check_cage_values``. If the
    checker called that same function, a bug in it would corrupt the CNF and hide
    itself during verification. This version is written separately and uses another
    formulation: for ``-`` and ``/`` it compares the larger and smaller value instead
    of testing both orders.
    """
    count = len(values)
    if op == "=":
        return count == 1 and values[0] == target
    if op == "+":
        total = 0
        for value in values:
            total += value
        return count >= 2 and total == target
    if op == "x":
        product = 1
        for value in values:
            product *= value
        return count >= 2 and product == target
    if op in ("-", "/"):
        if count != 2:
            return False
        big, small = max(values), min(values)
        if op == "-":
            return big - small == target
        return small > 0 and big == small * target
    return False


def verify_solution(puzzle: Puzzle, grid: object) -> Dict[str, Any]:
    """Verify independently that a candidate grid satisfies all KenKen rules."""
    n = puzzle.size
    errors: List[str] = []

    if not isinstance(grid, list) or len(grid) != n:
        errors.append(f"Lưới phải có đúng {n} hàng.")
    else:
        for r, row in enumerate(grid):
            if not isinstance(row, list) or len(row) != n:
                errors.append(f"Hàng {r} phải có đúng {n} phần tử.")
            elif any(not isinstance(value, int) or isinstance(value, bool) for value in row):
                errors.append(f"Hàng {r} chứa giá trị không phải số nguyên.")

    if errors:
        return {
            "valid": False,
            "row_ok": False,
            "col_ok": False,
            "cages_ok": False,
            "cage_results": [],
            "errors": errors,
        }

    expected_set = set(range(1, n + 1))
    row_ok = True
    col_ok = True
    for r, row in enumerate(grid):
        if set(row) != expected_set:
            row_ok = False
            errors.append(f"Hàng {r} phải chứa đủ các số từ 1 đến {n} đúng một lần.")
    for c, column in enumerate(zip(*grid)):
        if set(column) != expected_set:
            col_ok = False
            errors.append(f"Cột {c} phải chứa đủ các số từ 1 đến {n} đúng một lần.")

    cages_ok = True
    cage_results: List[Dict[str, Any]] = []
    for cage in puzzle.cages:
        in_bounds = all(0 <= r < n and 0 <= c < n for r, c in cage.cells)
        vals = [grid[r][c] for r, c in cage.cells] if in_bounds else []
        ok = (
            in_bounds
            and all(1 <= value <= n for value in vals)
            and cage_arithmetic_ok(cage.op, cage.target, vals)
        )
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
