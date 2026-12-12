"""Grounding from FOL rules to propositional CNF for KenKen."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .cage_utils import (
    check_encoding_deadline,
    enumerate_forbidden_cage_tuples,
    enumerate_valid_cage_tuples,
)
from .models import Cell, Grid, Puzzle


@dataclass
class CNFInstance:
    """Grounded CNF representation of a KenKen puzzle."""

    size: int
    num_vars: int
    base_vars: int
    aux_vars: int
    clauses: List[List[int]]
    var_to_cell: Dict[int, Tuple[int, int, int]]
    var_names: Dict[int, str]
    encoding_used: str
    breakdown: Dict[str, int] = field(default_factory=dict)


def base_var_id(size: int, r: int, c: int, v: int) -> int:
    """Map (r, c, v) with r,c in 0..N-1 and v in 1..N to 1-based DIMACS variable."""
    return r * size * size + c * size + v


def build_blocking_clause(grid: Grid, size: int) -> List[int]:
    """Negate a concrete grid assignment strictly over base variables X_{r,c,v}."""
    if not isinstance(grid, list) or len(grid) != size or any(
        not isinstance(row, list) or len(row) != size for row in grid
    ):
        raise ValueError(f"Lưới phải là danh sách {size}×{size}.")
    if any(
        not isinstance(value, int) or isinstance(value, bool) or not 1 <= value <= size
        for row in grid
        for value in row
    ):
        raise ValueError(f"Mọi ô phải là số nguyên trong miền 1..{size}.")
    return [-base_var_id(size, r, c, grid[r][c]) for r in range(size) for c in range(size)]


def encode_puzzle_to_cnf(
    puzzle: Puzzle,
    encoding: str = "auto",
    deadline: Optional[float] = None,
    max_valid_tuples: int = 200_000,
) -> CNFInstance:
    """Ground KenKen FOL axioms into CNF clauses.

    encoding options:
      - 'forbidden': forbid every invalid tuple (~X1 v ... v ~Xk)
      - 'selector':  Tseitin/selector encoding with auxiliary S variables for cages
      - 'auto':      'forbidden' for 1-2 cell cages, 'selector' for >=3 cell cages
    """
    if encoding not in ("auto", "forbidden", "selector"):
        raise ValueError(f"Unsupported CNF encoding mode: {encoding!r}")

    n = puzzle.size
    base_vars = n * n * n
    next_var = base_vars
    clauses: List[List[int]] = []

    var_to_cell: Dict[int, Tuple[int, int, int]] = {}
    var_names: Dict[int, str] = {}
    for r in range(n):
        check_encoding_deadline(deadline)
        for c in range(n):
            for v in range(1, n + 1):
                vid = base_var_id(n, r, c, v)
                var_to_cell[vid] = (r, c, v)
                var_names[vid] = f"X_{r}_{c}_{v}"

    # 1. Cell constraints: ExactlyOne(r, c, v) = AtLeastOne + Pairwise AtMostOne
    cell_alo = 0
    cell_amo = 0
    for r in range(n):
        check_encoding_deadline(deadline)
        for c in range(n):
            clauses.append([base_var_id(n, r, c, v) for v in range(1, n + 1)])
            cell_alo += 1
            for v1 in range(1, n + 1):
                for v2 in range(v1 + 1, n + 1):
                    clauses.append([-base_var_id(n, r, c, v1), -base_var_id(n, r, c, v2)])
                    cell_amo += 1

    # 2. Row uniqueness: AtMostOne + AtLeastOne per (r, v)
    row_clauses = 0
    for r in range(n):
        check_encoding_deadline(deadline)
        for v in range(1, n + 1):
            clauses.append([base_var_id(n, r, c, v) for c in range(n)])
            row_clauses += 1
            for c1 in range(n):
                for c2 in range(c1 + 1, n):
                    clauses.append([-base_var_id(n, r, c1, v), -base_var_id(n, r, c2, v)])
                    row_clauses += 1

    # 3. Column uniqueness: AtMostOne + AtLeastOne per (c, v)
    col_clauses = 0
    for c in range(n):
        check_encoding_deadline(deadline)
        for v in range(1, n + 1):
            clauses.append([base_var_id(n, r, c, v) for r in range(n)])
            col_clauses += 1
            for r1 in range(n):
                for r2 in range(r1 + 1, n):
                    clauses.append([-base_var_id(n, r1, c, v), -base_var_id(n, r2, c, v)])
                    col_clauses += 1

    # 4. Cage constraints
    cage_clauses = 0
    for cage in puzzle.cages:
        check_encoding_deadline(deadline)
        k = len(cage.cells)
        use_mode = encoding
        if encoding == "auto":
            use_mode = "forbidden" if k <= 2 else "selector"

        if use_mode == "forbidden":
            forbidden_tuples, valid_count = enumerate_forbidden_cage_tuples(
                cage, n, deadline=deadline, max_valid_tuples=max_valid_tuples
            )
            if valid_count == 0:
                # Explicitly unsatisfiable cage
                clauses.append([1])
                clauses.append([-1])
                cage_clauses += 2
                continue
            for tup in forbidden_tuples:
                if deadline is not None:
                    check_encoding_deadline(deadline)
                clause = [
                    -base_var_id(n, r, c, v)
                    for (r, c), v in zip(cage.cells, tup)
                ]
                clauses.append(clause)
                cage_clauses += 1
        else:
            # Selector / Tseitin encoding
            valid_tuples = enumerate_valid_cage_tuples(
                cage, n, deadline=deadline, max_valid_tuples=max_valid_tuples
            )
            if not valid_tuples:
                clauses.append([1])
                clauses.append([-1])
                cage_clauses += 2
                continue
            if len(valid_tuples) == 1:
                tup = valid_tuples[0]
                for (r, c), v in zip(cage.cells, tup):
                    clauses.append([base_var_id(n, r, c, v)])
                    cage_clauses += 1
                continue

            selector_vars: List[int] = []
            for idx, tup in enumerate(valid_tuples):
                if deadline is not None:
                    check_encoding_deadline(deadline)
                next_var += 1
                s_var = next_var
                selector_vars.append(s_var)
                var_names[s_var] = f"S_{cage.id}_{idx}"
                for (r, c), v in zip(cage.cells, tup):
                    clauses.append([-s_var, base_var_id(n, r, c, v)])
                    cage_clauses += 1
            # At least one valid tuple selector must hold
            clauses.append(selector_vars)
            cage_clauses += 1

    check_encoding_deadline(deadline)
    return CNFInstance(
        size=n,
        num_vars=next_var,
        base_vars=base_vars,
        aux_vars=next_var - base_vars,
        clauses=clauses,
        var_to_cell=var_to_cell,
        var_names=var_names,
        encoding_used=encoding,
        breakdown={
            "cell_alo_clauses": cell_alo,
            "cell_amo_clauses": cell_amo,
            "row_clauses": row_clauses,
            "col_clauses": col_clauses,
            "cage_clauses": cage_clauses,
        },
    )
