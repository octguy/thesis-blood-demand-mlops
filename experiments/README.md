# Chạy lại các thí nghiệm

Dành cho người tự làm bằng tay: chép từng lệnh, đọc xem kết quả có đúng như mô tả không, rồi đi tiếp. Không cần Docker, tài khoản hay quyền truy cập nào. Mỗi bước ghi rõ **mất bao lâu** và **thấy gì là đúng**.

| Bạn muốn | Làm | Thời gian |
|---|---|---|
| **Tự đi từ số liệu đến kết luận**, không dùng hệ thống | [notebooks/18_from_data_to_conclusions.ipynb](../notebooks/18_from_data_to_conclusions.ipynb), chín bước, đáp án được giấu | 45 phút |
| Hiểu vì sao làm từng bước như vậy, và chỗ nào còn yếu | [METHOD.md](METHOD.md) | 15 phút |
| Hiểu các con số được tính thế nào | Mở [notebooks/17_four_levels.ipynb](../notebooks/17_four_levels.ipynb), đọc ngay trên GitHub | 20 phút đọc |
| Tự tính lại điểm số từ dự báo đã lưu | Chạy notebook đó ([cách mở](#mở-notebook-trên-máy)) | 5 phút |
| Kiểm tra hệ thống chạy ra đúng dự báo như khóa luận | Bước 1 đến 4 | 15 phút |
| Chạy lại toàn bộ kết quả của Chương 7 | Bước 1 đến 8 | khoảng nửa ngày, máy tự chạy |

Các tệp khác: [lập luận](METHOD.md) · [dữ liệu](DATASETS.md) · [lịch sử lượt chạy](levels/runs.csv) · [mọi thí nghiệm của đề tài](#mọi-thí-nghiệm-của-đề-tài).

## Cần có

- Linux (x86_64 hoặc ARM). Trên Windows dùng WSL2 với Ubuntu 24.04. macOS chưa thử.
- Python 3.12, Git, khoảng 4 GB RAM trống và 5 GB đĩa.
- Trên Ubuntu 24.04: `sudo apt install git python3.12-venv libgomp1`

## Bước 1. Lấy mã nguồn và cài thư viện (khoảng 5 phút)

```bash
git clone https://github.com/octguy/thesis-blood-demand-mlops.git bloodcast
cd bloodcast
python3.12 -m venv .venv
.venv/bin/pip install --require-hashes --no-deps -r requirements.lock.txt
.venv/bin/pip install --no-deps -e .
```

`requirements.lock.txt` ghi đúng phiên bản của từng thư viện. Dùng phiên bản khác thì mô hình có thể cho số khác.

Mỗi khi mở cửa sổ dòng lệnh mới, vào thư mục `bloodcast` rồi chạy hai dòng này trước:

```bash
source .venv/bin/activate
export PYTHONPATH=src:tools BLOODCAST_SOURCE_REVISION=$(git rev-parse HEAD)
```

## Bước 2. Tải dữ liệu (khoảng 1 phút)

```bash
python tools/fetch_public_data.py du-lieu
```

**Đúng khi** dòng cuối là `XONG: đủ dữ liệu, đúng với khóa luận.` Nếu thấy `SAI`, nguồn đã đổi số liệu: xem [DATASETS.md](DATASETS.md).

## Bước 3. Tạo các lượt chạy (vài giây)

```bash
python tools/run_levels.py prepare ket-qua/tieu-cau --source platelets --file "du-lieu/zenodo/All16-19_feature+demand.csv"
python tools/run_levels.py prepare ket-qua/thay-doi --source changed --file du-lieu/transport
```

Mỗi lượt chạy là một thư mục, ví dụ `ket-qua/tieu-cau/2018-C`. Trong đó `ops.yaml` là cấu hình. Bốn mức chỉ khác nhau **một chữ** ở dòng `level`. Tự xem:

```bash
diff ket-qua/tieu-cau/2018-S1/ops.yaml ket-qua/tieu-cau/2018-C/ops.yaml
```

Ngoài dòng `level`, chỉ có các dòng đường dẫn khác nhau.

## Bước 4. Chạy thử một đoạn ngắn và so với bản gốc (khoảng 3 phút)

```bash
python tools/run_levels.py run ket-qua/tieu-cau/2018-C --light --until 2018-03-31
python tools/run_records.py check ket-qua/tieu-cau/2018-C
```

**Đúng khi** thấy:

```
2018-C: 90 đêm, đến 2018-03-31 (bản gốc 365 đêm)
  dự báo: 270 số được so, lệch lớn nhất 4.3e-07, 0 số lệch quá 1e-06, 0 số không có ở cả hai bên
  quyết định: 13 của bạn, 13 của bản gốc, trùng hết
  KẾT LUẬN: TÁI LẬP ĐƯỢC
```

Tệp gốc lưu chín chữ số nên luôn lệch cỡ 0,0000004. Trong lúc chạy, thư viện in nhiều dòng `WARNING`; bỏ qua được.

`--light` chạy các đêm liên tiếp trong một phiên cho nhanh. Bỏ `--light` thì mỗi đêm khởi động lại từ đầu như khi vận hành thật và lưu cả bản sao dữ liệu của từng đêm; chậm hơn khoảng năm lần, dự báo và quyết định giống hệt. Các lượt tiểu cầu của khóa luận chạy theo cách chậm.

## Bước 5. Chạy hết

Tiểu cầu, tám lượt:

```bash
for r in ket-qua/tieu-cau/*/; do python tools/run_levels.py run "$r" --light; done
python tools/run_records.py check ket-qua/tieu-cau/*/
```

Xe buýt, tàu và điện, mười hai lượt:

```bash
for r in ket-qua/thay-doi/*-*/; do python tools/run_levels.py run "$r" --light; done
python tools/run_records.py check ket-qua/thay-doi/*-*/
```

Bị ngắt giữa chừng thì chạy lại đúng lệnh cũ: mỗi lượt tiếp tục từ đêm chưa có. Muốn nhanh, mở nhiều cửa sổ và chạy các lượt khác nhau, mỗi lượt dùng một nhân và khoảng 1 GB RAM. Thời gian của từng lượt gốc ở cột `started_at`, `finished_at` của [levels/runs.csv](levels/runs.csv).

**Đúng khi** mọi lượt đều kết thúc bằng `TÁI LẬP ĐƯỢC`.

## Bước 6. Chạy các cách làm thủ công để so sánh

Người chọn lại mô hình mỗi năm, mỗi quý, và trung bình bốn tuần cùng thứ:

```bash
python tools/run_changed_pattern_study.py du-lieu/transport --out ket-qua/thu-cong
```

Lệnh này ghi bảng từng ngày vào `du-lieu/daily.csv`.

## Bước 7. Tính điểm và so với bảng của khóa luận

Các lệnh dưới đây ghi đè lên bảng trong repo. Nếu bạn tái lập được, **không tệp nào thay đổi**.

```bash
B=reports/thesis_study/config_driven
python tools/compare_levels.py platelets ket-qua/tieu-cau "du-lieu/zenodo/All16-19_feature+demand.csv" --out $B
python tools/compare_levels.py changed ket-qua/thay-doi du-lieu/daily.csv --out $B
python tools/judge_decisions.py ket-qua/tieu-cau/2018-B ket-qua/tieu-cau/2018-C ket-qua/tieu-cau/2019-B ket-qua/tieu-cau/2019-C --out $B/decisions_platelets.csv
python tools/judge_decisions.py ket-qua/thay-doi/{cta_bus,cta_rail,gb_power}-C ket-qua/thay-doi/{cta_bus,cta_rail,gb_power}-B --out $B/decisions_changed.csv
python tools/level_tables.py
git status --short reports report/generated
```

**Đúng khi** lệnh cuối không in gì. Trên máy khác loại, vài chữ số thập phân cuối có thể khác; dùng `git diff` để xem.

Tệp nào trả lời câu hỏi nào:

| Tệp trong `reports/thesis_study/config_driven/` | Trả lời |
|---|---|
| `levels_main.csv` | 14 phép so chính trên tiểu cầu |
| `changed_main.csv` | 12 phép so chính trên xe buýt, tàu, điện |
| `levels_scores.csv`, `changed_scores.csv` | Điểm, độ phủ, độ rộng của từng mức, từng năm |
| `changed_adaptation.csv`, `changed_first_weeks.csv` | Sau cú sụt năm 2020, bao lâu thì hồi phục |
| `decisions_*.csv` | Mỗi quyết định tự động đúng hay sai |
| `*_workload.csv` | Người phải trả lời và xem bao nhiêu cảnh báo |
| `false_alarms.csv` | Báo nhầm khi không có gì thay đổi |

## Bước 8. Đếm báo nhầm (khoảng 40 phút)

```bash
python tools/run_false_alarms.py "du-lieu/zenodo/All16-19_feature+demand.csv" --years 24 --workers 2 --out reports/thesis_study/config_driven/false_alarms.csv
```

Mỗi năm giả lập dùng một hạt giống cố định, từ 0 đến 23, nên lần nào chạy cũng ra cùng kết quả.

## Bước 9. Nhớ dài hay nhớ ngắn (tùy chọn, khoảng nửa ngày)

Bước này trả lời: học từ toàn bộ lịch sử, từ 365 ngày gần nhất, chọn một lần, hay chọn lại ở mỗi bước. Cần có kết quả của bước 4 và 5.

```bash
F="du-lieu/zenodo/All16-19_feature+demand.csv"
python tools/run_levels.py prepare ket-qua/nho365 --source platelets --file "$F" --levels C --window 365
python tools/run_levels.py prepare ket-qua/nho365 --source changed --file du-lieu/transport --levels B C --window 365
for cach in once both; do
  python tools/run_levels.py prepare ket-qua/nho-chon --source platelets --file "$F" --levels C --memory $cach
  python tools/run_levels.py prepare ket-qua/nho-chon --source changed --file du-lieu/transport --levels C --memory $cach
done
for d in ket-qua/nho365/*-w365/ ket-qua/nho-chon/*-w*/; do python tools/run_levels.py run $d --light; done
python tools/compare_memories.py ket-qua "$F" --out reports/thesis_study/exploratory/memory
python tools/run_false_alarms.py "$F" --years 24 --workers 2 --memory both --out reports/thesis_study/exploratory/memory/false_alarms_chosen.csv
git status --short reports
```

**Đúng khi** `compare_memories.py` in `not finished: nothing` và lệnh cuối không in gì. `memory_scores.csv` là điểm của từng cách, `memory_gains.csv` là chênh lệch và khoảng 95 %, `memory_signals.csv` so mức B và C với từng trí nhớ,
`memory_choices.csv` ghi mỗi lần học dùng trí nhớ nào.

## Mở notebook trên máy

Dùng một môi trường riêng để không đụng tới thư viện đã khóa:

```bash
python3.12 -m venv .nb
.nb/bin/pip install jupyterlab pandas matplotlib
.nb/bin/jupyter lab notebooks/17_four_levels.ipynb
```

Bấm **Run → Run All Cells**. Notebook chỉ đọc tệp trong [levels/](levels/), không cần làm các bước ở trên.

## Khi kết quả không khớp

1. `git status --short`: có sửa tệp nào trong `src`, `tools` hay `configs` không?
2. `pip list | grep -i -E "numpy|pandas|scikit|lightgbm|xgboost"`: phiên bản có đúng với `requirements.lock.txt` không?
3. `run_records.py check` in đêm đầu tiên bị khác. Từ đêm đó trở đi thường khác theo, nên chỉ cần tìm hiểu đêm đầu tiên.
4. Muốn biết đêm đó hệ thống nghĩ gì, xem `decisions.csv.gz` hoặc phần 5 của notebook.

## Lịch sử các lượt chạy

[levels/runs.csv](levels/runs.csv) ghi 20 lượt chạy công khai: mức, chuỗi, đêm đầu, đêm cuối, giờ chạy, commit, mã băm dữ liệu, mô hình khởi đầu, số câu hỏi đã trả lời và kết quả kiểm chứng độc lập. Tất cả chạy ngày 31/12/2026 trên một máy ARM bốn nhân.

Những điều bảng đó không nói hết:

- **Tám lượt tiểu cầu** chạy bằng commit `086a814`, **mười hai lượt còn lại** bằng `5f87b37`. Giữa hai commit chỉ khác câu chữ trên trang, trong hồ sơ, và chế độ `--light`.
- Lượt `gb_power-S1` bị dừng ở đêm 12/02/2022 vì hết giới hạn thời gian, rồi chạy tiếp từ đêm đó.
- `independent_check` của tiểu cầu là 23 trên 24. Phép không đạt hỏi về trace của từng dự báo, mà các lượt này không bật lưu trace. Với mười hai lượt kia, hai phép bị bỏ qua vì `--light` không lưu nhật ký từng đêm và hồ sơ MLflow.
- **Hai lượt phát lại đầu tiên** của thiết kế này, cũng trong ngày 31/12/2026, đã bị bỏ vì chạy trước khi sửa xong luật. Không số nào của chúng được dùng.
- Hồng cầu cũng chạy bốn mức. Kết quả nằm trong thư mục nội bộ, không có trong repo này.

Bản kiểm chứng độc lập chạy bằng `tools/verify_production.py --refit`; chương trình này không dùng mã của hệ thống.

## Mọi thí nghiệm của đề tài

`$F` là tệp tiểu cầu tải ở bước 2. Các đường dẫn kết quả tính từ `reports/thesis_study/`. Cột cuối ghi thật: **đã chạy lại** nghĩa là lệnh trong bảng đã được chạy lại từ một bản sao trống trong ngày 31/12/2026; **theo tài liệu** nghĩa là có đủ mã, cấu hình và hướng dẫn, nhưng chưa được chạy lại lần này.

| Câu hỏi | Lệnh | Kết quả | Giải thích | Tình trạng |
|---|---|---|---|---|
| Bốn mức trên tiểu cầu | `run_levels.py`, `compare_levels.py platelets` | `config_driven/levels_*` | [đặc tả](../docs/dac-ta-vong-doi.md), [kết quả](../docs/ket-qua-bon-muc.md) | **đã chạy lại** |
| Bốn mức khi quy luật thay đổi | `run_levels.py`, `compare_levels.py changed` | `config_driven/changed_*` | như trên | **đã chạy lại** |
| Báo nhầm khi không có gì đổi | `run_false_alarms.py` | `config_driven/false_alarms.csv` | như trên | **đã chạy lại** |
| Tinh chỉnh bao nhiêu cây, mô hình nào cho 7 và 30 ngày | `run_horizon_choice.py $F --out …` | `config_driven/trees_2017.csv`, `horizon_choice.csv` | [thiết kế](../docs/thiet-ke-theo-cau-hinh.md) | theo tài liệu |
| Chọn đặc trưng, mô hình, nhịp học lại | `run_thesis_study.py` | `1_*` đến `3_*` | [giao thức](../docs/giao-thuc-so-sanh.md), notebook 13–15 | theo tài liệu |
| Chọn ngưỡng cảnh báo, chạy song song, cửa sổ chỉnh khoảng | `run_threshold_study.py` | `4_*` | [giao thức](../docs/giao-thuc-nguong.md), notebook 16 | theo tài liệu |
| Căn cứ của từng con số | `run_basis_study.py`, `run_extra_basis_study.py` | `basis/` | [giao thức](../docs/giao-thuc-can-cu.md), [sổ căn cứ](../docs/so-can-cu.md) | theo tài liệu |
| Năm cách vận hành của thiết kế trước | `run_policy_study.py --year 2018` | bảng 4a, 4b | [tái lập](../docs/tai-lap.md) | theo tài liệu |
| Đưa lỗi vào số liệu | `run_fault_study.py --policy-study …` | `robustness/t8_faults.csv` và các bảng của Chương 7 | [giao thức, mục 4](../docs/giao-thuc-2019-v2.md) | theo tài liệu |
| Độ bền của kết luận, T1–T12 | `run_robustness_study.py --stage all` | `robustness/` | [giao thức](../docs/giao-thuc-kiem-tra-do-ben.md), [kết quả](../docs/ket-qua-kiem-tra-do-ben.md) | theo tài liệu |
| Mô hình ngoài hệ thống: ETS, Prophet, LSTM, Chronos | `run_gaps_b.py`, `gaps_b_bolt.py`, `run_gaps_e.py` | `gaps/B`, `gaps/E` | [B](../docs/ket-qua-bo-sung-B.md), [E](../docs/ket-qua-bo-sung-E.md) | theo tài liệu |
| Học toàn bộ hay cửa sổ ngắn; học lại hay tinh chỉnh | `run_update_study.py $F --out …` | `exploratory/updates/comparisons.csv` | [tài liệu](../docs/hoc-lai-va-tinh-chinh.md) | theo tài liệu |
| Mức nền có làm thay việc học lại không | `compare_refit_gain.py $F --out …` | `exploratory/updates/refit_gain.csv` | [hai chuỗi](../docs/khac-biet-giua-hai-chuoi.md) | theo tài liệu |
| Khi nhịp tuần bị đổi | `run_changed_demand_study.py $F --out …` | `exploratory/updates/` | như dòng cửa sổ học | theo tài liệu |
| Đầu vào dịch chuyển có báo được gì không | `run_feature_drift.py`, `run_relation_drift.py` | `exploratory/updates/` | [dịch chuyển](../docs/dich-chuyen-dac-trung.md) | theo tài liệu |
| Nhớ dài hay nhớ ngắn, chọn một lần hay chọn lại | `run_levels.py prepare … --window 365`, `--memory once`, `--memory both`; `compare_memories.py` | `exploratory/memory/` | [đặc tả 3.5, 3.6](../docs/dac-ta-vong-doi.md), [kết quả](../docs/ket-qua-bon-muc.md) | theo tài liệu |
| Người chọn lại mô hình theo năm, quý | `run_changed_pattern_study.py` | `exploratory/changed_pattern/` | [giao thức](../docs/giao-thuc-quy-luat-thay-doi.md) | **đã chạy lại** |
| Tổng 7 và 30 ngày so với cách đơn giản | `run_horizon_replication.py $F --out …` | `exploratory/updates/horizon_*` | [nhiều kỳ](../docs/du-bao-nhieu-ky.md) | theo tài liệu |
| Lượt thuê xe đạp | `run_bike_trial.py` | `exploratory/bikes.csv` | [chuỗi khác](../docs/thu-tren-chuoi-khac.md) | theo tài liệu |

Mỗi chương trình có hướng dẫn riêng: `python tools/TÊN.py --help`.
