"""Arithmetic evaluation and Latin-aware cage tuple enumeration."""

from __future__ import annotations

from collections import defaultdict
from itertools import product
from math import prod
import time
from typing import Dict, List, Optional, Sequence, Tuple

from .models import Cage, Cell

VALID_OPS = {"=", "+", "-", "x", "/"}

_OP_ALIASES: Dict[str, str] = {
    "=": "=",
    "eq": "=",
    "+": "+",
    "add": "+",
    "-": "-",
    "−": "-",  # Unicode minus U+2212
    "–": "-",
    "sub": "-",
    "x": "x",
    "X": "x",
    "*": "x",
    "×": "x",
    "mul": "x",
    "/": "/",
    "÷": "/",
    "div": "/",
}


def normalize_operator(raw_op: str) -> str:
    """Normalize operator synonyms to canonical {'=', '+', '-', 'x', '/'}."""
    if not isinstance(raw_op, str):
        raise ValueError(f"Operator must be a string, got {type(raw_op).__name__}")
    key = raw_op.strip()
    if key in _OP_ALIASES:
        return _OP_ALIASES[key]
    lower = key.lower()
    if lower in _OP_ALIASES:
        return _OP_ALIASES[lower]
    raise ValueError(f"Unsupported operator: {raw_op!r}")


def check_cage_values(op: str, target: int, values: Sequence[int]) -> bool:
    """Check whether cell values satisfy a cage's arithmetic operator and target."""
    if op == "=":
        return len(values) == 1 and values[0] == target
    if op == "+":
        return len(values) >= 2 and sum(values) == target
    if op == "x":
        return len(values) >= 2 and prod(values) == target
    if op == "-":
        if len(values) != 2:
            return False
        a, b = values[0], values[1]
        return abs(a - b) == target
    if op == "/":
        if len(values) != 2:
            return False
        a, b = values[0], values[1]
        if a <= 0 or b <= 0:
            return False
        return (a == target * b) or (b == target * a)
    return False


def _latin_conflict_pairs(cells: Sequence[Cell]) -> List[Tuple[int, int]]:
    """Return index pairs (i, j) within the cage sharing a row or column."""
    pairs: List[Tuple[int, int]] = []
    for i in range(len(cells)):
        r1, c1 = cells[i]
        for j in range(i + 1, len(cells)):
            r2, c2 = cells[j]
            if r1 == r2 or c1 == c2:
                pairs.append((i, j))
    return pairs


def check_encoding_deadline(deadline: Optional[float]) -> None:
    if deadline is not None and time.perf_counter() >= deadline:
        raise TimeoutError("Quá thời gian ở bước sinh tổ hợp / mã hóa CNF.")


def _check_valid_tuple_limit(cage: Cage, count: int, limit: int) -> None:
    if count > limit:
        raise MemoryError(f"Cage {cage.id} vượt giới hạn {limit} tổ hợp hợp lệ.")


def _enumerate_add_or_mul_recursive(
    cage: Cage, size: int, deadline: Optional[float] = None, max_valid_tuples: int = 200_000
) -> List[Tuple[int, ...]]:
    """Enumerate larger + / x cages with pruning and resource limits."""
    check_encoding_deadline(deadline)
    k = len(cage.cells)
    cells = cage.cells
    row_peers: List[List[int]] = [[] for _ in range(k)]
    for i in range(k):
        r1, c1 = cells[i]
        for j in range(i):
            r2, c2 = cells[j]
            if r1 == r2 or c1 == c2:
                row_peers[i].append(j)

    results: List[Tuple[int, ...]] = []
    current = [0] * k

    def backtrack(idx: int, acc: int) -> None:
        if deadline is not None:
            check_encoding_deadline(deadline)
        rem = k - idx
        if idx == k:
            if acc == cage.target:
                _check_valid_tuple_limit(cage, len(results) + 1, max_valid_tuples)
                results.append(tuple(current))
            return

        if cage.op == "+":
            min_rem = rem * 1
            max_rem = rem * size
            if acc + min_rem > cage.target or acc + max_rem < cage.target:
                return
        elif cage.op == "x":
            if cage.target % acc != 0:
                return

        forbidden_vals = {current[p] for p in row_peers[idx]}
        for v in range(1, size + 1):
            if v in forbidden_vals:
                continue
            if cage.op == "+":
                next_acc = acc + v
                if next_acc > cage.target:
                    continue
            else:
                if cage.target % (acc * v) != 0:
                    continue
                next_acc = acc * v
            current[idx] = v
            backtrack(idx + 1, next_acc)

    init_acc = 0 if cage.op == "+" else 1
    if cage.op == "x" and cage.target <= 0:
        return []
    if cage.op == "+" and cage.target < k:
        return []
    backtrack(0, init_acc)
    return results


def enumerate_valid_cage_tuples(
    cage: Cage, size: int, deadline: Optional[float] = None, max_valid_tuples: int = 200_000
) -> List[Tuple[int, ...]]:
    """Enumerate all locally Latin-consistent tuples satisfying cage arithmetic."""
    check_encoding_deadline(deadline)
    k = len(cage.cells)
    op = cage.op
    target = cage.target

    if op == "=":
        if k == 1 and 1 <= target <= size:
            _check_valid_tuple_limit(cage, 1, max_valid_tuples)
            return [(target,)]
        return []

    if op in ("-", "/"):
        if k != 2:
            return []
        valid: List[Tuple[int, ...]] = []
        # 2 orthogonal cells are always in the same row or same column -> values must differ
        for a in range(1, size + 1):
            check_encoding_deadline(deadline)
            for b in range(1, size + 1):
                if a == b:
                    continue
                if check_cage_values(op, target, (a, b)):
                    _check_valid_tuple_limit(cage, len(valid) + 1, max_valid_tuples)
                    valid.append((a, b))
        return valid

    if k <= 4 and size <= 6:
        conflict_pairs = _latin_conflict_pairs(cage.cells)
        valid = []
        for tup in product(range(1, size + 1), repeat=k):
            if deadline is not None:
                check_encoding_deadline(deadline)
            if any(tup[i] == tup[j] for i, j in conflict_pairs):
                continue
            if check_cage_values(op, target, tup):
                _check_valid_tuple_limit(cage, len(valid) + 1, max_valid_tuples)
                valid.append(tup)
        return valid

    return _enumerate_add_or_mul_recursive(cage, size, deadline, max_valid_tuples)


def enumerate_forbidden_cage_tuples(
    cage: Cage,
    size: int,
    max_total_tuples: int = 120_000,
    deadline: Optional[float] = None,
    max_valid_tuples: int = 200_000,
) -> Tuple[List[Tuple[int, ...]], int]:
    """Enumerate locally Latin-consistent tuples that VIOLATE cage arithmetic.

    Pairs of cells in the same row/col with identical values are already banned by
    Latin square clauses, so omitting them from forbidden cage tuples preserves
    logical equivalence while keeping CNF cleaner.
    Returns (forbidden_tuples, valid_count).
    """
    check_encoding_deadline(deadline)
    k = len(cage.cells)
    total = size ** k
    if total > max_total_tuples:
        raise MemoryError(
            f"Cage {cage.id} has {total} Cartesian tuples (> limit {max_total_tuples}); "
            "use 'selector' encoding instead of 'forbidden'."
        )
    conflict_pairs = _latin_conflict_pairs(cage.cells)
    forbidden: List[Tuple[int, ...]] = []
    valid_count = 0
    for tup in product(range(1, size + 1), repeat=k):
        if deadline is not None:
            check_encoding_deadline(deadline)
        if any(tup[i] == tup[j] for i, j in conflict_pairs):
            continue
        if check_cage_values(cage.op, cage.target, tup):
            valid_count += 1
            _check_valid_tuple_limit(cage, valid_count, max_valid_tuples)
        else:
            forbidden.append(tup)
    return forbidden, valid_count


def cage_cell_allowed_values(cage: Cage, size: int) -> Dict[Cell, set[int]]:
    """Return allowed values per cell induced by valid cage tuples (Node Consistency)."""
    allowed: Dict[Cell, set[int]] = defaultdict(set)
    tuples = enumerate_valid_cage_tuples(cage, size)
    for tup in tuples:
        for cell, val in zip(cage.cells, tup):
            allowed[cell].add(val)
    for cell in cage.cells:
        if cell not in allowed:
            allowed[cell] = set()
    return allowed
