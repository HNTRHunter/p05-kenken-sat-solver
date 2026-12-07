"""Automated test suite for P05 KenKen SAT & Logic Puzzle Solver."""

from __future__ import annotations

import json
from pathlib import Path
import socket
import sys
import time
import unittest

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from Source.backtracking_solver import solve_kenken_backtracking
from Source.checker import verify_solution
from Source.cnf_encoder import build_blocking_clause, encode_puzzle_to_cnf
from Source.dpll_solver import solve_kenken_dpll
from Source.gui_server import (
    _bind_server,
    create_handler_class,
    handle_check_grid_request,
    handle_solve_request,
    handle_validate_request,
)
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


if __name__ == "__main__":
    unittest.main()
