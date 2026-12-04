"""Input schema and structural puzzle validation."""

from __future__ import annotations

from collections import deque
import json
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from .cage_utils import normalize_operator
from .models import Cage, Cell, Puzzle


def is_orthogonally_connected(cells: Sequence[Cell]) -> bool:
    """Check whether all cells in a cage form one 4-connected component."""
    if not cells:
        return False
    cell_set = set(cells)
    if len(cell_set) != len(cells):
        return False
    visited: Set[Cell] = {cells[0]}
    queue: deque[Cell] = deque([cells[0]])
    while queue:
        r, c = queue.popleft()
        for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
            nxt = (r + dr, c + dc)
            if nxt in cell_set and nxt not in visited:
                visited.add(nxt)
                queue.append(nxt)
    return len(visited) == len(cell_set)


from typing import Sequence  # keep mypy/runtime clean


def validate_puzzle_data(
    raw: Any, fallback_name: str = ""
) -> Tuple[bool, List[str], Optional[Puzzle]]:
    """Validate raw JSON object and convert to a normalized Puzzle if valid."""
    errors: List[str] = []
    if not isinstance(raw, dict):
        return False, ["JSON gốc phải là một object."], None

    size = raw.get("size")
    if not isinstance(size, int) or isinstance(size, bool) or size < 2 or size > 12:
        errors.append(
            f"Trường 'size' phải là số nguyên trong khoảng [2, 12], nhận được: {size!r}."
        )
        return False, errors, None

    raw_cages = raw.get("cages")
    if not isinstance(raw_cages, list) or not raw_cages:
        errors.append("Trường 'cages' phải là danh sách khác rỗng.")
        return False, errors, None

    seen_ids: Set[str] = set()
    covered_cells: Dict[Cell, str] = {}
    parsed_cages: List[Cage] = []

    for idx, rc in enumerate(raw_cages):
        if not isinstance(rc, dict):
            errors.append(f"Cage thứ {idx} phải là object.")
            continue

        cid = str(rc.get("id", f"C{idx}")).strip()
        if not cid:
            errors.append(f"Cage thứ {idx} có 'id' rỗng.")
            continue
        if cid in seen_ids:
            errors.append(f"Trùng 'id' cage: {cid!r}.")
        seen_ids.add(cid)

        raw_op = rc.get("op")
        try:
            op = normalize_operator(raw_op)
        except ValueError as exc:
            errors.append(f"Cage {cid}: toán tử không hợp lệ ({exc}).")
            continue

        target = rc.get("target")
        if not isinstance(target, int) or isinstance(target, bool) or target < 0:
            errors.append(f"Cage {cid}: 'target' phải là số nguyên không âm, nhận {target!r}.")
            continue
        if op in ("=", "+", "x", "/") and target <= 0:
            errors.append(f"Cage {cid}: với phép '{op}', 'target' phải > 0.")

        raw_cells = rc.get("cells")
        if not isinstance(raw_cells, list) or not raw_cells:
            errors.append(f"Cage {cid}: 'cells' phải là danh sách tọa độ khác rỗng.")
            continue

        cells: List[Cell] = []
        cell_parse_ok = True
        for item in raw_cells:
            if (
                not isinstance(item, list)
                or len(item) != 2
                or not isinstance(item[0], int)
                or not isinstance(item[1], int)
                or isinstance(item[0], bool)
                or isinstance(item[1], bool)
            ):
                errors.append(f"Cage {cid}: tọa độ ô không hợp lệ {item!r} (cần [r, c]).")
                cell_parse_ok = False
                continue
            r, c = item[0], item[1]
            if not (0 <= r < size and 0 <= c < size):
                errors.append(
                    f"Cage {cid}: ô [{r}, {c}] vượt khỏi kích thước bàn 0..{size - 1}."
                )
                cell_parse_ok = False
                continue
            cell = (r, c)
            if cell in cells:
                errors.append(f"Cage {cid}: chứa ô trùng lặp [{r}, {c}].")
                cell_parse_ok = False
                continue
            if cell in covered_cells:
                errors.append(
                    f"Ô [{r}, {c}] xuất hiện ở cả cage {covered_cells[cell]} và {cid}."
                )
            else:
                covered_cells[cell] = cid
            cells.append(cell)

        if not cell_parse_ok:
            continue

        # Operator arity rules from specification
        k = len(cells)
        if op == "=" and k != 1:
            errors.append(f"Cage {cid}: phép '=' chỉ áp dụng cho cage 1 ô (hiện có {k} ô).")
        elif op in ("-", "/") and k != 2:
            errors.append(
                f"Cage {cid}: phép '{op}' chỉ áp dụng cho cage 2 ô (hiện có {k} ô)."
            )
        elif op in ("+", "x") and k < 2:
            errors.append(
                f"Cage {cid}: phép '{op}' chỉ áp dụng cho cage >= 2 ô (hiện có {k} ô)."
            )

        if not is_orthogonally_connected(cells):
            errors.append(f"Cage {cid}: danh sách ô không liên thông trực giao.")

        parsed_cages.append(Cage(id=cid, op=op, target=target, cells=tuple(cells)))

    # Full partition check
    expected_total = size * size
    if len(covered_cells) != expected_total:
        missing = [
            [r, c]
            for r in range(size)
            for c in range(size)
            if (r, c) not in covered_cells
        ]
        errors.append(
            f"Các cage chưa phủ kín đúng {expected_total} ô của bàn {size}x{size}. "
            f"Thiếu {len(missing)} ô (ví dụ: {missing[:5]})."
        )

    if errors:
        return False, errors, None

    meta = raw.get("meta") if isinstance(raw.get("meta"), dict) else {}
    puzzle = Puzzle(
        size=size,
        cages=tuple(parsed_cages),
        name=str(raw.get("name") or meta.get("name") or fallback_name),
        description=str(raw.get("description") or meta.get("description") or ""),
        expected_status=str(meta.get("expected_status") or ""),
        expected_uniqueness=str(meta.get("expected_uniqueness") or ""),
        source=str(meta.get("source") or ""),
    )
    return True, [], puzzle


def load_and_validate_puzzle(path: str | Path) -> Tuple[bool, List[str], Optional[Puzzle]]:
    """Read JSON from disk and validate it as a KenKen Puzzle."""
    p = Path(path)
    try:
        raw = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        return False, [f"Không đọc/parse được JSON '{p}': {exc}"], None
    return validate_puzzle_data(raw, fallback_name=p.stem)
