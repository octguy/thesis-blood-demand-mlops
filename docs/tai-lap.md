# Tái lập lần phát lại 2019 từ gói bằng chứng

Chỉ cần gói `bundle-…` (thư mục do `./demo seal` tạo), Linux, Python 3.12 và Git. Không cần máy chủ nào của nhóm. Bước cài thư viện cần mạng; các bước sau không cần.

```bash
cd bundle-...                       # thư mục gói
export GOI="$PWD"
sha256sum -c --quiet SHA256SUMS && echo "gói nguyên vẹn"
git clone source.git ../nguon && cd ../nguon
python3.12 -m venv .venv
.venv/bin/pip install --require-hashes --no-deps -r requirements.lock.txt
.venv/bin/pip install --no-deps "$GOI"/wheel/bloodcast-*.whl
export NGUON="$(find "$GOI/data" -name 'All16-19_feature+demand.csv')"
```

**Một model** (huấn luyện lại từ dữ liệu đã ghi trong lượt chạy đó):

```bash
.venv/bin/python tools/reproduce_run.py --bundle "$GOI" --model platelet_total_forecast_prod --version 1
```

**Một quality gate** (lấy mã lượt chạy đầu tiên tên `quality_gate` trong `runs.json`):

```bash
GATE=$(.venv/bin/python -c "import json,os; print(next(r['run_id'] for r in json.load(open(os.environ['GOI']+'/runs.json'))['runs'] if r['name']=='quality_gate'))")
.venv/bin/python tools/reproduce_run.py --bundle "$GOI" --run-id "$GATE"
```

Cả hai lệnh phải kết thúc bằng `RESULT: REPRODUCED`, mã thoát 0.

**Cả năm** (tính lại mọi dự báo, điểm, cảnh báo và quyết định từ tệp gốc, huấn luyện lại mọi phiên bản):

```bash
.venv/bin/python tools/verify_production.py --export "$GOI/export.zip" --source "$NGUON" \
  --config configs/public/ops_zenodo_prod2019.yaml --mlflow-uri "sqlite:///$GOI/mlflow/mlflow.db" \
  --git-dir .git --refit --report-json ../verify.json
```

Dòng cuối phải là `RESULT: COMPLETE: 19 passed, 0 failed, 0 skipped`, đủ 365 trên 365 đêm, mã thoát 0. Mã 1 là có phép kiểm tra sai, 3 là thiếu bằng chứng, 2 là không chạy được.

**Bảng so sánh chính sách** (phát lại `fixed` và `scheduled` trong kho tạm, rồi so với Production đã kiểm chứng):

```bash
.venv/bin/python tools/evaluate_production.py --export "$GOI/export.zip" --verified ../verify.json \
  --config configs/public/ops_zenodo_prod2019.yaml --source "$NGUON" --out ../danh-gia
for f in daily summary pairs; do cmp "$GOI/evaluation/$f.csv" "../danh-gia/$f.csv" && echo "$f giống hệt"; done
```

Trên cùng loại máy, ba tệp giống hệt từng byte. Nếu khác, so từng số theo bảng dưới.

## Khi nào coi là khớp

`a` là số đã lưu, `b` là số tính lại.

| Phép so sánh | Khớp khi |
|---|---|
| `verify_production.py`: sai số, pinball, độ phủ, khoảng phục vụ | `abs(a−b) ≤ 1e-9 × max(1, abs(a), abs(b))` |
| `verify_production.py`: điểm và độ phủ tham chiếu huấn luyện lại; điểm gate và shadow; điểm quyết định so với MLflow | `abs(a−b) ≤ 1e-8 × max(1, abs(a), abs(b))` |
| `verify_production.py`: dự báo huấn luyện lại | `abs(a−b) ≤ 1e-8 × max(1, abs(b))` |
| `verify_production.py`: quyết định, cảnh báo, vai trò phiên bản | trùng hoàn toàn |
| `reproduce_run.py`: dự báo và số đo | `abs(a−b) ≤ 1e-8` |

Kho cũ, tạo trước khi điểm gate và shadow được lưu đầy đủ (`score_precision` khác `full`), dùng biên `0,0005 + 1e-9` cho các điểm đó vì chúng đã bị làm tròn ba chữ số.

Các biên trên áp dụng khi dùng đúng phiên bản thư viện trong `requirements.lock.txt`.

### Trên CPU khác

Đo ngày 23/12/2026: chạy lại cả năm 2018 bằng `tools/rebuild_reference.py --compare reports/zenodo_reference_2018.csv`, so với tệp tham chiếu ghi trên máy chủ ARM (aarch64). Mỗi lần so 435 dự báo và 16 sự kiện model.

| Máy | Chênh lệch lớn nhất của dự báo | Dự báo lệch quá 1e-8 | Quyết định khác |
|---|---|---|---|
| Cùng máy ARM, chạy lần hai | 0 | 0 | 0 |
| x86_64, Intel Xeon Platinum 8171M | 5,7e-14 | 0 | 0 |
| x86_64, Intel Core i7-5500U | 8,5e-14 | 0 | 0 |

Phép đo này chỉ dùng năm 2018 và model Ridge, của thiết kế trước (`ops_zenodo_rehearsal2018.yaml` ở commit `6a2819f`). Tệp `reports/zenodo_reference_2018.csv` thuộc thiết kế đó: muốn so với nó thì chạy lại từ commit ấy. Từ 27/12/2026 cấu hình diễn tập chạy bảy mô hình, nên so với tệp này sẽ khác. Với bảy mô hình, bằng chứng tương đương là lượt chạy 2019 qua đường hằng đêm trùng với nghiên cứu (`tools/compare_with_study.py`).

### Kết quả tái lập từ gói

Đo ngày 23/12/2026 theo đúng các bước ở trên, trong thư mục trống, chỉ dùng gói. Cả hai gói được niêm phong trên máy ARM. Mỗi ô ghi chênh lệch lớn nhất giữa tệp tính lại và tệp trong `evaluation/` của gói.

| Gói | Máy | Kiểm chứng | `daily.csv` | `summary.csv` | `pairs.csv` |
|---|---|---|---|---|---|
| `rehearsal-2018-46280f9` | ARM (aarch64) | 19 trên 19 | 0 | 0 | 0 |
| `rehearsal-2018-46280f9` | x86_64, Intel Core i3-10100F | 19 trên 19 | 8,53e-14 | 1,42e-14 | 1,01e-15 |
| `production-2019-46280f9` | ARM (aarch64) | 19 trên 19 | 0 | 0 | 0 |
| `production-2019-46280f9` | x86_64, Intel Core i3-10100F | 19 trên 19 | 7,11e-14 | 7,11e-15 | 6,66e-16 |

`daily.csv` có 1460 dòng ở gói 2018 và 1456 dòng ở gói 2019; `summary.csv` có 4 dòng, `pairs.csv` có 12 dòng. Các cột chữ và ô trống trùng nhau ở mọi lần. Trên máy x86_64, các tệp không trùng từng byte vì khác ở những chữ số cuối.

Chênh lệch của `daily.csv` và `pairs.csv` trên máy x86_64 đã được tính lại lần hai từ chính các tệp máy đó ghi ra, và cho cùng kết quả. Cả bốn lần tái lập do nhóm tự làm.
