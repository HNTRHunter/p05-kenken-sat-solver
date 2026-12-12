# P05: KenKen SAT & Logic Puzzle Solver

[![tests](https://github.com/HNTRHunter/p05-kenken-sat-solver/actions/workflows/tests.yml/badge.svg)](https://github.com/HNTRHunter/p05-kenken-sat-solver/actions/workflows/tests.yml)

Đồ án môn **Nhập môn Trí tuệ Nhân tạo** — Mô hình hóa KenKen bằng Logic vị từ bậc nhất (`FOL`), Grounding sang dạng chuẩn hội (`CNF`), tự cài đặt bộ giải SAT `DPLL` từ đầu, đối chiếu với Baseline `CSP Backtracking` và phát triển giao diện trực quan hóa kèm **Trace Replay**.

## 1. Cấu trúc thư mục

```text
kenken-sat-solver/
├── main.py                         # CLI điều phối validate / solve / benchmark / gui
├── requirements.txt                # Chỉ cần matplotlib nếu vẽ lại biểu đồ PNG
├── README.md                       # Tài liệu hướng dẫn tái lập thí nghiệm
├── Source/
│   ├── __init__.py
│   ├── models.py                   # Cage, Puzzle, TraceEvent, SolverStats, SolveResult
│   ├── cage_utils.py               # Chuẩn hóa toán tử, sinh tuple hợp lệ/bị cấm
│   ├── validator.py                # Kiểm tra schema JSON & tính liên thông trực giao (BFS)
│   ├── checker.py                  # Bộ kiểm chứng nghiệm độc lập (hàng, cột, cages)
│   ├── cnf_encoder.py              # Grounding FOL -> CNF (Forbidden-Tuple & Selector/Tseitin)
│   ├── dpll_solver.py              # Tự cài DPLL (Unit Prop, Pure Literal, MOMS Branching, Blocking Clause)
│   ├── backtracking_solver.py      # Baseline CSP (Node Consistency, MRV+Degree, FC + Cage Propagation)
│   ├── benchmark.py                # Chạy thực nghiệm hàng loạt & vẽ biểu đồ
│   ├── gui_server.py               # HTTP server Python thuần phục vụ Web GUI & Trace API
│   └── web/
│       ├── index.html
│       ├── styles.css
│       └── app.js
├── tests/
│   ├── test_01_3x3_pdf_sample.json ... test_14_6x6_unsat_deep_branching.json
│   └── test_suite.py               # Bộ unittest kiểm chứng toàn hệ thống
├── outputs/
│   ├── benchmark_summary.csv
│   ├── benchmark_summary.json
│   ├── results/                    # Kết quả JSON chi tiết cho từng puzzle
│   └── charts/                     # Biểu đồ runtime, CNF scaling, decisions/backtracks
└── docs/
    └── THEORY_AND_REPORT_GUIDE.md  # Hệ tiên đề FOL, CNF, Pseudocode, Phân công 3 TV & Vấn đáp
```

## 2. Schema dữ liệu đầu vào / đầu ra (JSON)

### Input Schema
```json
{
  "name": "Tên puzzle (tùy chọn)",
  "description": "Mô tả ngắn (tùy chọn)",
  "meta": {
    "expected_status": "SAT | UNSAT | INVALID (tùy chọn cho benchmark)",
    "expected_uniqueness": "UNIQUE | MULTIPLE | N/A"
  },
  "size": 3,
  "cages": [
    { "id": "A", "op": "+", "target": 3, "cells": [[0, 0], [0, 1]] },
    { "id": "B", "op": "=", "target": 3, "cells": [[0, 2]] }
  ]
}
```
- `size`: số nguyên $N \in [2, 12]$, tọa độ ô `[r, c]` đánh chỉ số từ `0..N-1`.
- `op`: chấp nhận `=`, `+`, `-` (`−`), `x` (`*`, `×`), `/` (`÷`). Quy tắc số ô: `=` đúng `1` ô; `-`, `/` đúng `2` ô (không phụ thuộc thứ tự); `+`, `x` có $\ge 2$ ô. Các ô trong một cage phải phủ kín bảng `N×N`, không trùng lặp và **liên thông trực giao**.

### Output Status & Uniqueness
- `status`: `SAT | UNSAT | TIMEOUT | OUT_OF_MEMORY | INVALID`
- `uniqueness`: `UNIQUE | MULTIPLE | UNKNOWN | N/A` (chỉ kết luận `UNIQUE` / `MULTIPLE` sau khi thêm `blocking_clause` hoàn tất giải lần hai; nếu quá timeout ở lần giải thứ hai sẽ báo `UNKNOWN`).

## 3. Hướng dẫn chạy và tái lập thí nghiệm từ đầu

### Kiểm tra hợp lệ input
```powershell
python main.py validate tests/test_01_3x3_pdf_sample.json
```

### Giải một puzzle bằng CLI
```powershell
# Chạy cả DPLL (Auto) và CSP Backtracking ở chế độ check-unique
python main.py solve tests/test_11_6x6_unique_standard.json --solver both --encoding auto --mode check-unique

# Chạy DPLL dùng thuần Tseitin Selector encoding và lưu JSON kèm trace
python main.py solve tests/test_12_6x6_hard_large_cages.json --solver dpll --encoding selector --trace --out outputs/sample_solve.json
```

### Chạy kiểm thử tự động (Unit Tests)
```powershell
python -m unittest discover -s tests -p "test_*.py" -v
```
Bộ test cũng tự chạy trên GitHub Actions (Python 3.10 và 3.12) mỗi lần push hoặc mở pull request.

### Tái lập toàn bộ bảng thực nghiệm & biểu đồ
```powershell
python main.py benchmark --timeout 15 --charts
```
Kết quả sẽ được ghi ra `outputs/benchmark_summary.csv`, `outputs/benchmark_summary.json`, thư mục `outputs/results/`, và 3 biểu đồ trong `outputs/charts/`.

Đo thời gian ổn định hơn: thêm `--repeat N` để mỗi cấu hình chạy thêm N lần **không bật `tracemalloc`** và ghi `time_ms` là trung vị (cột `peak_ram_kb` vẫn lấy từ lần chạy có đo bộ nhớ). `tracemalloc` làm Python chậm đi nhiều lần nên số liệu khi bật nó chủ yếu dùng để so sánh tương đối.
```powershell
python main.py benchmark --timeout 15 --repeat 5 --charts
```

### Khởi chạy Giao diện Web GUI + Trace Replay (+10 điểm cộng)
```powershell
python main.py gui
```
Mở trình duyệt tại `http://127.0.0.1:8505/` (tự động mở, mặc định dùng cổng `8505` và tự động chuyển sang cổng rảnh kế tiếp nếu cổng đang bận/bị giữ quyền trên Windows; thêm `--port <số_cổng>` hoặc `--no-browser` nếu cần). GUI hỗ trợ chọn bài toán mẫu, chỉnh sửa JSON trực tiếp, giải tay & kiểm chứng đáp án, và tua/phát lại từng bước suy luận của cả `DPLL` và `CSP Backtracking`.
