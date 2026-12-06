# Tài liệu Lý thuyết, Khung Báo cáo & Hướng dẫn Vấn đáp (3 Thành viên) — Đề tài P05 KenKen SAT & Logic Puzzle Solver

Tài liệu này tổng hợp đầy đủ phần lý thuyết chuẩn theo **Slide Chương 5 (Logic và suy luận)** và **Slide CSP**, kèm số liệu thực nghiệm thực tế của mã nguồn trong dự án để nhóm biên tập trực tiếp thành `Report.pdf` (`10–15` trang) và luyện tập vấn đáp.

---

## 1. Mô hình hóa bằng Logic vị từ bậc nhất (FOL)

### 1.1. Chữ ký ngôn ngữ (Signature) & Miền lượng hóa (Domain)
Theo quy ước bài giảng FOL (Slide 43–46), mọi biến lượng hóa cần chỉ rõ miền xác định:
- Miền chỉ số hàng và cột: $I = \{0, 1, \dots, N - 1\}$.
- Miền giá trị số nguyên: $V = \{1, 2, \dots, N\}$.
- Vị từ cơ sở: $\text{Val}(r, c, v)$ mang chân trị `True` khi và chỉ khi ô tại hàng $r \in I$, cột $c \in I$ nhận giá trị $v \in V$.
- Danh sách lồng (cages): $\mathcal{C} = \{C_1, \dots, C_M\}$, mỗi cage $C_i = (\text{id}_i, \text{op}_i, T_i, \text{cells}_i)$ với $\text{cells}_i = [(r_1, c_1), \dots, (r_k, c_k)]$.

### 1.2. Hệ tiên đề FOL bắt buộc

1. **Mỗi ô nhận đúng một giá trị (`ExactlyOne` — áp dụng mẫu Equality ở Slide 44):**
   $$\forall r \in I,\; \forall c \in I:\; \exists v \in V \Big(\text{Val}(r, c, v) \land \forall u \in V \big(\text{Val}(r, c, u) \rightarrow u = v\big)\Big)$$
   Tách thành hai phần tương đương khi grounding:
   - *Tồn tại ít nhất một (`AtLeastOne`):* $\forall r \in I, \forall c \in I,\; \exists v \in V:\; \text{Val}(r, c, v)$
   - *Tồn tại tối đa một (`AtMostOne`):* $\forall r \in I, \forall c \in I, \forall v_1, v_2 \in V:\; (v_1 \neq v_2) \rightarrow \neg\big(\text{Val}(r, c, v_1) \land \text{Val}(r, c, v_2)\big)$

2. **Tính duy nhất theo hàng (`Row Uniqueness`):** Hai ô phân biệt trên cùng hàng không được mang cùng giá trị:
   $$\forall r \in I,\; \forall v \in V,\; \forall c_1, c_2 \in I:\; (c_1 < c_2) \rightarrow \neg\big(\text{Val}(r, c_1, v) \land \text{Val}(r, c_2, v)\big)$$
   *(Hệ quả song song — `AtLeastOne` theo hàng giúp tăng sức mạnh Unit Propagation:* $\forall r \in I, \forall v \in V, \exists c \in I:\; \text{Val}(r, c, v)$.)

3. **Tính duy nhất theo cột (`Column Uniqueness`):**
   $$\forall c \in I,\; \forall v \in V,\; \forall r_1, r_2 \in I:\; (r_1 < r_2) \rightarrow \neg\big(\text{Val}(r_1, c, v) \land \text{Val}(r_2, c, v)\big)$$

4. **Ràng buộc Cage (`Cage Validity`) & Diễn giải phép toán `-`, `÷` không thứ tự:**
   Với một cage $C$ gồm $k$ ô $[(r_1, c_1), \dots, (r_k, c_k)]$, ký hiệu $\text{Valid}_C(v_1, \dots, v_k)$ đúng khi $(v_1, \dots, v_k) \in V^k$ thỏa đồng thời luật số học của cage và không trùng giá trị nếu hai ô cùng hàng/cột:
   $$\forall v_1, \dots, v_k \in V:\; \Big(\bigwedge_{j=1}^{k} \text{Val}(r_j, c_j, v_j)\Big) \rightarrow \text{Valid}_C(v_1, \dots, v_k)$$
   Chi tiết hàm đúng sai theo từng toán tử:
   - `op = "="` ($k = 1$, target $T$): $\text{Valid}_C(v_1) \iff (v_1 = T)$
   - `op = "+"` ($k \ge 2$, target $T$): $\text{Valid}_C(v_1, \dots, v_k) \iff \sum_{j=1}^{k} v_j = T$
   - `op = "×"` ($k \ge 2$, target $T$): $\text{Valid}_C(v_1, \dots, v_k) \iff \prod_{j=1}^{k} v_j = T$
   - `op = "-"` ($k = 2$, target $T$, **không phụ thuộc thứ tự**):
     $$\text{Valid}_C(v_1, v_2) \iff \big(v_1 - v_2 = T\big) \lor \big(v_2 - v_1 = T\big) \iff |v_1 - v_2| = T$$
   - `op = "÷"` ($k = 2$, target $T$, **thương nguyên không phụ thuộc thứ tự**):
     $$\text{Valid}_C(v_1, v_2) \iff \big(v_1 = T \cdot v_2\big) \lor \big(v_2 = T \cdot v_1\big)$$

---

## 2. Tại sao không thể chỉ dùng Mệnh đề Horn & Forward Chaining thuần? (Bẫy lý thuyết cốt lõi)

Theo **Slide 18, 22, 24 (Chương 5)**:
- **Mệnh đề Horn (Horn Clause)** là clause chứa **tối đa 1 literal dương**:
  - `Fact`: 1 literal dương ($P$)
  - `Definite Clause / Rule`: đúng 1 literal dương ($\neg P_1 \lor \dots \lor \neg P_m \lor Q \equiv P_1 \land \dots \land P_m \rightarrow Q$)
  - `Goal Clause`: 0 literal dương ($\neg P_1 \lor \dots \lor \neg P_m$)
- Trong KenKen:
  - Các mệnh đề `AtMostOne` ($\neg X_{r,c,1} \lor \neg X_{r,c,2}$) và mệnh đề **cấm tuple sai** ($\neg X_1 \lor \dots \lor \neg X_k$) là `Goal Clause` (0 literal dương) $\Rightarrow$ vẫn thuộc dạng Horn.
  - Tuy nhiên, ràng buộc **`AtLeastOne` của mỗi ô**:
    $$X_{r,c,1} \lor X_{r,c,2} \lor \dots \lor X_{r,c,N}$$
    có tới **$N$ literal dương** ($N \ge 3$), và mệnh đề chọn tuple $\bigvee_{i=1}^{m} S_i$ có tới **$m$ literal dương** $\Rightarrow$ **KHÔNG phải Horn Clause (Non-Horn)**.
- **Hệ quả:** `Forward Chaining` (Slide 24–25) chỉ vận hành bằng *Modus Ponens tổng quát* trên tập luật Horn tất định, không có cơ chế **rẽ nhánh giả sử (Branching)** và **quay lui (Backtracking)** khi phải chọn 1 trong nhiều giá trị khả dĩ. Do đó bắt buộc phải sử dụng **SAT Solver (DPLL)** hoặc **CSP Backtracking**.

---

## 3. Grounding sang CNF: Quy trình 4 bước & So sánh 2 phương pháp mã hóa Cage

### 3.1. Biến mệnh đề cơ sở
Với mỗi $r, c \in \{0..N-1\}$ và $v \in \{1..N\}$, tạo biến Boolean $X_{r,c,v} \equiv \text{Val}(r, c, v)$ (tổng cộng $N^3$ biến cơ sở, đánh số DIMACS $1 \dots N^3$).

### 3.2. Minh họa quy trình 4 bước chuyển CNF (theo Slide 33–34)
Ví dụ với ràng buộc cấm một tuple không hợp lệ $(v_1, v_2)$ trên hai ô của cage:
$$\neg\big(X_{r_1,c_1,v_1} \land X_{r_2,c_2,v_2}\big)$$
- **B1 (Khử $\rightarrow, \leftrightarrow$):** Không có phép kéo theo.
- **B2 (Đẩy $\neg$ vào trong — De Morgan 1, NNF):** $\neg X_{r_1,c_1,v_1} \lor \neg X_{r_2,c_2,v_2}$.
- **B3 (Phân phối) & B4 (Rút gọn):** Đã ở sẵn dạng 1 clause hợp lệ.

Tương tự với **Selector / Tseitin Encoding**:
Gọi tập các tuple hợp lệ của cage $C$ là $\{T_1, \dots, T_m\}$. Nếu $m \ge 2$, tạo $m$ biến chọn phụ $S_1, \dots, S_m$:
1. Phải chọn ít nhất một tuple hợp lệ: $(S_1 \lor S_2 \lor \dots \lor S_m)$.
2. $S_i \rightarrow \bigwedge_{j=1}^{k} X_{r_j,c_j,v_{i,j}} \equiv \bigwedge_{j=1}^{k} (S_i \rightarrow X_{r_j,c_j,v_{i,j}})$. Áp dụng B1 khử `→`:
   $$\bigwedge_{j=1}^{k} (\neg S_i \lor X_{r_j,c_j,v_{i,j}})$$
*(Nếu $m = 1$, không cần biến phụ mà xuất thẳng $k$ unit clauses $X_{r_j,c_j,v_{1,j}}$; nếu $m = 0$, xuất cặp mâu thuẫn $X_{0,0,1} \land \neg X_{0,0,1}$.)*

### 3.3. Tại sao Selector/Tseitin vượt trội hơn Forbidden-Tuple khi $N$ & kích thước cage tăng?
1. **Về kích thước CNF:** Với cage $k$ ô trên bàn $N \times N$, số tổ hợp tổng quát là $N^k$. `Forbidden-Tuple` sinh tới $N^k - m$ mệnh đề dài $k$ literal, trong khi `Selector/Tseitin` chỉ sinh $1 + m \cdot k$ mệnh đề nhị phân rất ngắn (ví dụ trên `test_12_6x6_hard_large_cages`: `Forbidden` sinh **4.375 clauses**, `Selector` chỉ sinh **2.178 clauses**).
2. **Về sức mạnh Unit Propagation (nhân tố quyết định tốc độ):**
   - `Forbidden-Tuple` chỉ tạo các clause toàn literal âm ($\neg X_1 \lor \dots \lor \neg X_k$). Khi $k = 3$ hoặc $4$, mệnh đề chỉ trở thành Unit Clause khi đã có $k - 1$ ô được gán `True` — DPLL buộc phải đoán mò và quay lui nhiều hơn hẳn: trên `11_6x6` cần `2.568` decisions (~`2,1s`), trên `12_6x6` (nhiều cage lớn) giải được lần 1 nhưng lần kiểm tra duy nhất vượt `15s` nên chỉ kết luận `UNKNOWN` (`11.837` decisions).
   - `Selector/Tseitin` có sẵn mệnh đề dương $(S_1 \lor \dots \lor S_m)$ và các mệnh đề kéo theo $(\neg S_i \lor X_{r_j,c_j,v_{i,j}})$ nên kích hoạt **Unit Propagation ngay từ độ sâu nông**, giúp giải & kiểm tra duy nhất cả hai bàn `6×6` chỉ trong **~80 ms** (`52` decisions) và **~120 ms** (`69` decisions).

---

## 4. Pseudocode các thuật toán cốt lõi

### 4.1. Thuật toán DPLL (`Source/dpll_solver.py`)
```text
function DPLL(clauses, val, use_pure_literal):
    ok <- UNIT-PROPAGATE(clauses, val)
    if not ok: return UNSAT
    if use_pure_literal:
        PURE-LITERAL-ELIMINATE(clauses, val)
    if mọi clause đều đã có ít nhất 1 literal True:
        return SAT(val)
    lit <- MOMS-SELECT(clauses, val)   // chọn biến xuất hiện nhiều nhất trong các clause ngắn nhất chưa thỏa
    for branch in [lit, -lit]:
        mark <- len(trail)
        if ASSIGN-AND-PROPAGATE(branch) == OK:
            if DPLL(clauses, val, use_pure_literal) == SAT:
                return SAT
        ROLLBACK(trail, mark)          // hoàn tác O(occ) không cần copy danh sách clauses
    return UNSAT
```

### 4.2. Kiểm tra tính duy nhất bằng Blocking Clause
Sau khi DPLL lần 1 trả về nghiệm lưới $G$, dựng mệnh đề chặn **chỉ trên $N^2$ biến cơ sở $X_{r,c,G[r][c]}$** (không đưa biến phụ $S_i$ vào vì hai cách chọn $S_i$ khác nhau có thể đại diện cho cùng một lưới):
$$B(G) = \bigvee_{r=0}^{N-1}\bigvee_{c=0}^{N-1} \neg X_{r,c,G[r][c]}$$
Chạy DPLL lần 2 trên $\text{CNF} \land B(G)$: `UNSAT ⇒ UNIQUE`; `SAT ⇒ MULTIPLE`; quá timeout ⇒ `UNKNOWN`.

### 4.3. Baseline CSP Backtracking (`Source/backtracking_solver.py`)
1. **Node Consistency:** Thu hẹp miền $D(r, c)$ theo hợp các giá trị xuất hiện trong `valid_tuples` của cage chứa $(r, c)$.
2. **Variable Selection:** Chọn ô chưa gán bằng **MRV** (kích thước $|D(r,c)|$ nhỏ nhất), hòa chọn theo **Degree Heuristic** (nhiều ô chưa gán cùng hàng/cột/cage nhất).
3. **Forward Checking + Cage-Domain Propagation:** Khi thử $X_{r,c} = v$, loại $v$ khỏi các ô cùng hàng/cột và lọc tập `valid_tuples` còn khả thi của cage đó để thu hẹp miền các ô còn lại trong cage; bất kỳ miền nào rỗng $\Rightarrow$ quay lui tức thì.

---

## 5. Kết quả thực nghiệm thực tế (`outputs/benchmark_summary.csv`)

Thống kê đo đạc trực tiếp trên bộ `13` puzzles (`3×3` đến `6×6`, `timeout = 15s`, kiểm tra chế độ `check-unique`):

| Puzzle | Nhãn | DPLL (Auto) `[Vars / Cl / Dec / Time]` | DPLL (Forbidden) `[Cl / Dec / Time]` | DPLL (Selector) `[Vars / Cl / Dec / Time]` | CSP Backtracking `[Dec / BT / Time]` |
| :--- | :---: | :--- | :--- | :--- | :--- |
| `01_3x3_pdf_sample` | `SAT / UNIQUE` | `27 / 127 / 6 / 3.05ms` | `127 / 6 / 2.55ms` | `35 / 130 / 0 / 2.33ms` | `18 / 9 / 1.71ms` |
| `02_3x3_unique_sub_div` | `SAT / UNIQUE` | `27 / 125 / 6 / 2.58ms` | `125 / 6 / 2.52ms` | `37 / 134 / 0 / 2.28ms` | `18 / 9 / 1.50ms` |
| `03_3x3_multiple` | `SAT / MULTIPLE` | `45 / 166 / 9 / 3.99ms` | `109 / 9 / 2.55ms` | `45 / 166 / 9 / 3.92ms` | `24 / 6 / 2.44ms` |
| `04_3x3_unsat` | `UNSAT` | `39 / 152 / 0 / 1.95ms` | `114 / 0 / 1.31ms` | `39 / 149 / 0 / 1.79ms` | `1 / 1 / 0.28ms` |
| `05_4x4_unique_easy` | `SAT / UNIQUE` | `78 / 409 / 0 / 7.28ms` | `455 / 6 / 8.62ms` | `86 / 405 / 0 / 6.96ms` | `32 / 16 / 4.09ms` |
| `06_4x4_unique_all_ops` | `SAT / UNIQUE` | `70 / 391 / 0 / 6.46ms` | `422 / 0 / 6.95ms` | `80 / 387 / 0 / 6.19ms` | `32 / 16 / 3.64ms` |
| `07_4x4_multiple` | `SAT / MULTIPLE` | `160 / 725 / 27 / 27.18ms` | `337 / 49 / 15.44ms` | `160 / 725 / 27 / 26.67ms` | `40 / 8 / 9.69ms` |
| `08_5x5_unique_standard` | `SAT / UNIQUE` | `166 / 1007 / 46 / 38.13ms` | `1274 / 1191 / 505.70ms` | `180 / 989 / 48 / 37.40ms` | `74 / 49 / 13.66ms` |
| `09_5x5_large_cages` | `SAT / UNIQUE` | `209 / 1216 / 52 / 48.83ms` | `1624 / 125 / 103.98ms` | `223 / 1189 / 0 / 25.90ms` | `56 / 31 / 17.80ms` |
| `10_5x5_unsat` | `UNSAT` | `605 / 3249 / 0 / 51.54ms` | `845 / 0 / 30.58ms` | `607 / 3236 / 0 / 52.77ms` | `0 / 0 / 3.25ms` |
| `11_6x6_unique_standard` | `SAT / UNIQUE` | `295 / 2126 / 592 / 482.71ms` | `2763 / 2568 / 2150ms` | `317 / 2027 / 52 / 80.03ms` | `163 / 127 / 32.97ms` |
| `12_6x6_hard_large_cages` | `SAT / UNIQUE` | `306 / 2279 / 244 / 263.64ms` | `4376 / 11837 / 15030ms (UNKNOWN)` | `344 / 2178 / 69 / 119.71ms` | `94 / 58 / 42.27ms` |
| `13_invalid_disconnected` | `INVALID` | `Validator phát hiện ngay` | `—` | `—` | `—` |

*Nhận xét bổ sung cho Báo cáo:* Tại `10_5x5_unsat`, `Selector` có `3.236 clauses` nhiều hơn `Forbidden` (`845 clauses`) vì puzzle có 4 hàng ngang đều là cage 5 ô phép `+` (`target=15`). Mọi hoán vị không trùng số của $1..5$ đều có tổng $15$, nên mỗi hàng có $5! = 120$ tuple hợp lệ: `Selector` sinh $120$ biến phụ và $1 + 120 \cdot 5 = 601$ mệnh đề cho mỗi hàng ($\times 4 = 480$ biến phụ), còn `Forbidden` **không sinh mệnh đề nào** cho các cage này (không có tuple Latin-hợp lệ nào bị cấm). Cage `×120` vô nghiệm thì cả hai encoding đều phát hiện như nhau (`valid_count = 0` ⇒ cặp mâu thuẫn `[1], [-1]`). Đây là minh họa thực nghiệm rất hay cho nhận xét độ khó CNF phụ thuộc vào **loại toán tử và số cách phân hoạch của cage**.

---

## 6. Phân công công việc cho Nhóm 3 Thành viên (chuẩn Mục 7 & 8)

| Thành viên | Mảng chuyên môn phụ trách | File code & sản phẩm sở hữu | Trách nhiệm khi Thuyết trình & Demo (15 phút) |
| :--- | :--- | :--- | :--- |
| **Thành viên 1 (Nhóm trưởng / Logic & DPLL)** | Hệ tiên đề FOL, Grounding `ExactlyOne` / Latin, kiến trúc DPLL, chứng minh Blocking Clause & tính đúng đắn | `Source/cnf_encoder.py`, `Source/dpll_solver.py`, mục FOL & DPLL trong `Report.pdf` | Trình bày Mô hình FOL, giải thích lý do Horn không giải được KenKen, phân tích sự bùng nổ của Forbidden vs Tseitin Selector |
| **Thành viên 2 (CSP, Validator & Thực nghiệm)** | Kiểm tra input JSON (`BFS` liên thông), Baseline CSP Backtracking, Solution Checker độc lập & chạy Benchmark vẽ biểu đồ | `Source/cage_utils.py`, `Source/validator.py`, `Source/checker.py`, `Source/backtracking_solver.py`, `Source/benchmark.py`, bộ `tests/` | Demo chạy CLI benchmark/unittest, giải thích cơ chế `MRV + Forward Checking + Cage Propagation`, trình bày bảng/biểu đồ so sánh `DPLL` vs `CSP` |
| **Thành viên 3 (GUI Trace Replay & Tổng hợp)** | Hệ thống CLI `main.py`, HTTP Server & Web GUI tương tác kèm Trace Replay (+10đ cộng), biên tập `Report.pdf` & `README.md` | `main.py`, `Source/gui_server.py`, `Source/web/*`, `README.md`, dựng slide & `Report.pdf` | Điều khiển Demo trực tiếp 3–5 phút trên GUI (chạy 3 test tăng dần độ khó `3×3 → 4×4 → 6×6` kèm replay trace `Unit Propagation` & `Backtrack`), trả lời câu hỏi kiến trúc & tái lập thí nghiệm |

---

## 7. Bộ 16 Câu hỏi Vấn đáp Ôn tập (kèm gợi ý trả lời chuẩn)

1. **Hỏi:** *Vì sao ở bài toán KenKen không thể chuyển FOL thành mệnh đề Horn rồi chạy Forward Chaining để tìm nghiệm?*
   **Đáp:** Vì ràng buộc `AtLeastOne` của mỗi ô ($X_{r,c,1} \lor \dots \lor X_{r,c,N}$) có $N \ge 3$ literal dương nên không phải Horn Clause (tối đa 1 literal dương). Forward Chaining chỉ kích hoạt Modus Ponens tất định, không biết phân nhánh thử-sai.
2. **Hỏi:** *Tại sao lại có câu `Row AtLeastOne` trong `cnf_encoder.py` dù toán học đã suy ra được từ `Cell ExactlyOne` và `Row AtMostOne`?*
   **Đáp:** Về ngữ nghĩa logic là thừa (implied), nhưng thêm vào CNF giúp `Unit Propagation` phát hiện ngay nếu một số $v$ chỉ còn duy nhất 1 cột khả dĩ trên một hàng, giảm mạnh số bước đoán mò.
3. **Hỏi:** *Trong `cage_utils.py`, tại sao khi liệt kê tuple của một cage phép `+` có 2 ô cùng hàng, ta loại ngay các tuple trùng số?*
   **Đáp:** Vì luật Latin cấm hai ô cùng hàng/cột mang cùng giá trị. Lọc sớm giúp giảm số biến phụ $S_i$ ở mã hóa `Selector` và tránh tạo clause thừa ở `Forbidden`.
4. **Hỏi:** *Diễn giải hai phép toán `-` và `÷` không thứ tự trong FOL và code như thế nào?*
   **Đáp:** Với 2 ô nhận giá trị $a, b$: phép trừ thỏa $|a - b| = T$ (tức $a - b = T \lor b - a = T$); phép chia thương nguyên thỏa $(a = T \cdot b) \lor (b = T \cdot a)$ (tránh phép chia thực gây sai số dấu phẩy động).
5. **Hỏi:** *Nếu dùng `Selector/Tseitin encoding`, biến phụ $S_i$ hoạt động ra sao và cần bao nhiêu biến/mệnh đề?*
   **Đáp:** Nếu cage $k$ ô có $m \ge 2$ tuple hợp lệ, tạo $m$ biến $S_1..S_m$, thêm 1 mệnh đề $(S_1 \lor \dots \lor S_m)$ và $m \cdot k$ mệnh đề $(\neg S_i \lor X_{r_j,c_j,v_{i,j}})$. Phép biến đổi bảo toàn tính khả thỏa (equisatisfiable).
6. **Hỏi:** *Vì sao trong `build_blocking_clause()` tuyệt đối chỉ được phủ định các biến cơ sở $X_{r,c,v}$ mà KHÔNG đưa biến phụ $S_i$ vào?*
   **Đáp:** Vì ta kiểm tra tính duy nhất của **bảng nghiệm $N \times N$**, không phải tính duy nhất của phép gán biến phụ; phủ định luôn $S_i$ có thể không chặn đúng lưới hoặc gây sai lệch khi hai tổ hợp phụ ánh xạ cùng 1 lưới.
7. **Hỏi:** *Tại sao trong thực nghiệm `6×6`, `DPLL (Forbidden)` cần ~`2,1s` (`11_6x6`) và không kịp kiểm tra duy nhất trong `15s` (`12_6x6`), trong khi `DPLL (Selector)` chỉ mất ~`80–120 ms`?*
   **Đáp:** `Forbidden` tạo toàn mệnh đề phủ định độ dài $k$, chỉ kích hoạt `Unit Propagation` khi $k-1$ ô trong cage đã gán; còn `Selector` tạo các clause ngắn kích hoạt `Unit Propagation` sớm qua chuỗi $\neg S_i \lor X$ và loại bỏ nhanh các nhánh vô nghiệm.
8. **Hỏi:** *Tại sao tắt `Pure Literal Elimination` mặc định trong DPLL (`DPLL Auto` nhanh hơn `DPLL Auto + PureLit`)?*
   **Đáp:** Trong bài toán KenKen, tính đối xứng của `AtLeastOne` (+) và `AtMostOne` (-) khiến các biến cơ sở hiếm khi giữ một cực tính duy nhất; việc quét lại danh sách clause chưa thỏa ở mỗi nút nhánh để tìm Pure Literal tốn thời gian $O(\text{clauses})$ làm chậm tốc độ chung.
9. **Hỏi:** *Làm thế nào DPLL của nhóm hoàn tác (rollback) khi quay lui mà không phải `deepcopy` danh sách mệnh đề?*
   **Đáp:** Nhóm dùng mảng `val`, `sat_count[ci]`, `rem_count[ci]` kết hợp danh sách kề `pos_occ`/`neg_occ` và ngăn xếp `trail`. Khi gán/hoàn tác một biến chỉ cập nhật đúng các clause chứa biến đó với độ phức tạp $O(\text{occ}(v))$.
10. **Hỏi:** *Nếu DPLL hết thời gian ở lần chạy kiểm tra tính duy nhất (đã tìm được 1 nghiệm), hệ thống phải báo gì?*
    **Đáp:** Phải giữ nguyên `status = SAT` (xuất nghiệm đã tìm và kiểm chứng được), còn `uniqueness = UNKNOWN` — tuyệt đối không được báo bừa là `UNIQUE`.
11. **Hỏi:** *CSP Backtracking của nhóm cải tiến so với tìm kiếm mù (DFS thuần) ở những điểm nào theo slide CSP?*
    **Đáp:** Dùng **Node Consistency** khởi tạo, chọn biến bằng **MRV + Degree Heuristic**, và cắt tỉa bằng **Forward Checking** (hàng/cột) kết hợp **Cage-Domain Propagation** (lọc tuple hợp lệ của cage).
12. **Hỏi:** *So sánh vì sao trên `6×6`, `CSP Backtracking` (`~30–53 ms`) nhanh hơn `DPLL Selector` (`~80–120 ms`)?*
    **Đáp:** CSP chỉ dùng $N^2 = 36$ biến miền nguyên $\{1..6\}$ và lọc trực tiếp bộ tuple của từng cage trên cấu trúc miền thu gọn; trong khi DPLL phải ground thành $N^3 = 216$ biến Boolean + biến phụ Tseitin tạo hàng nghìn mệnh đề rời rạc trong Python thuần.
13. **Hỏi:** *Kiểm tra tính hợp lệ của JSON đầu vào (`INVALID`) gồm những điều kiện nào?*
    **Đáp:** Kiểm tra `size` hợp lệ, phủ kín đúng $N^2$ ô không thiếu không trùng, số lượng ô khớp toán tử (`=` đúng 1 ô, `-`/`/` đúng 2 ô, `+`/`x` $\ge 2$ ô), và kiểm tra **liên thông trực giao** từng cage bằng **BFS**.
14. **Hỏi:** *Khi dùng AI hỗ trợ đồ án, nhóm kiểm soát và xác minh tính chính xác bằng cách nào (quy tắc Mục 7)?*
    **Đáp:** Mọi thuật toán (`cnf_encoder`, `dpll_solver`, `backtracking_solver`) đều tự cài đặt không gọi `PySAT`/`Z3`, có `checker.py` độc lập kiểm nghiệm từng lưới đầu ra, và có bộ `13` unit test kiểm tra đối chiếu chéo giữa hai thuật toán trên toàn bộ `13` puzzle.
15. **Hỏi:** *Hướng cải tiến tiếp theo cho đồ án là gì?*
    **Đáp:** Nâng cấp `DPLL` lên **CDCL** (Slide 41: Conflict Analysis + Clause Learning + Two-Watched Literals + Non-chronological Backtracking) và nâng cấp `CSP` từ Forward Checking lên **MAC / AC-3** (Slide 23) để giải mượt các bàn $9\times 9$ trở lên.
16. **Hỏi:** *Khi `_assign_literal` gặp mệnh đề rỗng giữa chừng, tại sao không được `return False` ngay?*
    **Đáp:** Vì biến đã được đưa vào `trail`, và `_rollback` sẽ cộng lại `rem_count` cho **mọi** clause trong danh sách occurrence của biến đó. Nếu thoát sớm, các clause phía sau chưa bị trừ mà vẫn bị cộng khi hoàn tác ⇒ `rem_count` dư dần, `Unit Propagation` bỏ sót unit clause và phát hiện xung đột muộn (đáp án vẫn đúng nhưng số decisions tăng vọt, có thể TIMEOUT). Cách đúng: cập nhật hết danh sách, ghi nhận cờ xung đột rồi mới trả về. Test hồi quy `test_dpll_rollback_restores_clause_counters` kiểm tra mọi `rem_count`/`sat_count` trở về giá trị ban đầu sau khi quay lui về mức 0.
