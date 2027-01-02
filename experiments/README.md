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
D="data/external/zenodo_procurement/extracted/data+code"
mkdir -p "$D"
cp "du-lieu/zenodo/All16-19_feature+demand.csv" data/external/
cp "du-lieu/zenodo/All16-19_feature+demand.csv" "$D/"
```

Hai dòng `cp` cần có vì một số chương trình tìm tệp tiểu cầu trong `data/external/` chứ không nhận đường dẫn.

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

Ngày 01/01/2027, nhóm đã chạy lại các thí nghiệm dưới đây từ bản sao mới: tải lại mã, cài lại thư viện, tải lại dữ liệu. Kết quả mới được so với tệp đã công bố bằng [`tools/compare_results.py`](../tools/compare_results.py), từng giá trị một. Lệnh trong bảng là lệnh đã chạy thật.

Trước khi chạy, đặt hai biến:

```bash
F="du-lieu/zenodo/All16-19_feature+demand.csv"   # tiểu cầu
U=sqlite:///$PWD/nghien-cuu.db                    # nơi ghi MLflow, không cần máy chủ
```

**Trùng hẳn**: không giá trị nào khác. **Trùng**: chỉ khác ở chữ số thứ bảy trở đi, do loại máy. Kết quả tính từ `reports/thesis_study/`.

### Chọn mô hình và các ngưỡng

| Câu hỏi | Lệnh | Kết quả | Giải thích | Chạy lại |
|---|---|---|---|---|
| Chọn feature, mô hình, nhịp retrain | `run_thesis_study.py --stage predictors --tracking-uri $U`, rồi `models`, `cadence` | `1_*` đến `3_*` | [giao thức](../docs/giao-thuc-so-sanh.md), notebook 13–15 | Trùng hẳn, 40 phút |
| Chọn ngưỡng cảnh báo, chạy song song, chỉnh khoảng | `run_threshold_study.py --tracking-uri $U` | `4_*` | [giao thức](../docs/giao-thuc-nguong.md), notebook 16 | Trùng hẳn, 2 phút |
| Căn cứ của từng con số | `run_basis_study.py --stage … --tracking-uri $U`: `foundation`, `edges`, `cadence`, `policy`, `statistics`, `checks` | `basis/` | [giao thức](../docs/giao-thuc-can-cu.md), [sổ căn cứ](../docs/so-can-cu.md) | Trùng hẳn, 40 phút. Một bảng phụ của 2018 đã cũ và được thay ([ghi chú 1](#ghi-chú)) |
| Căn cứ, phần bổ sung | `run_extra_basis_study.py --stage … --tracking-uri $U`: `trees`, `lag_1`, `schedule_start`, `missing_day`, `alerts`, `missing_day_settings`, `weights`, `edges` | `basis/extra_*` | [giao thức](../docs/giao-thuc-can-cu-bo-sung.md) | Trùng hẳn, 30 phút |
| Giá trị nào tốt nhất, khi nào | xem [cuối giao thức](../docs/giao-thuc-tot-nhat-khi-nao.md#chạy-lại) | `best_when/` | [kết quả](../docs/ket-qua-tot-nhat-khi-nao.md) | Mới. Ba trong 40 chuỗi chạy hai lần, trùng hẳn |
| Điền ngày thiếu bằng cách nào | `imputation_sensitivity.py --out …` | `../zenodo_imputation_sensitivity.csv` | [sổ căn cứ](../docs/so-can-cu.md) | Trùng hẳn, 1 phút |
| Rà soát phương pháp trước năm 2019 | bản mã cũ: `run_method_review.py --part I --output R`, rồi `II`, `IIIa`, `IV` cùng thư mục | `method_review/` | [giao thức](../docs/giao-thuc-phuong-phap.md) | Trùng hẳn cả bốn phần, khoảng 2 giờ |

### Hệ thống thích nghi được với điều gì

| Câu hỏi | Lệnh | Kết quả | Giải thích | Chạy lại |
|---|---|---|---|---|
| Bốn mức trên tiểu cầu và khi quy luật thay đổi | bước 3 đến 7 | `config_driven/levels_*`, `changed_*`, `decisions_*` | [đặc tả](../docs/dac-ta-vong-doi.md), [kết quả](../docs/ket-qua-bon-muc.md) | Trùng hẳn |
| Báo nhầm khi không có gì đổi | `run_false_alarms.py $F --years 24 --out …/false_alarms.csv`; thêm `--memory both` cho bản chọn lại bộ nhớ | `config_driven/false_alarms.csv`, `exploratory/memory/false_alarms_chosen.csv` | như trên | Trùng hẳn, 50 phút mỗi bản |
| Nhớ dài hay ngắn, chọn một lần hay chọn lại | `run_levels.py prepare … --window 365`, `--memory once`, `--memory both`; `compare_memories.py` | `exploratory/memory/` | [đặc tả 3.5, 3.6](../docs/dac-ta-vong-doi.md) | Trùng hẳn, khoảng 2,5 giờ |
| Người chọn lại mô hình theo năm, quý | `run_changed_pattern_study.py du-lieu/transport --out …` | `exploratory/changed_pattern/` | [giao thức](../docs/giao-thuc-quy-luat-thay-doi.md) | Trùng hẳn, 10 phút |
| Học tất cả hay cửa sổ ngắn; học lại hay tinh chỉnh | `run_update_study.py $F --out …` | `exploratory/updates/comparisons.csv` | [tài liệu](../docs/hoc-lai-va-tinh-chinh.md) | Trùng hẳn, 2 phút |
| Tinh chỉnh LightGBM trong cả hệ thống | `run_update_replays.py M`, rồi `compare_update_replays.py $F --pair 2018 M/2018-tuned/replay.db M/2018-refit/replay.db --pair 2019 M/2019-tuned/replay.db M/2019-refit/replay.db --out …` | `exploratory/updates/system_replay*.csv` | như trên | Trùng hẳn, 45 phút |
| Các cách cập nhật LSTM | xem [tài liệu](../docs/hoc-lai-va-tinh-chinh.md#tái-lập-trên-dữ-liệu-công-khai), cần cài thêm PyTorch | `exploratory/lstm*.csv` | như trên | Trùng hẳn, 4 phút |
| Mức nền có làm thay việc học lại không | `compare_refit_gain.py $F --out …/refit_gain.csv` | `exploratory/updates/refit_gain.csv`, `weekday_change.csv` | [hai chuỗi](../docs/khac-biet-giua-hai-chuoi.md) | Trùng hẳn, 1 phút |
| Học lại sửa phần nào của mô hình | `probe_refit_groups.py $F > …/refit_groups.csv` | `exploratory/updates/refit_groups.csv` | như trên | Trùng hẳn, dưới 1 phút |
| Khi nhịp tuần bị đổi | `run_changed_demand_study.py $F --out …` | `exploratory/updates/changed_demand*.csv` | như dòng cửa sổ học | Trùng hẳn, 7 phút |
| Đầu vào dịch chuyển có báo được gì không | `run_feature_drift.py $F --out D`, `run_relation_drift.py $F --out …` | `exploratory/summary-*.json`, `updates/relation_*` | [dịch chuyển](../docs/dich-chuyen-dac-trung.md) | Trùng, 6 phút |
| Các số thống kê của năm câu hỏi | `five_question_statistics.py $F --drift D`, sau các dòng trên | `exploratory/updates/evidence.csv`, `detector.csv`, `funnel.csv` | [báo cáo](../report/nam-cau-hoi-bao-cao.tex) | Trùng hẳn, 1 phút |

### Dự báo 7 và 30 ngày

| Câu hỏi | Lệnh | Kết quả | Giải thích | Chạy lại |
|---|---|---|---|---|
| Tinh chỉnh bao nhiêu cây, mô hình nào cho 7 và 30 ngày | `run_horizon_choice.py $F --out …` | `config_driven/trees_2017.csv`, `horizon_choice.csv` | [thiết kế](../docs/thiet-ke-theo-cau-hinh.md) | Trùng hẳn, 2 phút |
| Tổng 7 và 30 ngày so với cách đơn giản | `run_horizon_replication.py $F --out …` | `exploratory/updates/horizon_*` | [nhiều kỳ](../docs/du-bao-nhieu-ky.md) | Trùng hẳn, dưới 1 phút |
| Mô hình riêng cho từng tầm | `backtest_outlook.py $F R --multi-horizon`, rồi `backtest_horizons.py $F R/prod_zenodo_2019.db … --workers 1` | `exploratory/horizons/` | như trên | Trùng hẳn, 5 phút. Bốn tệp không tạo lại được ([ghi chú 2](#ghi-chú)) |

### Độ bền, lỗi và mô hình ngoài hệ thống

| Câu hỏi | Lệnh | Kết quả | Giải thích | Chạy lại |
|---|---|---|---|---|
| Năm cách vận hành của thiết kế trước | bản mã cũ: `run_policy_study.py --year 2018 --output P18`, và `2019` | [gói kết quả trên GitHub](https://github.com/octguy/thesis-blood-demand-mlops/releases/tag/prod2019-protocol-v2) | [tái lập](../docs/tai-lap.md) | Trùng, 1 giờ mỗi năm |
| Đưa lỗi vào số liệu | bản mã cũ, cùng máy với dòng trên: `run_fault_study.py --policy-study P18 --output …` | các bảng của Chương 7 | [giao thức, mục 4](../docs/giao-thuc-2019-v2.md) | Trùng, 1 đến 3 giờ mỗi năm. Lỗi đặt vào ngày 15 hằng tháng; thêm `--day 1`, `--day 8`, `--day 22` cho ba lần thử phụ, cũng trùng |
| Độ bền của kết luận: T1–T5, T11, T12 | `run_robustness_study.py --stage all --references REF` | `robustness/T*`, `stars`, `verify` | [giao thức](../docs/giao-thuc-kiem-tra-do-ben.md), [kết quả](../docs/ket-qua-kiem-tra-do-ben.md) | Trùng, 2,5 giờ. Gắn tag trước ([ghi chú 6](#ghi-chú)) |
| Sức phát hiện, lỗi hiếm, khoảng dự báo: T6, T7, T9 | `robustness_statistics.py --stage statistics --runs REF --artifacts mlruns`, rồi `--stage mcs`, sau dòng trên và dòng chọn ngưỡng | `robustness/t6_*`, `t7_*`, `t9_*` | như trên | Trùng, dưới 1 phút ([ghi chú 5 và 6](#ghi-chú)) |
| Lỗi phần mềm (T8), hồng cầu (T10), diễn tập phục hồi (O2), agent tái lập và truy vết (O3) | không có lệnh | `robustness/t8_faults.csv`, `o2_*`, `o3_*` | như trên | **Không chạy lại được bằng một lệnh**: làm tay, trừ hồng cầu là dữ liệu riêng của bệnh viện. Người đọc chỉ xem được bản ghi |
| Chronos, ETS, Prophet, LSTM | `run_gaps_b.py`, `gaps_b_bolt.py`, `run_gaps_e.py`, `gaps_e_convergence.py` | `gaps/B`, `gaps/E` | [B](../docs/ket-qua-bo-sung-B.md), [E](../docs/ket-qua-bo-sung-E.md) | B trùng, 25 phút. E trùng hẳn, 40 phút |
| Dữ liệu hỏng và dữ liệu tương lai | bản mã `f2ac70f`: `run_gaps_c.py --references REF --work …` ([ghi chú 4](#ghi-chú)) | `gaps/C` | [C](../docs/ket-qua-bo-sung-C.md) | Trùng, 26 phút |
| Khôi phục từ bản sao lưu | `gaps_d_restore.py demo`, `postgres` | `gaps/D` | [D](../docs/ket-qua-bo-sung-D.md) | **Người ngoài không chạy lại được**: cần gói lịch sử chưa công bố |
| Chi phí và thao tác vận hành | `measure_ops.py $F bike.zip …` | `exploratory/ops_value/` | [định lượng](../docs/dinh-luong-van-hanh.md) | Trùng hẳn, trừ thời gian CPU |
| Lượt thuê xe đạp | `run_bike_trial.py > bikes.csv`, `run_bike_trial.py --point > bike_mae.csv` | `exploratory/bikes.csv`, `bike_mae.csv` | [chuỗi khác](../docs/thu-tren-chuoi-khac.md) | Trùng hẳn, 2 phút |

**Bản mã cũ** là bản ở tag `prod2019-protocol-v2`. Các nghiên cứu này từ chối chạy với mã mới hơn. Lấy nó ra thư mục bên cạnh, dùng lại thư viện đã cài:

```bash
git worktree add ../bloodcast-cu prod2019-protocol-v2
mkdir -p ../bloodcast-cu/data/external
cp "$F" ../bloodcast-cu/data/external/
PY=$PWD/.venv/bin/python
cd ../bloodcast-cu && export PYTHONPATH=$PWD/src:$PWD/tools
$PY tools/run_policy_study.py --year 2018 --output ../P18
```

**`REF`** là thư mục chứa kết quả của nghiên cứu năm cách vận hành: `REF/R2018_paid/daily_scores.csv` và `REF/R2019/P/daily_scores.csv`. T6, T7 và T9 cần cả thư mục kết quả chứ không chỉ một tệp: nghiên cứu năm cách ở `REF/R2018_paid` và `REF/R2019/P`, nghiên cứu đưa lỗi ở `REF/R2018_paid_F15` và `REF/R2019/F15`.

### Ghi chú

1. `basis/look_2018/interval_percent.csv`: ngày 25/12/2026 nhóm sửa dấu trong cách tính khoảng tin cậy và tính lại ba bảng dùng để quyết định, nhưng quên bảng này. Điểm số không đổi; bốn khoảng tin cậy rộng hơn nhiều. Bảng này không quyết định điều gì. Bản trong kho nay là bản tính lại.
2. `single_control.csv`, `one_challenger.csv`, `november_shadow.csv` và `runtime.csv` ghi hai cách chọn đã bị loại và thời gian chạy. Mã của hai cách đó không còn trong bản hiện tại.
3. "Cùng máy" ở dòng đưa lỗi: chương trình chỉ nhận nghiên cứu năm cách vận hành được ghi nhận trên chính máy đang chạy.
4. Chính phép thử dữ liệu hỏng cho thấy hệ thống bỏ lọt số quá thấp, nên ngày 28/12/2026 nhóm thêm quy tắc hỏi lại khi số dưới 1/5 mức nền. Với mã mới, phép thử dừng ở ngày 15/02/2018 để hỏi về con số 4 túi. Muốn ra đúng kết quả đã công bố, dùng bản mã trước quy tắc đó.
5. `mlruns` là kho MLflow mà dòng "Chọn ngưỡng cảnh báo" đã ghi vào. Lần kiểm tra ngày 01/01/2027 chỉ dùng kết quả vừa chạy lại, không dùng tệp cũ nào của nhóm.
6. Các phép thử độ bền chỉ chạy khi có tag đánh dấu bản giao thức đã khóa. Bản khóa gốc có một con số từ dữ liệu riêng của bệnh viện nên nhóm không công bố. Bản công khai `659d584` chỉ khác đúng con số đó, và đã có sẵn trên GitHub. Đã thử: T6, T7, T9 và bước `verify` ra đúng kết quả với bản này. Chạy trước:

   ```bash
   git fetch --no-tags https://github.com/octguy/thesis-blood-demand-mlops.git refs/pull/42/head
   git tag robustness-protocol-locked 659d584
   rm reports/thesis_study/robustness/result_statistics.yaml   # tệp này ghi mã của bản khóa gốc; T6, T7, T9 sẽ tạo lại nó
   ```

Mỗi chương trình có hướng dẫn riêng: `python tools/TÊN.py --help`.
