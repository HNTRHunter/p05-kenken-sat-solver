"""Lightweight stdlib HTTP server powering the interactive KenKen GUI & trace replay."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import math
import mimetypes
from pathlib import Path
from typing import Any, Dict, List, Tuple
import webbrowser

from .backtracking_solver import solve_kenken_backtracking
from .checker import verify_solution
from .dpll_solver import solve_kenken_dpll
from .validator import validate_puzzle_data

WEB_DIR = Path(__file__).resolve().parent / "web"


class _BadRequest(ValueError):
    """Malformed JSON body or request fields."""


def _list_puzzles(tests_dir: Path) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    if not tests_dir.exists():
        return items
    for jf in sorted(tests_dir.glob("test_*.json")):
        try:
            raw = json.loads(jf.read_text(encoding="utf-8"))
        except (ValueError, OSError):
            continue
        if not isinstance(raw, dict):
            continue
        meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
        items.append(
            {
                "id": jf.stem,
                "filename": jf.name,
                "name": raw.get("name") or jf.stem,
                "description": raw.get("description") or "",
                "size": raw.get("size", 0),
                "expected_status": meta.get("expected_status", ""),
                "expected_uniqueness": meta.get("expected_uniqueness", ""),
                "raw": raw,
            }
        )
    return items


def handle_validate_request(payload: Dict[str, Any]) -> Dict[str, Any]:
    raw_puzzle = payload.get("puzzle", payload)
    ok, errs, puz = validate_puzzle_data(raw_puzzle, fallback_name="custom")
    return {
        "valid": ok,
        "status": "VALID" if ok else "INVALID",
        "errors": errs,
        "size": puz.size if puz else None,
        "num_cages": len(puz.cages) if puz else 0,
    }


def handle_check_grid_request(payload: Dict[str, Any]) -> Dict[str, Any]:
    raw_puzzle = payload.get("puzzle")
    grid = payload.get("grid")
    if not isinstance(grid, list) or any(not isinstance(row, list) for row in grid):
        raise _BadRequest("'grid' phải là danh sách các hàng.")
    ok, errs, puz = validate_puzzle_data(raw_puzzle, fallback_name="custom")
    if not ok or puz is None:
        return {"status": "INVALID", "errors": errs, "verification": None}
    ver = verify_solution(puz, grid)
    return {"status": "VALID", "errors": [], "verification": ver}


def handle_solve_request(
    payload: Dict[str, Any], *, allow_legacy_mode: bool = True
) -> Dict[str, Any]:
    raw_puzzle = payload.get("puzzle")
    solver_choice = payload.get("solver", "both")
    encoding = payload.get("encoding", "auto")
    mode = payload.get("mode", "check_unique")
    if allow_legacy_mode and mode in ("find-one", "check-unique"):
        mode = mode.replace("-", "_")
    for name, value, choices in (
        ("solver", solver_choice, ("dpll", "backtracking", "both")),
        ("encoding", encoding, ("auto", "forbidden", "selector")),
        ("mode", mode, ("find_one", "check_unique")),
    ):
        if value not in choices:
            raise _BadRequest(f"'{name}' phải là một trong các giá trị {', '.join(choices)}.")

    check_unique = payload.get("check_unique", mode == "check_unique")
    use_pure_literal = payload.get("use_pure_literal", False)
    record_trace = payload.get("record_trace", True)
    for name, value in (
        ("check_unique", check_unique),
        ("use_pure_literal", use_pure_literal),
        ("record_trace", record_trace),
    ):
        if not isinstance(value, bool):
            raise _BadRequest(f"'{name}' phải là true hoặc false.")

    raw_timeout = payload.get("timeout", 10.0)
    if type(raw_timeout) not in (int, float):
        raise _BadRequest("'timeout' phải là số hữu hạn và không âm.")
    try:
        timeout = float(raw_timeout)
    except OverflowError as exc:
        raise _BadRequest("'timeout' vượt giới hạn số.") from exc
    if not math.isfinite(timeout) or timeout < 0:
        raise _BadRequest("'timeout' phải là số hữu hạn và không âm.")

    ok, errs, puz = validate_puzzle_data(raw_puzzle, fallback_name="custom")
    if not ok or puz is None:
        return {
            "status": "INVALID",
            "errors": errs,
            "results": {},
        }

    targets = ["dpll", "backtracking"] if solver_choice == "both" else [solver_choice]
    results: Dict[str, Any] = {}
    for sv in targets:
        if sv == "dpll":
            res = solve_kenken_dpll(
                puz,
                encoding=encoding,
                check_unique=check_unique,
                timeout=timeout,
                use_pure_literal=use_pure_literal,
                record_trace=record_trace,
            )
            results["dpll"] = res.to_dict()
        elif sv == "backtracking":
            res = solve_kenken_backtracking(
                puz,
                check_unique=check_unique,
                timeout=timeout,
                record_trace=record_trace,
            )
            results["backtracking"] = res.to_dict()

    return {
        "status": "OK",
        "errors": [],
        "size": puz.size,
        "results": results,
    }


def create_handler_class(tests_dir: Path):
    """Build a request handler bound to tests_dir."""

    class KenKenGUIHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            return

        def _send_json(self, code: int, obj: Any) -> None:
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8", errors="backslashreplace")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> Dict[str, Any]:
            try:
                length = int(self.headers.get("Content-Length", "0"))
                payload = json.loads(self.rfile.read(length) if length > 0 else b"")
            except (ValueError, RecursionError) as exc:
                raise _BadRequest("Nội dung yêu cầu phải là JSON hợp lệ.") from exc
            if not isinstance(payload, dict):
                raise _BadRequest("Nội dung yêu cầu phải là một JSON object.")
            return payload

        def do_GET(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            if path == "/api/puzzles":
                self._send_json(HTTPStatus.OK, {"puzzles": _list_puzzles(tests_dir)})
                return

            if path == "/" or path == "":
                rel = "index.html"
            else:
                rel = path.lstrip("/")

            target = (WEB_DIR / rel).resolve()
            if not str(target).startswith(str(WEB_DIR.resolve())) or not target.is_file():
                self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Not found: {path}"})
                return

            ctype, _ = mimetypes.guess_type(str(target))
            if target.suffix == ".js":
                ctype = "application/javascript; charset=utf-8"
            elif target.suffix == ".css":
                ctype = "text/css; charset=utf-8"
            elif target.suffix == ".html":
                ctype = "text/html; charset=utf-8"
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", ctype or "application/octet-stream")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self) -> None:  # noqa: N802
            path = self.path.split("?", 1)[0]
            try:
                payload = self._read_json_body()
                if path == "/api/validate":
                    response = handle_validate_request(payload)
                elif path == "/api/check":
                    response = handle_check_grid_request(payload)
                elif path == "/api/solve":
                    response = handle_solve_request(payload, allow_legacy_mode=False)
                else:
                    self._send_json(HTTPStatus.NOT_FOUND, {"error": "Không tìm thấy chức năng yêu cầu."})
                    return
                self._send_json(HTTPStatus.OK, response)
            except _BadRequest as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"status": "INVALID", "error": str(exc)})
            except ConnectionError:
                return
            except Exception:
                self._send_json(
                    HTTPStatus.INTERNAL_SERVER_ERROR,
                    {"status": "ERROR", "error": "Có lỗi khi xử lý yêu cầu."},
                )

    return KenKenGUIHandler


def _bind_server(host: str, preferred_port: int, handler_cls) -> Tuple[ThreadingHTTPServer, int]:
    """Bind ThreadingHTTPServer to preferred_port, falling back cleanly if busy/forbidden on Windows."""
    candidates = [0] if preferred_port == 0 else list(range(preferred_port, preferred_port + 21)) + [0]
    last_err: OSError | None = None
    for port in candidates:
        try:
            server = ThreadingHTTPServer((host, port), handler_cls)
            actual_port = int(server.server_address[1])
            return server, actual_port
        except OSError as exc:
            last_err = exc
    raise last_err if last_err is not None else OSError("Unable to bind HTTP server")


def serve_gui(
    host: str = "127.0.0.1",
    port: int = 8505,
    tests_dir: str | Path = "tests",
    open_browser: bool = True,
) -> None:
    """Start ThreadingHTTPServer and optionally open the browser."""
    tdir = Path(tests_dir).resolve()
    handler_cls = create_handler_class(tdir)
    server, actual_port = _bind_server(host, port, handler_cls)
    if port != 0 and actual_port != port:
        print(f"Cổng {port} đang bận/bị giữ quyền, tự động chuyển sang cổng {actual_port}.")
    url = f"http://{host}:{actual_port}/"
    print(f"KenKen GUI server đang chạy tại: {url}")
    print("Nhấn Ctrl+C để dừng server.")
    if open_browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nĐã dừng GUI server.")
    finally:
        server.server_close()
