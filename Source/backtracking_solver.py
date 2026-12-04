"""Baseline CSP Backtracking solver with Node Consistency, MRV+Degree, Forward Checking,
and basic cage-domain propagation."""

from __future__ import annotations

import time
import tracemalloc
from typing import Dict, List, Optional, Set, Tuple

from .cage_utils import enumerate_valid_cage_tuples
from .checker import verify_solution
from .models import Cage, Cell, Grid, Puzzle, SolveResult, SolverStats, TraceEvent


class _CSPTimeout(Exception):
    """Internal signal raised when wall-clock timeout expires."""


class _CSPBacktracker:
    """CSP Backtracker with row/col domain tracking and cage-tuple propagation."""

    def __init__(
        self,
        puzzle: Puzzle,
        deadline: Optional[float] = None,
        record_trace: bool = False,
        max_trace_steps: int = 1200,
    ) -> None:
        self.puzzle = puzzle
        self.n = puzzle.size
        self.deadline = deadline
        self.record_trace = record_trace
        self.max_trace_steps = max_trace_steps

        self.cell_to_cage: Dict[Cell, Cage] = puzzle.cell_to_cage_map()
        self.cell_index_in_cage: Dict[Cell, int] = {}
        self.cage_valid_tuples: Dict[str, List[Tuple[int, ...]]] = {}

        self.domains: List[List[Set[int]]] = [
            [set(range(1, self.n + 1)) for _ in range(self.n)] for _ in range(self.n)
        ]
        self.grid: Grid = [[0] * self.n for _ in range(self.n)]
        self.immediate_unsat = False

        # Node Consistency initialization from cage domains
        for cage in puzzle.cages:
            tuples = enumerate_valid_cage_tuples(cage, self.n)
            self.cage_valid_tuples[cage.id] = tuples
            if not tuples:
                self.immediate_unsat = True
            for idx, cell in enumerate(cage.cells):
                self.cell_index_in_cage[cell] = idx
                r, c = cell
                allowed = {tup[idx] for tup in tuples}
                self.domains[r][c] &= allowed
                if not self.domains[r][c]:
                    self.immediate_unsat = True

        self.decisions = 0
        self.propagations = 0
        self.backtracks = 0
        self._check_counter = 0

        self.trace: List[TraceEvent] = []
        self.trace_truncated = False
        self._step_counter = 0

        if self.record_trace:
            self._emit_trace(
                kind="init",
                depth=0,
                detail=(
                    f"Khởi tạo CSP Backtracking ({self.n}x{self.n}), "
                    "đã áp dụng Node Consistency từ các cage."
                ),
                snapshot=True,
            )

    def _snapshot(self) -> Grid:
        return [row[:] for row in self.grid]

    def _emit_trace(
        self,
        kind: str,
        depth: int,
        detail: str,
        cell: Optional[Cell] = None,
        value: Optional[int] = None,
        snapshot: bool = False,
    ) -> None:
        if not self.record_trace:
            return
        if len(self.trace) >= self.max_trace_steps:
            self.trace_truncated = True
            return
        self._step_counter += 1
        self.trace.append(
            TraceEvent(
                step=self._step_counter,
                kind=kind,
                cell=cell,
                value=value,
                var_name=f"X_{cell[0]}_{cell[1]}" if cell else None,
                depth=depth,
                detail=detail,
                grid=self._snapshot() if snapshot else None,
            )
        )

    def _check_timeout(self) -> None:
        if self.deadline is None:
            return
        self._check_counter += 1
        if (self._check_counter & 255) == 0 and time.perf_counter() >= self.deadline:
            raise _CSPTimeout()

    def _select_mrv_degree_cell(self) -> Optional[Cell]:
        """MRV (Minimum Remaining Values) with Degree heuristic tie-breaker."""
        best_cell: Optional[Cell] = None
        best_key = (10**9, 1)  # (domain_size, -degree)

        for r in range(self.n):
            for c in range(self.n):
                if self.grid[r][c] != 0:
                    continue
                dsize = len(self.domains[r][c])
                if dsize == 0:
                    return (r, c)
                # Degree = unassigned neighbors in row, column, and cage
                deg = 0
                for cc in range(self.n):
                    if cc != c and self.grid[r][cc] == 0:
                        deg += 1
                for rr in range(self.n):
                    if rr != r and self.grid[rr][c] == 0:
                        deg += 1
                cage = self.cell_to_cage[(r, c)]
                for cr, cc in cage.cells:
                    if cr != r and cc != c and self.grid[cr][cc] == 0:
                        deg += 1
                key = (dsize, -deg)
                if key < best_key:
                    best_key = key
                    best_cell = (r, c)
        return best_cell

    def _assign_and_propagate(
        self, r: int, c: int, val: int, depth: int
    ) -> Optional[Tuple[List[Tuple[int, int, int]], Optional[Tuple[str, List[Tuple[int, ...]]]]]]:
        """Apply Forward Checking (row/col) + cage-domain propagation.

        Returns undo log on success, or None if a domain becomes empty.
        """
        domain_undo: List[Tuple[int, int, int]] = []
        old_cage_tuples: Optional[Tuple[str, List[Tuple[int, ...]]]] = None

        self.grid[r][c] = val
        for removed in list(self.domains[r][c]):
            if removed != val:
                self.domains[r][c].remove(removed)
                domain_undo.append((r, c, removed))

        # 1. Row & Column Forward Checking
        for cc in range(self.n):
            if cc != c and self.grid[r][cc] == 0 and val in self.domains[r][cc]:
                self.domains[r][cc].remove(val)
                domain_undo.append((r, cc, val))
                self.propagations += 1
                if not self.domains[r][cc]:
                    self._undo(r, c, domain_undo, old_cage_tuples)
                    return None

        for rr in range(self.n):
            if rr != r and self.grid[rr][c] == 0 and val in self.domains[rr][c]:
                self.domains[rr][c].remove(val)
                domain_undo.append((rr, c, val))
                self.propagations += 1
                if not self.domains[rr][c]:
                    self._undo(r, c, domain_undo, old_cage_tuples)
                    return None

        # 2. Basic Cage-Domain Propagation
        cage = self.cell_to_cage[(r, c)]
        prev_tuples = self.cage_valid_tuples[cage.id]
        filtered_tuples: List[Tuple[int, ...]] = []
        for tup in prev_tuples:
            ok = True
            for (cr, cc), tv in zip(cage.cells, tup):
                if tv not in self.domains[cr][cc]:
                    ok = False
                    break
            if ok:
                filtered_tuples.append(tup)

        if not filtered_tuples:
            self._undo(r, c, domain_undo, old_cage_tuples)
            return None

        if len(filtered_tuples) != len(prev_tuples):
            old_cage_tuples = (cage.id, prev_tuples)
            self.cage_valid_tuples[cage.id] = filtered_tuples

        for idx, (cr, cc) in enumerate(cage.cells):
            if self.grid[cr][cc] != 0:
                continue
            supported = {tup[idx] for tup in filtered_tuples}
            to_prune = [v for v in self.domains[cr][cc] if v not in supported]
            for pv in to_prune:
                self.domains[cr][cc].remove(pv)
                domain_undo.append((cr, cc, pv))
                self.propagations += 1
            if not self.domains[cr][cc]:
                self._undo(r, c, domain_undo, old_cage_tuples)
                return None

        return domain_undo, old_cage_tuples

    def _undo(
        self,
        r: int,
        c: int,
        domain_undo: List[Tuple[int, int, int]],
        old_cage_tuples: Optional[Tuple[str, List[Tuple[int, ...]]]],
    ) -> None:
        self.grid[r][c] = 0
        for dr, dc, val in domain_undo:
            self.domains[dr][dc].add(val)
        if old_cage_tuples is not None:
            cid, prev = old_cage_tuples
            self.cage_valid_tuples[cid] = prev

    def search(self, max_solutions: int = 1) -> List[Grid]:
        """Search up to max_solutions grids."""
        if self.immediate_unsat:
            self._emit_trace(
                kind="unsat",
                depth=0,
                detail="Miền giá trị rỗng ngay sau bước Node Consistency.",
            )
            return []

        solutions: List[Grid] = []

        def dfs(depth: int) -> bool:
            self._check_timeout()
            cell = self._select_mrv_degree_cell()
            if cell is None:
                sol = self._snapshot()
                solutions.append(sol)
                self._emit_trace(
                    kind="solution",
                    depth=depth,
                    detail=f"Tìm thấy nghiệm hoàn chỉnh #{len(solutions)}.",
                    snapshot=True,
                )
                return len(solutions) >= max_solutions

            r, c = cell
            candidates = sorted(self.domains[r][c])
            if not candidates:
                self._emit_trace(
                    kind="conflict",
                    cell=(r, c),
                    depth=depth,
                    detail=f"Miền giá trị của ({r},{c}) rỗng.",
                )
                return False

            for val in candidates:
                self.decisions += 1
                self._emit_trace(
                    kind="decide",
                    cell=(r, c),
                    value=val,
                    depth=depth + 1,
                    detail=f"Thử ({r},{c}) = {val} (MRV domain={candidates})",
                )
                undo_info = self._assign_and_propagate(r, c, val, depth + 1)
                if undo_info is None:
                    self.backtracks += 1
                    self._emit_trace(
                        kind="conflict",
                        cell=(r, c),
                        value=val,
                        depth=depth + 1,
                        detail=f"Cắt tỉa Forward Checking / Cage Propagation khi thử ({r},{c}) = {val}.",
                    )
                    continue

                self._emit_trace(
                    kind="propagate",
                    cell=(r, c),
                    value=val,
                    depth=depth + 1,
                    detail=f"Gán ({r},{c}) = {val} & lan truyền miền hợp lệ.",
                    snapshot=True,
                )
                domain_undo, old_cage_tuples = undo_info
                if dfs(depth + 1):
                    self._undo(r, c, domain_undo, old_cage_tuples)
                    return True
                self._undo(r, c, domain_undo, old_cage_tuples)
                self.backtracks += 1
                self._emit_trace(
                    kind="backtrack",
                    cell=(r, c),
                    value=val,
                    depth=depth,
                    detail=f"Quay lui tại ({r},{c}) từ giá trị {val}.",
                    snapshot=True,
                )
            return False

        dfs(0)
        return solutions


def solve_kenken_backtracking(
    puzzle: Puzzle,
    check_unique: bool = False,
    timeout: float = 10.0,
    record_trace: bool = False,
) -> SolveResult:
    """Solve KenKen using baseline CSP Backtracking + Forward Checking + Cage Propagation."""
    tracemalloc.start()
    t_start = time.perf_counter()
    deadline = (t_start + timeout) if timeout and timeout > 0 else None

    bt = _CSPBacktracker(puzzle=puzzle, deadline=deadline, record_trace=record_trace)
    solutions: List[Grid] = []
    timed_out = False

    # First find 1 solution (recording trace), then optionally check 2nd solution
    try:
        sol1 = bt.search(max_solutions=1)
        solutions.extend(sol1)
    except _CSPTimeout:
        timed_out = True

    if timed_out:
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return SolveResult(
            solver="backtracking",
            status="TIMEOUT",
            uniqueness="UNKNOWN" if check_unique else "N/A",
            stats=SolverStats(
                num_vars=puzzle.size * puzzle.size,
                base_vars=puzzle.size * puzzle.size,
                decisions=bt.decisions,
                propagations=bt.propagations,
                backtracks=bt.backtracks,
                time_ms=round((time.perf_counter() - t_start) * 1000.0, 3),
                peak_ram_kb=round(peak / 1024.0, 2),
                encoding_used="csp_domains",
                notes="Quá thời gian giải CSP Backtracking.",
            ),
            trace=bt.trace,
            trace_truncated=bt.trace_truncated,
            error=f"TIMEOUT sau {timeout}s.",
        )

    if not solutions:
        _, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        return SolveResult(
            solver="backtracking",
            status="UNSAT",
            uniqueness="N/A",
            stats=SolverStats(
                num_vars=puzzle.size * puzzle.size,
                base_vars=puzzle.size * puzzle.size,
                decisions=bt.decisions,
                propagations=bt.propagations,
                backtracks=bt.backtracks,
                time_ms=round((time.perf_counter() - t_start) * 1000.0, 3),
                peak_ram_kb=round(peak / 1024.0, 2),
                encoding_used="csp_domains",
            ),
            trace=bt.trace,
            trace_truncated=bt.trace_truncated,
        )

    first_grid = solutions[0]
    verification = verify_solution(puzzle, first_grid)
    uniqueness = "N/A"
    second_grid: Optional[Grid] = None

    total_decisions = bt.decisions
    total_propagations = bt.propagations
    total_backtracks = bt.backtracks

    if check_unique:
        bt2 = _CSPBacktracker(puzzle=puzzle, deadline=deadline, record_trace=False)
        try:
            sols2 = bt2.search(max_solutions=2)
            total_decisions += bt2.decisions
            total_propagations += bt2.propagations
            total_backtracks += bt2.backtracks
            if len(sols2) >= 2:
                uniqueness = "MULTIPLE"
                second_grid = sols2[1]
            else:
                uniqueness = "UNIQUE"
        except _CSPTimeout:
            uniqueness = "UNKNOWN"
            total_decisions += bt2.decisions
            total_propagations += bt2.propagations
            total_backtracks += bt2.backtracks

    _, peak = tracemalloc.get_traced_memory()
    tracemalloc.stop()

    return SolveResult(
        solver="backtracking",
        status="SAT",
        uniqueness=uniqueness,
        grid=first_grid,
        second_grid=second_grid,
        verification=verification,
        stats=SolverStats(
            num_vars=puzzle.size * puzzle.size,
            base_vars=puzzle.size * puzzle.size,
            decisions=total_decisions,
            propagations=total_propagations,
            backtracks=total_backtracks,
            time_ms=round((time.perf_counter() - t_start) * 1000.0, 3),
            peak_ram_kb=round(peak / 1024.0, 2),
            encoding_used="csp_domains",
        ),
        trace=bt.trace,
        trace_truncated=bt.trace_truncated,
    )
