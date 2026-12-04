"""Lightweight stdlib HTTP server powering the interactive KenKen GUI & trace replay."""

from __future__ import annotations

from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import mimetypes
from pathlib import Path
from typing import Any, Dict, List, Tuple
import webbrowser

from .backtracking_solver import solve_kenken_backtracking
from .checker import verify_solution
from .dpll_solver import solve_kenken_dpll
from .validator import validate_puzzle_data

WEB_DIR = Path(__file__).resolve().parent / "web"


def _list_puzzles(tests_dir: Path) -> List[Dict[str, Any]]:
    items: List[Dict[str, Any]] = []
    if not tests_dir.exists():
        return items
    for jf in sorted(tests_dir.glob("test_*.json")):
        try:
            raw = json.loads(jf.read_text(encoding="utf-8"))
        except Exception:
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
    ok, errs, puz = validate_puzzle_data(raw_puzzle, fallback_name="custom")
    if not ok or puz is None:
        return {"status": "INVALID", "errors": errs, "verification": None}
    ver = verify_solution(puz, grid)
    return {"status": "VALID", "errors": [], "verification": ver}


def handle_solve_request(payload: Dict[str, Any]) -> Dict[str, Any]:
    raw_puzzle = payload.get("puzzle")
    solver_choice = str(payload.get("solver", "both"))
    encoding = str(payload.get("encoding", "auto"))
    mode = str(payload.get("mode", "check-unique"))
    check_unique = mode == "check-unique"
    timeout = float(payload.get("timeout", 10.0))
    use_pure_literal = bool(payload.get("use_pure_literal", False))
    record_trace = bool(payload.get("record_trace", True))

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
            body = json.dumps(obj, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> Dict[str, Any]:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length) if length > 0 else b"{}"
            return json.loads(raw.decode("utf-8"))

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
            except Exception as exc:
                self._send_json(HTTPStatus.BAD_REQUEST, {"error": f"Invalid JSON: {exc}"})
                return

            if path == "/api/validate":
                self._send_json(HTTPStatus.OK, handle_validate_request(payload))
                return
            if path == "/api/check":
                self._send_json(HTTPStatus.OK, handle_check_grid_request(payload))
                return
            if path == "/api/solve":
                self._send_json(HTTPStatus.OK, handle_solve_request(payload))
                return

            self._send_json(HTTPStatus.NOT_FOUND, {"error": f"Unknown endpoint: {path}"})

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
