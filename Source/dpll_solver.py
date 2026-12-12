"""From-scratch DPLL SAT solver with unit propagation, optional pure-literal elimination,
blocking-clause uniqueness check, resource guards, and step-by-step trace recording."""

from __future__ import annotations

from collections import deque
import time
from typing import Dict, List, Optional, Tuple

from .checker import verify_solution
from .cnf_encoder import CNFInstance, build_blocking_clause, encode_puzzle_to_cnf
from .models import Grid, Puzzle, SolveResult, SolverStats, TraceEvent
from .solver_resources import measure_solver, solver_deadline


class _SolverTimeout(TimeoutError):
    """Internal signal raised when wall-clock timeout expires."""


class _DPLLCore:
    """Iterative-propagation, recursive-branching DPLL engine with O(occ) undo trail."""

    def __init__(
        self,
        num_vars: int,
        base_vars: int,
        raw_clauses: List[List[int]],
        var_to_cell: Dict[int, Tuple[int, int, int]],
        var_names: Dict[int, str],
        size: int,
        use_pure_literal: bool = False,
        deadline: Optional[float] = None,
        record_trace: bool = False,
        max_trace_steps: int = 1200,
    ) -> None:
        self.num_vars = num_vars
        self.base_vars = base_vars
        self.var_to_cell = var_to_cell
        self.var_names = var_names
        self.size = size
        self.use_pure_literal = use_pure_literal
        self.deadline = deadline
        self.record_trace = record_trace
        self.max_trace_steps = max_trace_steps
        self._check_counter = 0
        self._solution_depth = 0
        self._check_timeout(force=True)

        # Preprocess clauses: deduplicate literals and drop tautologies
        self.clauses: List[List[int]] = []
        self.immediate_unsat = False
        for cl in raw_clauses:
            self._check_timeout()
            seen: set[int] = set()
            tautology = False
            cleaned: List[int] = []
            for lit in cl:
                if -lit in seen:
                    tautology = True
                    break
                if lit not in seen:
                    seen.add(lit)
                    cleaned.append(lit)
            if tautology:
                continue
            if not cleaned:
                self.immediate_unsat = True
                self.clauses.append(cleaned)
                break
            self.clauses.append(cleaned)

        self.num_clauses = len(self.clauses)
        self.val: List[int] = [0] * (num_vars + 1)  # 0 unassigned, 1 True, -1 False
        self.sat_count: List[int] = [0] * self.num_clauses
        self.rem_count: List[int] = [len(cl) for cl in self.clauses]
        self.pos_occ: List[List[int]] = [[] for _ in range(num_vars + 1)]
        self.neg_occ: List[List[int]] = [[] for _ in range(num_vars + 1)]
        for ci, cl in enumerate(self.clauses):
            self._check_timeout()
            for lit in cl:
                if lit > 0:
                    self.pos_occ[lit].append(ci)
                else:
                    self.neg_occ[-lit].append(ci)

        self.trail: List[int] = []
        self.decisions = 0
        self.propagations = 0
        self.backtracks = 0

        self.trace: List[TraceEvent] = []
        self.trace_truncated = False
        self._step_counter = 0

        if self.record_trace:
            self._emit_trace(
                kind="init",
                depth=0,
                detail=f"Khởi tạo DPLL với {num_vars} biến, {self.num_clauses} mệnh đề CNF.",
                snapshot=True,
            )

    def _current_grid_snapshot(self) -> Grid:
        grid = [[0] * self.size for _ in range(self.size)]
        for vid in range(1, self.base_vars + 1):
            if self.val[vid] == 1:
                r, c, v = self.var_to_cell[vid]
                grid[r][c] = v
        return grid

    def _emit_trace(
        self,
        kind: str,
        depth: int,
        detail: str,
        var: Optional[int] = None,
        snapshot: bool = False,
        terminal: bool = False,
    ) -> None:
        if not self.record_trace:
            return
        # Reserve space after the search log for the outcome and optional uniqueness summary.
        if not terminal and len(self.trace) >= self.max_trace_steps:
            self.trace_truncated = True
            return
        self._step_counter += 1
        cell: Optional[Tuple[int, int]] = None
        value: Optional[int] = None
        var_name: Optional[str] = None
        if var is not None:
            var_name = self.var_names.get(var, f"V{var}")
            if var in self.var_to_cell:
                r, c, v = self.var_to_cell[var]
                cell = (r, c)
                value = v
                if self.val[var] == 1:
                    snapshot = True
        self.trace.append(
            TraceEvent(
                step=self._step_counter,
                kind=kind,
                cell=cell,
                value=value,
                var_name=var_name,
                depth=depth,
                detail=detail,
                grid=self._current_grid_snapshot() if snapshot else None,
            )
        )

    def _check_timeout(self, force: bool = False) -> None:
        if self.deadline is None:
            return
        self._check_counter += 1
        if (force or (self._check_counter & 511) == 0) and time.perf_counter() >= self.deadline:
            raise _SolverTimeout()

    def _assign_literal(self, lit: int, unit_queue: deque[int]) -> bool:
        """Assign literal to True, update clause counters, return False on conflict."""
        var = abs(lit)
        want = 1 if lit > 0 else -1
        cur = self.val[var]
        if cur != 0:
            return cur == want

        self.val[var] = want
        self.trail.append(var)

        sat_list = self.pos_occ[var] if want == 1 else self.neg_occ[var]
        unsat_list = self.neg_occ[var] if want == 1 else self.pos_occ[var]

        for ci in sat_list:
            self.sat_count[ci] += 1
            self.rem_count[ci] -= 1

        conflict = False
        for ci in unsat_list:
            new_rem = self.rem_count[ci] - 1
            self.rem_count[ci] = new_rem
            if self.sat_count[ci] == 0:
                if new_rem == 0:
                    conflict = True  # keep updating so _rollback stays consistent
                elif new_rem == 1:
                    unit_queue.append(ci)
        return not conflict

    def _rollback(self, trail_mark: int) -> None:
        """Undo variable assignments back to trail_mark."""
        while len(self.trail) > trail_mark:
            var = self.trail.pop()
            was = self.val[var]
            self.val[var] = 0
            sat_list = self.pos_occ[var] if was == 1 else self.neg_occ[var]
            unsat_list = self.neg_occ[var] if was == 1 else self.pos_occ[var]
            for ci in sat_list:
                self.sat_count[ci] -= 1
                self.rem_count[ci] += 1
            for ci in unsat_list:
                self.rem_count[ci] += 1

    def _find_unassigned_literal(self, ci: int) -> Optional[int]:
        for lit in self.clauses[ci]:
            if self.val[abs(lit)] == 0:
                return lit
        return None

    def _propagate_units(
        self, unit_queue: deque[int], depth: int, eliminate_pure: bool = True
    ) -> bool:
        """Exhaustively propagate all unit clauses in queue; return False on conflict."""
        while unit_queue:
            self._check_timeout()
            ci = unit_queue.popleft()
            if self.sat_count[ci] > 0:
                continue
            if self.rem_count[ci] == 0:
                return False
            if self.rem_count[ci] > 1:
                continue
            lit = self._find_unassigned_literal(ci)
            if lit is None:
                return False
            self.propagations += 1
            if not self._assign_literal(lit, unit_queue):
                if self.record_trace:
                    v = abs(lit)
                    self._emit_trace(
                        kind="conflict",
                        var=v,
                        depth=depth,
                        detail=f"Mâu thuẫn (Empty Clause) khi lan truyền {self.var_names.get(v, v)}={'True' if lit > 0 else 'False'}.",
                    )
                return False
            v = abs(lit)
            if self.record_trace and v in self.var_to_cell and lit > 0:
                r, c, val_num = self.var_to_cell[v]
                self._emit_trace(
                    kind="propagate",
                    var=v,
                    depth=depth,
                    detail=f"Unit Propagation: ({r},{c}) = {val_num} [{self.var_names.get(v)}]",
                    snapshot=True,
                )

        if self.use_pure_literal and eliminate_pure:
            # Optional Pure Literal Elimination matching Lecture Slide 39
            while True:
                self._check_timeout(force=True)
                pos_seen = [False] * (self.num_vars + 1)
                neg_seen = [False] * (self.num_vars + 1)
                for ci in range(self.num_clauses):
                    self._check_timeout()
                    if self.sat_count[ci] > 0:
                        continue
                    for lit in self.clauses[ci]:
                        v = abs(lit)
                        if self.val[v] != 0:
                            continue
                        if lit > 0:
                            pos_seen[v] = True
                        else:
                            neg_seen[v] = True
                pure_assigned = False
                for v in range(1, self.num_vars + 1):
                    self._check_timeout()
                    if self.val[v] != 0:
                        continue
                    if pos_seen[v] and not neg_seen[v]:
                        pure_assigned = True
                        if not self._assign_literal(v, unit_queue):
                            return False
                    elif neg_seen[v] and not pos_seen[v]:
                        pure_assigned = True
                        if not self._assign_literal(-v, unit_queue):
                            return False
                if unit_queue and not self._propagate_units(unit_queue, depth, eliminate_pure=False):
                    return False
                if not pure_assigned:
                    break
        return True

    def _choose_branch_literal(self) -> Optional[int]:
        """MOMS heuristic: pick unassigned literal from shortest unsatisfied clause.

        Returns None iff all clauses are satisfied (SAT).
        """
        min_rem = 10**9
        min_clauses: List[int] = []
        next_check = 512
        for ci in range(self.num_clauses):
            if ci == next_check:
                self._check_timeout(force=True)
                next_check += 512
            if self.sat_count[ci] == 0:
                r = self.rem_count[ci]
                if r == 0:
                    return 0  # signal immediate conflict
                if r < min_rem:
                    min_rem = r
                    min_clauses = [ci]
                elif r == min_rem:
                    min_clauses.append(ci)

        if not min_clauses:
            return None  # All clauses satisfied

        # Score variables in shortest unsatisfied clauses (prefer base variables & high occurrence)
        pos_score: Dict[int, int] = {}
        neg_score: Dict[int, int] = {}
        next_check = 512
        for idx, ci in enumerate(min_clauses):
            if idx == next_check:
                self._check_timeout(force=True)
                next_check += 512
            for lit in self.clauses[ci]:
                v = abs(lit)
                if self.val[v] != 0:
                    continue
                if lit > 0:
                    pos_score[v] = pos_score.get(v, 0) + 1
                else:
                    neg_score[v] = neg_score.get(v, 0) + 1

        best_var = 0
        best_key = (-1, -1)
        all_candidates = set(pos_score.keys()) | set(neg_score.keys())
        for v in all_candidates:
            total = pos_score.get(v, 0) + neg_score.get(v, 0)
            is_base = 1 if v <= self.base_vars else 0
            key = (total, is_base)
            if key > best_key:
                best_key = key
                best_var = v

        # Prefer trying True when variable appears positively in short clauses (triggers strong Latin propagation)
        if pos_score.get(best_var, 0) >= neg_score.get(best_var, 0):
            return best_var
        return -best_var

    def solve(self) -> bool:
        """Run DPLL search; raise _SolverTimeout if the deadline expires."""
        self._check_timeout(force=True)
        sat = False
        if not self.immediate_unsat:
            init_units: deque[int] = deque()
            for ci in range(self.num_clauses):
                self._check_timeout()
                if self.rem_count[ci] == 1:
                    init_units.append(ci)
            sat = self._propagate_units(init_units, depth=0) and self._search(depth=0)

        self._check_timeout(force=True)
        self._emit_trace(
            kind="solution" if sat else "unsat",
            depth=self._solution_depth if sat else 0,
            detail=(
                "Tất cả các mệnh đề CNF đều thỏa mãn (SAT)."
                if sat else "Không còn nhánh nào thỏa mãn (UNSAT)."
            ),
            snapshot=True,
            terminal=True,
        )
        return sat

    def _search(self, depth: int) -> bool:
        self._check_timeout()
        lit = self._choose_branch_literal()
        if lit is None:
            self._solution_depth = depth
            return True
        if lit == 0:
            return False

        var = abs(lit)
        for idx, branch_lit in enumerate((lit, -lit)):
            self.decisions += 1
            trail_mark = len(self.trail)
            q: deque[int] = deque()
            assigned = self._assign_literal(branch_lit, q)
            if self.record_trace:
                sign_str = "True" if branch_lit > 0 else "False"
                vname = self.var_names.get(var, f"V{var}")
                self._emit_trace(
                    kind="decide",
                    var=var,
                    depth=depth + 1,
                    detail=f"{'Nhánh 1' if idx == 0 else 'Nhánh 2'}: Thử {vname} = {sign_str}",
                )

            if assigned and self._propagate_units(q, depth + 1) and self._search(depth + 1):
                return True

            self._rollback(trail_mark)
            self.backtracks += 1
            if self.record_trace:
                self._emit_trace(
                    kind="backtrack",
                    var=var,
                    depth=depth,
                    detail=f"Quay lui từ {self.var_names.get(var, var)} = {'True' if branch_lit > 0 else 'False'}",
                    snapshot=True,
                )
        return False

    def extract_grid(self) -> Optional[Grid]:
        """Convert true base variables into N×N grid (0 if any cell unassigned)."""
        grid = [[0] * self.size for _ in range(self.size)]
        for vid in range(1, self.base_vars + 1):
            if self.val[vid] == 1:
                r, c, v = self.var_to_cell[vid]
                grid[r][c] = v
        if any(grid[r][c] == 0 for r in range(self.size) for c in range(self.size)):
            return None
        return grid


def solve_kenken_dpll(
    puzzle: Puzzle,
    encoding: str = "auto",
    check_unique: bool = False,
    timeout: float = 10.0,
    use_pure_literal: bool = False,
    record_trace: bool = False,
) -> SolveResult:
    """Ground puzzle to CNF and solve with custom DPLL (+ optional blocking-clause uniqueness)."""
    t_start = time.perf_counter()
    deadline = solver_deadline(t_start, timeout)
    stats = SolverStats(encoding_used=encoding)
    result = SolveResult(solver="dpll", status="UNSAT", stats=stats)
    core: Optional[_DPLLCore] = None
    core_2: Optional[_DPLLCore] = None

    try:
        with measure_solver(stats, t_start, deadline):
            cnf: CNFInstance = encode_puzzle_to_cnf(puzzle, encoding=encoding, deadline=deadline)
            stats.num_vars = cnf.num_vars
            stats.base_vars = cnf.base_vars
            stats.aux_vars = cnf.aux_vars
            stats.num_clauses = len(cnf.clauses)
            core = _DPLLCore(
                cnf.num_vars, cnf.base_vars, cnf.clauses, cnf.var_to_cell, cnf.var_names,
                puzzle.size, use_pure_literal, deadline, record_trace,
            )
            if not core.solve():
                return result

            first_grid = core.extract_grid()
            result.verification = verify_solution(puzzle, first_grid)
            if first_grid is None or not result.verification["valid"]:
                result.status = "INVALID"
                result.error = "Checker không xác nhận được nghiệm DPLL."
                return result

            result.status = "SAT"
            result.grid = first_grid
            if not check_unique:
                return result

            result.uniqueness = "UNKNOWN"
            blocking_clause = build_blocking_clause(first_grid, puzzle.size)
            clauses_2 = cnf.clauses + [blocking_clause]
            stats.num_clauses = len(clauses_2)
            core_2 = _DPLLCore(
                cnf.num_vars, cnf.base_vars, clauses_2, cnf.var_to_cell, cnf.var_names,
                puzzle.size, use_pure_literal, deadline,
            )
            if core_2.solve():
                second_grid = core_2.extract_grid()
                verification = verify_solution(puzzle, second_grid)
                if second_grid is not None and second_grid != first_grid and verification["valid"]:
                    result.second_grid = second_grid
                    result.uniqueness = "MULTIPLE"
                else:
                    result.error = "Checker không xác nhận được nghiệm DPLL thứ hai khác nghiệm đầu."
            else:
                result.uniqueness = "UNIQUE"
    except (TimeoutError, MemoryError) as exc:
        exhausted = "OUT_OF_MEMORY" if isinstance(exc, MemoryError) else "TIMEOUT"
        result.error = str(exc) or (
            "Hết bộ nhớ khi giải DPLL." if exhausted == "OUT_OF_MEMORY"
            else f"TIMEOUT sau {timeout}s."
        )
        if result.status != "SAT":
            result.status = exhausted
            result.uniqueness = "UNKNOWN" if check_unique else "N/A"
    finally:
        for engine in (core, core_2):
            if engine is not None:
                stats.decisions += engine.decisions
                stats.propagations += engine.propagations
                stats.backtracks += engine.backtracks
        stats.notes = result.error
        if core is not None:
            if result.status == "TIMEOUT":
                core._emit_trace(
                    kind="timeout", depth=0, detail=result.error, snapshot=True, terminal=True
                )
            elif result.status == "SAT" and check_unique:
                core._emit_trace(
                    kind="uniqueness",
                    depth=0,
                    detail=f"Blocking Clause · Kiểm tra tính duy nhất: {result.uniqueness}.",
                    terminal=True,
                )
            result.trace = core.trace
            result.trace_truncated = core.trace_truncated
        elif record_trace and result.status == "TIMEOUT":
            result.trace.append(TraceEvent(step=1, kind="timeout", detail=result.error))

    return result
