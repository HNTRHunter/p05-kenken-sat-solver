"""Automated test suite for P05 KenKen SAT & Logic Puzzle Solver."""

from __future__ import annotations

from contextlib import redirect_stderr, redirect_stdout
import csv
from http.client import HTTPConnection
from io import StringIO
import itertools
import json
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import tracemalloc
import unittest
from unittest.mock import patch

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from main import main
from Source import backtracking_solver, benchmark, dpll_solver
from Source.backtracking_solver import solve_kenken_backtracking
from Source.benchmark import run_benchmark
from Source.cage_utils import (
    check_cage_values,
    enumerate_forbidden_cage_tuples,
    enumerate_valid_cage_tuples,
)
from Source.checker import cage_arithmetic_ok, verify_solution
from Source.cnf_encoder import build_blocking_clause, encode_puzzle_to_cnf
from Source.dpll_solver import solve_kenken_dpll
from Source.gui_server import (
    _bind_server,
    create_handler_class,
    handle_check_grid_request,
    handle_solve_request,
    handle_validate_request,
)
from Source.models import Cage, Puzzle, SolverStats
from Source.solver_resources import measure_solver, memory_tracing
from Source.validator import load_and_validate_puzzle, validate_puzzle_data

TESTS_DIR = ROOT_DIR / "tests"


class TestValidatorAndChecker(unittest.TestCase):
    """Validate schema rules and independent solution checking."""

    def test_valid_pdf_sample(self) -> None:
        ok, errs, puz = load_and_validate_puzzle(TESTS_DIR / "test_01_3x3_pdf_sample.json")
        self.assertTrue(ok, errs)
        self.assertIsNotNone(puz)
        assert puz is not None
        sample_grid = [[1, 2, 3], [2, 3, 1], [3, 1, 2]]
        ver = verify_solution(puz, sample_grid)
        self.assertTrue(ver["valid"], ver)

    def test_checker_rejects_broken_grid(self) -> None:
        _, _, puz = load_and_validate_puzzle(TESTS_DIR / "test_01_3x3_pdf_sample.json")
        assert puz is not None
        bad_grid = [[2, 1, 3], [1, 3, 2], [3, 2, 1]]  # cage C=1+3=4 != 5
        ver = verify_solution(puz, bad_grid)
        self.assertFalse(ver["valid"])
        self.assertTrue(ver["row_ok"])
        self.assertTrue(ver["col_ok"])
        self.assertFalse(ver["cages_ok"])

    def test_invalid_disconnected_cage(self) -> None:
        ok, errs, puz = load_and_validate_puzzle(TESTS_DIR / "test_13_invalid_disconnected.json")
        self.assertFalse(ok)
        self.assertIsNone(puz)
        self.assertTrue(any("liên thông" in e for e in errs))

    def test_invalid_arity_and_partition(self) -> None:
        bad_payload = {
            "size": 3,
            "cages": [
                {"id": "A", "op": "-", "target": 1, "cells": [[0, 0], [0, 1], [0, 2]]},
                {"id": "B", "op": "=", "target": 2, "cells": [[1, 0], [1, 1]]},
            ],
        }
        ok, errs, puz = validate_puzzle_data(bad_payload)
        self.assertFalse(ok)
        self.assertIsNone(puz)
        self.assertGreaterEqual(len(errs), 2)


    def test_checker_arithmetic_agrees_with_encoder_on_small_cases(self) -> None:
        # Two separate implementations must agree everywhere; a bug in either one shows up here.
        for op, lengths in (("=", (1, 2)), ("+", (1, 2, 3)), ("x", (1, 2, 3)), ("-", (1, 2, 3)), ("/", (1, 2, 3))):
            for length in lengths:
                for values in itertools.product(range(1, 5), repeat=length):
                    for target in range(0, 65):
                        with self.subTest(op=op, values=values, target=target):
                            self.assertEqual(
                                cage_arithmetic_ok(op, target, values),
                                check_cage_values(op, target, values),
                            )

    def test_checker_does_not_rely_on_encoder_arithmetic(self) -> None:
        _, _, puz = load_and_validate_puzzle(TESTS_DIR / "test_01_3x3_pdf_sample.json")
        assert puz is not None
        latin_but_wrong = [[2, 1, 3], [1, 3, 2], [3, 2, 1]]  # valid rows/cols, broken cages
        self.assertFalse(verify_solution(puz, latin_but_wrong)["cages_ok"])
        # Even if the encoder's cage arithmetic were broken, the checker must still say no.
        with patch("Source.cage_utils.check_cage_values", return_value=True):
            ver = verify_solution(puz, latin_but_wrong)
        self.assertTrue(ver["row_ok"] and ver["col_ok"])
        self.assertFalse(ver["cages_ok"])
        self.assertFalse(ver["valid"])


class TestCNFEncodingAndSolvers(unittest.TestCase):
    """Cross-verify CNF encodings, DPLL (with/without Pure Literal), and CSP Backtracking."""

    def test_blocking_clause_only_uses_base_variables(self) -> None:
        _, _, puz = load_and_validate_puzzle(TESTS_DIR / "test_08_5x5_unique_standard.json")
        assert puz is not None
        res = solve_kenken_dpll(puz, encoding="selector", check_unique=True, timeout=10.0)
        self.assertEqual(res.status, "SAT")
        self.assertIsNotNone(res.grid)
        assert res.grid is not None
        bc = build_blocking_clause(res.grid, puz.size)
        self.assertEqual(len(bc), puz.size * puz.size)
        base_limit = puz.size ** 3
        self.assertTrue(all(1 <= -lit <= base_limit for lit in bc))

    def test_all_13_standardized_puzzles_agree(self) -> None:
        json_files = sorted(TESTS_DIR.glob("test_*.json"))
        self.assertGreaterEqual(len(json_files), 13)

        for jf in json_files:
            raw = json.loads(jf.read_text(encoding="utf-8"))
            expected_status = raw.get("meta", {}).get("expected_status", "")
            expected_unique = raw.get("meta", {}).get("expected_uniqueness", "")

            ok, errs, puz = validate_puzzle_data(raw, fallback_name=jf.stem)
            if expected_status == "INVALID":
                self.assertFalse(ok, f"{jf.name} expected INVALID")
                continue

            self.assertTrue(ok, f"{jf.name} failed validation: {errs}")
            assert puz is not None

            bt = solve_kenken_backtracking(puz, check_unique=True, timeout=15.0)
            dp_auto = solve_kenken_dpll(puz, encoding="auto", check_unique=True, timeout=15.0)
            dp_sel = solve_kenken_dpll(puz, encoding="selector", check_unique=True, timeout=15.0)

            self.assertEqual(bt.status, expected_status, f"{jf.name} BT status")
            self.assertEqual(dp_auto.status, expected_status, f"{jf.name} DPLL-auto status")
            self.assertEqual(dp_sel.status, expected_status, f"{jf.name} DPLL-selector status")

            if expected_unique:
                self.assertEqual(bt.uniqueness, expected_unique, f"{jf.name} BT unique")
                self.assertEqual(dp_auto.uniqueness, expected_unique, f"{jf.name} DPLL-auto unique")
                self.assertEqual(dp_sel.uniqueness, expected_unique, f"{jf.name} DPLL-selector unique")

            if expected_status == "SAT":
                self.assertTrue(bt.verification and bt.verification["valid"], f"{jf.name} BT verification")
                self.assertTrue(dp_auto.verification and dp_auto.verification["valid"], f"{jf.name} DPLL verification")
                self.assertTrue(dp_sel.verification and dp_sel.verification["valid"], f"{jf.name} DPLL-sel verification")
                if expected_unique == "MULTIPLE":
                    self.assertIsNotNone(dp_auto.second_grid)
                    self.assertNotEqual(dp_auto.grid, dp_auto.second_grid)
                    ver2 = verify_solution(puz, dp_auto.second_grid)
                    self.assertTrue(ver2["valid"])

    def test_pure_literal_and_forbidden_equivalence(self) -> None:
        for fname in ("test_01_3x3_pdf_sample.json", "test_02_3x3_unique_sub_div.json", "test_06_4x4_unique_all_ops.json"):
            _, _, puz = load_and_validate_puzzle(TESTS_DIR / fname)
            assert puz is not None
            dp_forb = solve_kenken_dpll(puz, encoding="forbidden", check_unique=True, timeout=10.0)
            dp_pure = solve_kenken_dpll(puz, encoding="auto", check_unique=True, use_pure_literal=True, timeout=10.0)
            self.assertEqual(dp_forb.status, "SAT")
            self.assertEqual(dp_forb.uniqueness, "UNIQUE")
            self.assertEqual(dp_pure.status, "SAT")
            self.assertEqual(dp_pure.uniqueness, "UNIQUE")
            self.assertEqual(dp_forb.grid, dp_pure.grid)

    def test_cnf_selector_reduces_clauses_on_large_cages(self) -> None:
        _, _, puz = load_and_validate_puzzle(TESTS_DIR / "test_12_6x6_hard_large_cages.json")
        assert puz is not None
        cnf_forb = encode_puzzle_to_cnf(puz, encoding="forbidden")
        cnf_sel = encode_puzzle_to_cnf(puz, encoding="selector")
        self.assertGreater(len(cnf_forb.clauses), len(cnf_sel.clauses))
        self.assertEqual(cnf_forb.aux_vars, 0)
        self.assertGreater(cnf_sel.aux_vars, 0)

    def test_dpll_rollback_restores_clause_counters(self) -> None:
        """Regression: a conflict inside _assign_literal must not corrupt rem_count on rollback."""
        from Source.dpll_solver import _DPLLCore

        _, _, puz = load_and_validate_puzzle(TESTS_DIR / "test_11_6x6_unique_standard.json")
        assert puz is not None
        cnf = encode_puzzle_to_cnf(puz, encoding="forbidden")
        core = _DPLLCore(
            num_vars=cnf.num_vars,
            base_vars=cnf.base_vars,
            raw_clauses=cnf.clauses,
            var_to_cell=cnf.var_to_cell,
            var_names=cnf.var_names,
            size=puz.size,
            deadline=time.perf_counter() + 15.0,
        )
        self.assertTrue(core.solve())
        self.assertGreater(core.backtracks, 0)  # conflicts actually happened
        core._rollback(0)
        for ci, cl in enumerate(core.clauses):
            self.assertEqual(core.rem_count[ci], len(cl), f"clause {ci} rem_count drifted")
            self.assertEqual(core.sat_count[ci], 0, f"clause {ci} sat_count drifted")

        res = solve_kenken_dpll(puz, encoding="forbidden", check_unique=True, timeout=15.0)
        self.assertEqual(res.status, "SAT")
        self.assertEqual(res.uniqueness, "UNIQUE")

    def test_trace_recording(self) -> None:
        _, _, puz = load_and_validate_puzzle(TESTS_DIR / "test_05_4x4_unique_easy.json")
        assert puz is not None
        dp = solve_kenken_dpll(puz, encoding="auto", record_trace=True)
        bt = solve_kenken_backtracking(puz, record_trace=True)
        self.assertGreater(len(dp.trace), 5)
        self.assertGreater(len(bt.trace), 5)
        self.assertEqual(dp.trace[-1].kind, "solution")
        self.assertEqual(bt.trace[-1].kind, "solution")

    def test_timeout_never_returns_unsat(self) -> None:
        _, _, puz = load_and_validate_puzzle(TESTS_DIR / "test_12_6x6_hard_large_cages.json")
        assert puz is not None
        res_dp = solve_kenken_dpll(puz, encoding="selector", check_unique=True, timeout=1e-7)
        self.assertIn(res_dp.status, ("TIMEOUT", "SAT"))
        self.assertNotEqual(res_dp.status, "UNSAT")

        res_bt = solve_kenken_backtracking(puz, check_unique=True, timeout=1e-7)
        self.assertIn(res_bt.status, ("TIMEOUT", "SAT"))
        self.assertNotEqual(res_bt.status, "UNSAT")

    def test_gui_api_handlers(self) -> None:
        raw = json.loads((TESTS_DIR / "test_01_3x3_pdf_sample.json").read_text(encoding="utf-8"))
        val_resp = handle_validate_request({"puzzle": raw})
        self.assertTrue(val_resp["valid"])
        solve_resp = handle_solve_request(
            {
                "puzzle": raw,
                "solver": "both",
                "encoding": "auto",
                "mode": "check-unique",
                "record_trace": True,
            }
        )
        self.assertEqual(solve_resp["status"], "OK")
        self.assertEqual(solve_resp["results"]["dpll"]["status"], "SAT")
        self.assertEqual(solve_resp["results"]["dpll"]["uniqueness"], "UNIQUE")
        self.assertGreater(len(solve_resp["results"]["dpll"]["trace"]), 0)
        self.assertGreater(len(solve_resp["results"]["backtracking"]["trace"]), 0)
        chk_resp = handle_check_grid_request(
            {"puzzle": raw, "grid": solve_resp["results"]["dpll"]["grid"]}
        )
        self.assertTrue(chk_resp["verification"]["valid"])

    def test_gui_bind_fallback_when_port_busy(self) -> None:
        handler_cls = create_handler_class(TESTS_DIR)
        blocker = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            blocker.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        blocker.bind(("127.0.0.1", 0))
        blocker.listen(1)
        busy_port = int(blocker.getsockname()[1])
        fallback_srv = None
        try:
            fallback_srv, actual_port = _bind_server("127.0.0.1", busy_port, handler_cls)
            self.assertNotEqual(actual_port, busy_port)
            self.assertGreater(actual_port, 0)
        finally:
            if fallback_srv is not None:
                fallback_srv.server_close()
            blocker.close()


class TestInputGuards(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = {
            "size": 2,
            "cages": [
                {"id": "A", "op": "+", "target": 3, "cells": [[0, 0], [0, 1]]},
                {"id": "B", "op": "+", "target": 3, "cells": [[1, 0], [1, 1]]},
            ],
        }
        ok, errors, puzzle = validate_puzzle_data(self.raw)
        self.assertTrue(ok, errors)
        assert puzzle is not None
        self.puzzle = puzzle

    def test_checker_rejects_malformed_grids_before_cage_arithmetic(self) -> None:
        grids = [
            None, [[1, 2]], [[1, 2], [2]], [[1, 2], "21"],
            [[1, 2], [2, "1"]], [[1, 2], [2, True]], [[1, 2], [2, 1.0]],
            [[1, 2], [2, {}]],
        ]
        with patch("Source.checker.cage_arithmetic_ok") as check_values:
            for grid in grids:
                with self.subTest(grid=grid):
                    self.assertFalse(verify_solution(self.puzzle, grid)["valid"])
            check_values.assert_not_called()

    def test_checker_skips_out_of_range_values_in_cage_arithmetic(self) -> None:
        for invalid in (0, 3):
            with self.subTest(invalid=invalid):
                with patch("Source.checker.cage_arithmetic_ok", return_value=True) as check_values:
                    ver = verify_solution(self.puzzle, [[invalid, 2], [2, 1]])
                    self.assertFalse(ver["valid"])
                    self.assertFalse(ver["cage_results"][0]["ok"])
                    check_values.assert_called_once_with("+", 3, [2, 1])

    def test_checker_evaluates_rows_and_columns_independently(self) -> None:
        ver = verify_solution(self.puzzle, [[1, 1], [2, 2]])
        self.assertFalse(ver["row_ok"])
        self.assertTrue(ver["col_ok"])
        ver = verify_solution(self.puzzle, [[1, 2], [1, 2]])
        self.assertTrue(ver["row_ok"])
        self.assertFalse(ver["col_ok"])

    def test_blocking_clause_rejects_invalid_grid(self) -> None:
        for grid in (
            [[1, 2]], [[1, 2], [1]], [[1, 2], (2, 1)],
            [[0, 2], [2, 1]], [[3, 2], [2, 1]], [[True, 2], [2, 1]],
            [[1, 2], [2, "1"]],
        ):
            with self.subTest(grid=grid), self.assertRaises(ValueError):
                build_blocking_clause(grid, self.puzzle.size)
        self.assertEqual(build_blocking_clause([[1, 2], [2, 1]], 2), [-1, -4, -6, -7])

    def test_tuple_limits_and_deadlines_are_enforced_in_all_encodings(self) -> None:
        cage = self.puzzle.cages[0]
        self.assertEqual(len(enumerate_valid_cage_tuples(cage, 2, max_valid_tuples=2)), 2)
        for encoding in ("auto", "forbidden", "selector"):
            with self.subTest(encoding=encoding), self.assertRaises(MemoryError):
                encode_puzzle_to_cnf(self.puzzle, encoding, max_valid_tuples=1)
        with self.assertRaises(TimeoutError):
            encode_puzzle_to_cnf(self.puzzle, deadline=time.perf_counter() - 1)
        for enumerate_tuples in (enumerate_valid_cage_tuples, enumerate_forbidden_cage_tuples):
            with self.subTest(enumerator=enumerate_tuples.__name__):
                with patch("Source.cage_utils.time.perf_counter", side_effect=[0.0, 1.0]):
                    with self.assertRaisesRegex(TimeoutError, "sinh tổ hợp / mã hóa CNF"):
                        enumerate_tuples(cage, 2, deadline=1.0)
        large_cage = Cage("row", "+", 78, tuple((0, c) for c in range(12)))
        with self.assertRaises(MemoryError):
            enumerate_valid_cage_tuples(large_cage, 12, max_valid_tuples=4)


class TestSolverHardening(unittest.TestCase):
    def _fixture(self, name: str) -> Puzzle:
        ok, errors, puzzle = load_and_validate_puzzle(TESTS_DIR / name)
        self.assertTrue(ok, errors)
        assert puzzle is not None
        return puzzle

    def test_large_cage_stops_cleanly_in_both_solvers(self) -> None:
        ok, errors, puzzle = validate_puzzle_data({
            "size": 12,
            "cages": [
                {"id": f"row_{r}", "op": "+", "target": 78, "cells": [[r, c] for c in range(12)]}
                for r in range(12)
            ],
        })
        self.assertTrue(ok, errors)
        assert puzzle is not None
        for solver in (solve_kenken_dpll, solve_kenken_backtracking):
            with self.subTest(solver=solver.__name__):
                result = solver(puzzle, check_unique=True, timeout=0.1)
                self.assertIn(result.status, ("TIMEOUT", "OUT_OF_MEMORY"))
                self.assertEqual(result.uniqueness, "UNKNOWN")
                self.assertIsNone(result.grid)
        self.assertEqual(solve_kenken_dpll(puzzle, encoding="forbidden").status, "OUT_OF_MEMORY")

    def test_nonfinite_timeouts_are_rejected_by_both_solvers(self) -> None:
        puzzle = self._fixture("test_01_3x3_pdf_sample.json")
        for solver in (solve_kenken_dpll, solve_kenken_backtracking):
            for timeout in (float("nan"), float("inf"), -float("inf")):
                with self.subTest(solver=solver.__name__, timeout=timeout), self.assertRaises(ValueError):
                    solver(puzzle, timeout=timeout)

    def test_resources_are_handled_during_initialization_and_search_of_either_pass(self) -> None:
        puzzle = self._fixture("test_01_3x3_pdf_sample.json")
        configurations = (
            (dpll_solver, "_DPLLCore", "solve", solve_kenken_dpll),
            (backtracking_solver, "_CSPBacktracker", "search", solve_kenken_backtracking),
        )
        for module, class_name, method_name, solver in configurations:
            engine = getattr(module, class_name)
            for stage, owner, name in (
                ("initialization", module, class_name),
                ("search", engine, method_name),
            ):
                original = getattr(owner, name)
                for fail_on in (1, 2):
                    for failure, status in ((TimeoutError, "TIMEOUT"), (MemoryError, "OUT_OF_MEMORY")):
                        with self.subTest(solver=solver.__name__, stage=stage, fail_on=fail_on, failure=failure):
                            def fail_pass(*args, **kwargs):
                                if mocked.call_count == fail_on:
                                    raise failure("Injected resource limit")
                                return original(*args, **kwargs)

                            with patch.object(
                                owner, name, autospec=True, side_effect=fail_pass
                            ) as mocked:
                                result = solver(puzzle, check_unique=True, record_trace=True)
                            self.assertEqual(result.uniqueness, "UNKNOWN")
                            self.assertIn("Injected resource limit", result.stats.notes)
                            if fail_on == 1:
                                self.assertEqual(result.status, status)
                                self.assertIsNone(result.grid)
                                if solver is solve_kenken_dpll and status == "TIMEOUT":
                                    self.assertEqual(result.trace[-1].kind, "timeout")
                            else:
                                self.assertEqual(result.status, "SAT")
                                self.assertTrue(verify_solution(puzzle, result.grid)["valid"])
                                self.assertIsNone(result.second_grid)
                                if solver is solve_kenken_dpll:
                                    self.assertIn("UNKNOWN", result.trace[-1].detail)

    def test_invalid_first_grid_is_never_reported_sat(self) -> None:
        puzzle = self._fixture("test_01_3x3_pdf_sample.json")
        with patch.object(dpll_solver._DPLLCore, "extract_grid", return_value=None):
            result = solve_kenken_dpll(puzzle, check_unique=True)
        self.assertEqual(result.status, "INVALID")
        self.assertIsNone(result.grid)
        self.assertFalse(result.verification["valid"])

        with patch.object(backtracking_solver._CSPBacktracker, "search", return_value=[[[1]]]):
            result = solve_kenken_backtracking(puzzle, check_unique=True)
        self.assertEqual(result.status, "INVALID")
        self.assertIsNone(result.grid)
        self.assertFalse(result.verification["valid"])

    def test_multiple_results_contain_two_distinct_verified_grids(self) -> None:
        puzzle = self._fixture("test_03_3x3_multiple.json")
        for solver in (solve_kenken_dpll, solve_kenken_backtracking):
            with self.subTest(solver=solver.__name__):
                result = solver(puzzle, check_unique=True, record_trace=True)
                self.assertEqual((result.status, result.uniqueness), ("SAT", "MULTIPLE"))
                self.assertNotEqual(result.grid, result.second_grid)
                self.assertTrue(verify_solution(puzzle, result.grid)["valid"])
                self.assertTrue(verify_solution(puzzle, result.second_grid)["valid"])
                if solver is solve_kenken_dpll:
                    self.assertEqual(result.trace[-1].kind, "uniqueness")
                    self.assertIn("Blocking Clause", result.trace[-1].detail)
                    self.assertIn("MULTIPLE", result.trace[-1].detail)

    def test_duplicate_second_grid_does_not_claim_multiple(self) -> None:
        puzzle = self._fixture("test_03_3x3_multiple.json")
        first = solve_kenken_dpll(puzzle).grid
        with patch.object(dpll_solver._DPLLCore, "extract_grid", return_value=first):
            result = solve_kenken_dpll(puzzle, check_unique=True)
        self.assertEqual((result.status, result.uniqueness), ("SAT", "UNKNOWN"))
        self.assertIsNone(result.second_grid)

    def test_branching_unsat_has_empty_initial_grid_and_single_events_per_decision(self) -> None:
        # Columns 0 and 1 cannot contain 3, but no initial unit clause enforces this.
        raw = {
            "size": 3,
            "cages": [
                {"id": f"row_{r}", "op": "+", "target": 3, "cells": [[r, 0], [r, 1]]}
                for r in range(3)
            ] + [{"id": "col", "op": "+", "target": 6, "cells": [[r, 2] for r in range(3)]}],
        }
        ok, errors, puzzle = validate_puzzle_data(raw)
        self.assertTrue(ok, errors)
        assert puzzle is not None
        result = solve_kenken_dpll(puzzle, record_trace=True)
        self.assertEqual(result.status, "UNSAT")
        self.assertGreater(result.stats.decisions, 0)
        self.assertEqual(result.trace[0].kind, "init")
        self.assertEqual(result.trace[0].grid, [[0] * 3 for _ in range(3)])
        self.assertEqual(result.trace[-1].kind, "unsat")
        self.assertEqual(sum(ev.kind == "decide" for ev in result.trace), result.stats.decisions)

    def test_expired_deadline_takes_precedence_over_immediate_unsat(self) -> None:
        core = dpll_solver._DPLLCore(1, 1, [[]], {1: (0, 0, 1)}, {}, 1)
        self.assertFalse(core.solve())
        core.deadline = time.perf_counter() - 1
        with self.assertRaises(dpll_solver._SolverTimeout):
            core.solve()

    def test_truncated_trace_keeps_timeout(self) -> None:
        puzzle = self._fixture("test_01_3x3_pdf_sample.json")
        core = dpll_solver._DPLLCore

        def expire_after_step(engine):
            engine._emit_trace(kind="propagate", depth=0, detail="Truncated step")
            raise dpll_solver._SolverTimeout()

        with patch.object(core, "solve", autospec=True, side_effect=expire_after_step):
            with patch.object(dpll_solver, "_DPLLCore", side_effect=lambda *args: core(*args, max_trace_steps=1)):
                result = solve_kenken_dpll(puzzle, record_trace=True)
        self.assertEqual(result.status, "TIMEOUT")
        self.assertTrue(result.trace_truncated)
        self.assertEqual([event.kind for event in result.trace], ["init", "timeout"])

    def test_truncated_trace_keeps_terminal_solution_and_uniqueness(self) -> None:
        puzzle = self._fixture("test_01_3x3_pdf_sample.json")
        core = dpll_solver._DPLLCore
        with patch.object(dpll_solver, "_DPLLCore", side_effect=lambda *args: core(*args, max_trace_steps=1)):
            result = solve_kenken_dpll(puzzle, check_unique=True, record_trace=True)
        self.assertTrue(result.trace_truncated)
        self.assertEqual([ev.kind for ev in result.trace], ["init", "solution", "uniqueness"])
        self.assertEqual(result.trace[-2].grid, result.grid)
        self.assertIn("UNIQUE", result.trace[-1].detail)


    def test_deep_unsat_fixture_needs_branching_in_every_solver(self) -> None:
        puzzle = self._fixture("test_14_6x6_unsat_deep_branching.json")
        # Every cage is satisfiable on its own, so the contradiction is global.
        for cage in puzzle.cages:
            self.assertTrue(enumerate_valid_cage_tuples(cage, puzzle.size), cage.id)

        traced = solve_kenken_dpll(puzzle, encoding="auto", record_trace=True, timeout=15.0)
        self.assertEqual(traced.status, "UNSAT")
        self.assertGreater(traced.stats.decisions, 0)
        self.assertTrue(any(ev.kind == "decide" for ev in traced.trace))
        self.assertFalse(
            any(ev.kind == "conflict" and ev.depth == 0 for ev in traced.trace),
            "UNSAT must not be found by level-0 propagation alone",
        )
        self.assertEqual(traced.trace[-1].kind, "unsat")

        for encoding in ("selector", "forbidden"):
            with self.subTest(encoding=encoding):
                result = solve_kenken_dpll(puzzle, encoding=encoding, timeout=15.0)
                self.assertEqual(result.status, "UNSAT")
                self.assertGreater(result.stats.decisions, 0)

        csp = solve_kenken_backtracking(puzzle, check_unique=True, timeout=15.0)
        self.assertEqual(csp.status, "UNSAT")
        self.assertGreater(csp.stats.backtracks, 0)


class TestHTTPRequests(unittest.TestCase):
    def setUp(self) -> None:
        self.raw = json.loads((TESTS_DIR / "test_01_3x3_pdf_sample.json").read_text(encoding="utf-8"))
        server, port = _bind_server("127.0.0.1", 0, create_handler_class(TESTS_DIR))
        self.port = port
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(thread.join, 2.0)
        self.addCleanup(server.shutdown)

    def _post(self, path: str, payload: object) -> tuple[int, dict]:
        conn = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            body = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
            conn.request("POST", path, body=body, headers={"Content-Type": "application/json"})
            response = conn.getresponse()
            self.assertEqual(response.headers.get_content_type(), "application/json")
            return response.status, json.loads(response.read())
        finally:
            conn.close()

    def test_solve_rejects_non_object_and_malformed_json(self) -> None:
        for payload in (None, [], 3, b'{'):
            with self.subTest(payload=payload):
                status, body = self._post("/api/solve", payload)
                self.assertEqual(status, 400)
                self.assertEqual(body["status"], "INVALID")

    def test_solve_rejects_invalid_options(self) -> None:
        for key, values in {
            "encoding": ["wrong", {}],
            "solver": ["wrong", False],
            "mode": ["wrong", "check-unique"],
            "timeout": [float("nan"), float("inf"), -1, "bad", True],
            "use_pure_literal": ["false"],
            "record_trace": ["false"],
            "check_unique": ["false"],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    status, body = self._post("/api/solve", {"puzzle": self.raw, key: value})
                    self.assertEqual(status, 400)
                    self.assertIn(key, body["error"])

    def test_canonical_solve_modes_and_boolean_option(self) -> None:
        for options, unique in (
            ({"mode": "find_one"}, "N/A"),
            ({"mode": "check_unique"}, "UNIQUE"),
            ({"mode": "check_unique", "check_unique": False}, "N/A"),
        ):
            with self.subTest(options=options):
                status, body = self._post("/api/solve", {
                    "puzzle": self.raw, "solver": "dpll", "timeout": 0, "record_trace": False, **options,
                })
                self.assertEqual(status, 200)
                self.assertEqual(body["results"]["dpll"]["uniqueness"], unique)
                self.assertFalse(body["results"]["dpll"]["trace"])

    def test_check_returns_json_for_missing_grid_bad_type_and_bad_cells(self) -> None:
        for fields in ({}, {"grid": {}}, {"grid": [None]}):
            with self.subTest(fields=fields):
                status, body = self._post("/api/check", {"puzzle": self.raw, **fields})
                self.assertEqual(status, 400)
                self.assertIn("grid", body["error"])
        for value in ("1", True, {}, 0):
            with self.subTest(value=value):
                status, body = self._post("/api/check", {
                    "puzzle": self.raw, "grid": [[value, 2, 3], [2, 3, 1], [3, 1, 2]],
                })
                self.assertEqual(status, 200)
                self.assertFalse(body["verification"]["valid"])

    def test_concurrent_requests_share_the_memory_measurement_lock(self) -> None:
        with measure_solver(SolverStats(), time.perf_counter(), deadline=None):
            status, body = self._post("/api/solve", {
                "puzzle": self.raw, "solver": "both", "timeout": 0.05, "record_trace": False,
            })
            self.assertEqual(status, 200)
            for solver in ("dpll", "backtracking"):
                result = body["results"][solver]
                self.assertEqual(result["status"], "TIMEOUT")
                self.assertIn("chờ lượt giải", result["error"])
            self.assertTrue(tracemalloc.is_tracing())

    def test_unexpected_handler_error_returns_500_json(self) -> None:
        with patch("Source.gui_server.handle_solve_request", side_effect=RuntimeError):
            status, body = self._post("/api/solve", {"puzzle": self.raw})
        self.assertEqual(status, 500)
        self.assertEqual(body["status"], "ERROR")
        self.assertIn("error", body)


class TestCLIAndBenchmark(unittest.TestCase):
    def test_cli_writes_invalid_file_and_prints_second_grid(self) -> None:
        with TemporaryDirectory() as temp, redirect_stdout(StringIO()) as output:
            invalid_result = Path(temp) / "nested" / "result.json"
            code = main([
                "solve", str(TESTS_DIR / "test_13_invalid_disconnected.json"), "--out", str(invalid_result),
            ])
            self.assertNotEqual(code, 0)
            payload = json.loads(invalid_result.read_text(encoding="utf-8"))
            self.assertEqual(payload["status"], "INVALID")
            self.assertTrue(payload["errors"])

            code = main(["solve", str(TESTS_DIR / "test_03_3x3_multiple.json"), "--solver", "dpll"])
            self.assertEqual(code, 0)
            self.assertIn("Second grid:", output.getvalue())

    def test_cli_rejects_nonfinite_timeout(self) -> None:
        for command, arguments in (("solve", ["unused.json"]), ("benchmark", [])):
            for timeout in ("nan", "inf", "-inf"):
                with self.subTest(command=command, timeout=timeout):
                    with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                        main([command, *arguments, f"--timeout={timeout}"])
                    self.assertEqual(error.exception.code, 2)

    def test_benchmark_continues_past_bad_inputs_and_keeps_csv_columns(self) -> None:
        with TemporaryDirectory() as temp:
            fixtures, outputs = Path(temp) / "fixtures", Path(temp) / "outputs"
            fixtures.mkdir()
            (fixtures / "test_00_broken.json").write_text("{", encoding="utf-8")
            (fixtures / "test_00_wrong_root.json").write_text("[]", encoding="utf-8")
            valid = "test_01_3x3_pdf_sample.json"
            invalid = "test_13_invalid_disconnected.json"
            for name in (valid, invalid):
                (fixtures / name).write_bytes((TESTS_DIR / name).read_bytes())

            rows = run_benchmark(fixtures, outputs, make_charts=False)
            self.assertEqual(len(rows), 8)
            self.assertEqual([row["status"] for row in rows], ["INVALID"] * 2 + ["SAT"] * 5 + ["INVALID"])
            self.assertFalse(rows[0]["verified"])
            self.assertFalse(rows[1]["verified"])
            self.assertTrue(rows[-1]["verified"])
            with (outputs / "benchmark_summary.csv").open(encoding="utf-8-sig", newline="") as actual:
                with (ROOT_DIR / "outputs/benchmark_summary.csv").open(encoding="utf-8-sig", newline="") as existing:
                    self.assertEqual(next(csv.reader(actual)), next(csv.reader(existing)))


    def test_benchmark_repeat_reports_median_time_and_keeps_csv_columns(self) -> None:
        with TemporaryDirectory() as temp:
            fixtures, outputs = Path(temp) / "fixtures", Path(temp) / "outputs"
            fixtures.mkdir()
            name = "test_01_3x3_pdf_sample.json"
            (fixtures / name).write_bytes((TESTS_DIR / name).read_bytes())

            with patch(
                "Source.benchmark.solve_kenken_backtracking",
                side_effect=benchmark.solve_kenken_backtracking,
            ) as csp_solver:
                rows = run_benchmark(fixtures, outputs, make_charts=False, repeat=3)

            self.assertEqual(len(rows), 5)
            self.assertEqual(csp_solver.call_count, 4)  # 1 traced run + 3 timed runs
            for row in rows:
                self.assertEqual(row["status"], "SAT")
                self.assertGreater(row["time_ms"], 0)
                self.assertGreater(row["peak_ram_kb"], 0)
                self.assertIn("trung vị 3 lần", row["notes"])
            with (outputs / "benchmark_summary.csv").open(encoding="utf-8-sig", newline="") as actual:
                with (ROOT_DIR / "outputs/benchmark_summary.csv").open(encoding="utf-8-sig", newline="") as existing:
                    self.assertEqual(next(csv.reader(actual)), next(csv.reader(existing)))

            # Repeated runs returning TIMEOUT / mismatched status must not pollute median timing.
            _, _, puz = load_and_validate_puzzle(TESTS_DIR / name)
            assert puz is not None
            base_csp = benchmark.solve_kenken_backtracking(puz, timeout=15.0, check_unique=True)
            timed_ok_1 = benchmark.solve_kenken_backtracking(puz, timeout=15.0, check_unique=True)
            timed_ok_1.stats.time_ms = 2.0
            timed_timeout = benchmark.solve_kenken_backtracking(puz, timeout=15.0, check_unique=True)
            timed_timeout.status = "TIMEOUT"
            timed_timeout.uniqueness = "N/A"
            timed_timeout.stats.time_ms = 15000.0
            timed_ok_2 = benchmark.solve_kenken_backtracking(puz, timeout=15.0, check_unique=True)
            timed_ok_2.stats.time_ms = 4.0
            csp_runs = iter([base_csp, timed_ok_1, timed_timeout, timed_ok_2])
            with patch("Source.benchmark.solve_kenken_backtracking", side_effect=lambda *a, **kw: next(csp_runs)):
                rows2 = run_benchmark(fixtures, outputs, make_charts=False, repeat=3)
            csp_row = next(r for r in rows2 if r["solver"] == "backtracking")
            self.assertEqual(csp_row["status"], "SAT")
            self.assertEqual(csp_row["time_ms"], 3.0)
            self.assertIn("2/3 lần", csp_row["notes"])

    def test_memory_tracing_can_be_switched_off_for_timing(self) -> None:
        _, _, puz = load_and_validate_puzzle(TESTS_DIR / "test_01_3x3_pdf_sample.json")
        assert puz is not None
        with memory_tracing(False):
            result = solve_kenken_dpll(puz, timeout=15.0)
        self.assertEqual(result.status, "SAT")
        self.assertEqual(result.stats.peak_ram_kb, 0.0)
        self.assertGreater(solve_kenken_dpll(puz, timeout=15.0).stats.peak_ram_kb, 0)

    def test_benchmark_rejects_non_positive_repeat(self) -> None:
        with self.assertRaises(ValueError):
            run_benchmark(TESTS_DIR, ROOT_DIR / "outputs", make_charts=False, repeat=0)
        with redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
            main(["benchmark", "--repeat=0"])
        self.assertEqual(error.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
