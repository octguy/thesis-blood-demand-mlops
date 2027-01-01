# Tái lập kết quả trên dữ liệu tiểu cầu Zenodo

> Tài liệu này dành cho **các lượt chạy của thiết kế trước** (tháng 12/2026, trước ngày 31). Kết quả hiện hành của Chương 7: [experiments/README.md](../experiments/README.md).

## Tự tính bảng 4a và 4b cho năm 2018 và 2019

Để xem ngay kết quả, [tải tám tệp CSV của hai năm](https://github.com/octguy/thesis-blood-demand-mlops/releases/download/prod2019-protocol-v2/bloodcast-ket-qua-2018-2019.zip). Chạy lệnh sau trong thư mục vừa tải trước khi giải nén. Gói này chỉ gồm kết quả nghiên cứu và hướng dẫn kiểm tra, không chứa lịch sử Production hay hai dòng “Báo cáo trước” trong bảng 4a.

```bash
echo "dfb8f6018480fbdf059410bcc5caf42a09246c274732b36e17275db8a9a635b0  bloodcast-ket-qua-2018-2019.zip" | sha256sum -c -
```

Từ thư mục trống, dùng Bash trên Linux (x86_64 hoặc aarch64, glibc), Git, curl, Python 3.12 có venv và libgomp. Không cần Docker, máy chủ MLflow hay quyền truy cập DVC. Giữ hướng dẫn này ở cửa sổ khác vì bước sau chuyển về mã đã khóa.

Dự trù 4 GB RAM và khoảng một giờ mỗi năm. Trên Core i3-10100F, cả năm cách mất 56 phút cho 2018 và 32 phút cho 2019. Trên ARM, riêng cách A năm 2019 mất 8 phút và dùng khoảng 0,5 GB RAM lúc cao nhất.

```bash
set -e
git clone https://github.com/octguy/thesis-blood-demand-mlops.git bloodcast
cd bloodcast
git switch --detach 87f873049fdd9eb3d91cd8189fbe1173381d3e32
python3.12 -m venv .venv
.venv/bin/pip install --require-hashes --no-deps -r requirements.lock.txt
.venv/bin/pip install --no-deps -e .
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
d=data/external/zenodo_procurement
mkdir -p "$d"
curl -fL --retry 3 'https://zenodo.org/records/14651033/files/data%2Bcode.zip?download=1' -o "$d/data+code.zip"
echo "020019181ef072f9e0b2547f6c2fefa1bc4ebfa9c3489a7c3ae92916e87b9d97  $d/data+code.zip" | sha256sum -c -
.venv/bin/python -m zipfile -e "$d/data+code.zip" "$d/extracted"
ln -s zenodo_procurement/extracted/data+code/All16-19_feature+demand.csv data/external/
echo "31bb59b343dd6d01cebfa683be6de87e9adb14b0ed59d0aade4806ed0d80b6d4  data/external/All16-19_feature+demand.csv" | sha256sum -c -
```

Dùng đúng bản khóa ở commit trên (NumPy 2.4.6, pandas 3.1.2, scikit-learn 1.9.1, LightGBM 4.7.0, XGBoost CPU 3.4.1, MLflow 3.18.0). Hai năm chạy độc lập, dùng sẵn các lựa chọn trong `reports/thesis_study/`. Giữ cây mã sạch và bỏ các biến `MLFLOW_*`, `BLOODCAST_*` nếu có.

```bash
.venv/bin/python tools/run_policy_study.py --year 2018 --output ../study-2018
```

**Riêng 2019** cần tag gốc `prod2019-protocol-v2` trỏ đúng vào HEAD. Giữ nguyên commit đã chọn ở trên và tải tag từ GitHub.

```bash
git fetch origin tag prod2019-protocol-v2
.venv/bin/python tools/run_policy_study.py --year 2019 --output ../study-2019
```

Trong `../study-2018` và `../study-2019`, `differences.csv` chỉ có tiêu đề khi vòng lặp và bản phát lại khớp cả 365 ngày ở từng cách. Năm 2019 chỉ chấm 364 ngày vì thiếu 01/03. Đối chiếu [bảng 4a và 4b](meetings/2026-12-26-bao-cao-tien-do.md) như sau.

**`metrics.csv`** (bảng 4a). Mỗi ô ghi pinball / MAE / độ phủ (`coverage_80` nhân 100).

| Cách | 2018 | 2019 |
|---|---:|---:|
| A và S1 | 3,906 / 12,14 / 76,7% | 4,777 / 14,35 / 72,3% |
| S2 | 3,932 / 12,14 / 79,7% | 4,742 / 14,35 / 79,7% |
| B | 3,918 / 12,15 / 80,3% | 4,760 / 14,39 / 80,8% |
| C | 3,918 / 12,15 / 80,3% | 4,772 / 14,37 / 79,7% |

**`comparisons.csv`** (bảng 4b) có sáu cặp. Mức giảm pinball từ A sang C (`gain`) và khoảng tin cậy 95% là −0,013 (từ −0,040 đến 0,014) năm 2018 và 0,005 (từ −0,062 đến 0,132) năm 2019.

**Bạn có thể tự tính cả hai bảng mà không tải tệp ZIP.** Để kiểm tra độc lập lịch sử của chính mình, dùng [demo](van-hanh.md) trong một bản sao riêng của `main`. Chạy `./demo up`, đợi hết năm 2019 rồi chạy [`./demo verify`](nghien-cuu.md#kiểm-tra-một-lịch-sử-production). Gói bằng chứng Production gốc chưa có đường tải công khai nên bạn chưa thể kiểm chứng từng dự báo, phiên bản và quyết định trong lịch sử Production của nhóm.

## Tự dựng lịch sử Production năm 2019 không cần Docker

Sau khi chạy xong nghiên cứu ở trên, giữ thư mục `../study-2019` và tệp Zenodo đã kiểm tra. Trong cùng bản sao sạch, chuyển sang bản công khai đã dùng để tái lập. Bản ở tag nghiên cứu vẫn chạy thiết kế Production cũ. Bản dưới đây chạy cách C với bảy mô hình. Dùng kho vận hành và MLflow mới, không dùng chung với demo.

```bash
set -e
git switch --detach 34d65e20f84390c2ada009addd98d017e1d6deaa
.venv/bin/pip install --require-hashes --no-deps -r requirements.lock.txt
.venv/bin/pip install --no-deps -e .
export BLOODCAST_DIRECT=1 BLOODCAST_TRACE_PUBLIC=1
export BLOODCAST_SOURCE_REVISION="$(git rev-parse HEAD)"
cfg=configs/public/ops_zenodo_prod2019.yaml
.venv/bin/python -m bloodcast.flows bootstrap --config "$cfg" --if-empty
.venv/bin/python -m bloodcast.flows night --config "$cfg" --mode replay --until 2019-12-31
.venv/bin/python - <<'PYTHON'
from pathlib import Path
from bloodcast.ops.store import export_zip
Path("export.zip").write_bytes(export_zip("data/ops/prod_zenodo_2019.db"))
PYTHON
.venv/bin/python tools/verify_production.py --export export.zip \
  --source data/external/All16-19_feature+demand.csv --config "$cfg" \
  --mlflow-uri sqlite:///mlflow-prod.db --git-dir .git --refit
.venv/bin/python tools/compare_with_study.py --store data/ops/prod_zenodo_2019.db --study ../study-2019
```

`BLOODCAST_SOURCE_REVISION` ghi commit vào hồ sơ phát hành. Nếu bỏ biến này, chương trình coi nguồn là không xác định và từ chối chạy. `export.zip` chứa các bảng, trạng thái và danh mục kiểm tra của kho vừa dựng. Giữ cả cơ sở dữ liệu và tệp của MLflow để kiểm chứng.

Khi đủ năm, tìm `COMPLETE` với 19/19 phép kiểm tra đạt trên 365 đêm. So với cách C phải ra `THE SAME AS THE STUDY`: cả hai học lại từ đầu cả bảy mô hình. Nếu bật tinh chỉnh LightGBM (`ops_zenodo_finetune2019.yaml`), kết quả khác nghiên cứu từ lần so mô hình đêm 23/08/2019. Nếu chỉ thử đến `2019-01-03`, chương trình kiểm chứng báo `INCOMPLETE` (mã 3) vì mới có ba đêm. Chỉ so với nghiên cứu khi đã chạy hết năm. Kết quả này kiểm tra lịch sử vừa tạo, không xác nhận lịch sử gốc của nhóm.

## Kiểm tra tệp với bộ đọc đang vận hành

Từ gốc bản mã kèm khóa luận, đặt biến `SOURCE` trỏ đến CSV gốc đã kiểm tra mã băm. Dùng lại 20 tình huống của G8, một đối chứng nguyên vẹn, mốc 20/06/2018 và thư mục tạm trống. Đây là phép kiểm tra thăm dò riêng với cấu hình vận hành. Chương trình đối chiếu từng trường hợp với [kết quả lưu kèm](../reports/thesis_study/exploratory/ingestion.csv).

```bash
PYTHONPATH=src:tools BLOODCAST_STORE_URL='' python - <<'PY'
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import os
import pandas as pd
import yaml
from gaps_c_files import files

def read(name):
    return yaml.safe_load(Path(name).read_text())

def check(out, name, rows):
    expected = pd.read_csv("reports/thesis_study/exploratory/ingestion.csv")
    actual = pd.DataFrame(rows)[expected.columns].replace("", pd.NA)
    pd.testing.assert_frame_equal(actual, expected, check_dtype=False)
    print(actual.query("scenario == 'simulated'").outcome.value_counts())

config = read("configs/public/zenodo_operations.yaml")
config["source"]["path"] = Path(os.environ["SOURCE"])
config["holidays_file"] = config["features"]["holidays_file"]
with TemporaryDirectory() as folder:
    files(SimpleNamespace(s=config), Path(folder), check, read)
PY
```

Hai biến thể hợp lệ giữ đúng dữ liệu. Trong 18 tệp lỗi, 17 bị chặn. Một tệp tráo tên hai cột làm sai thành phần ở 902 ngày nhưng không làm sai tổng. Tệp bị mất chữ số cuối giảm tổng từ 66 còn 12 túi, thấp hơn một phần năm mức nền 79,1 nên phải xác nhận. Tệp thiếu trọn tuần phải đối chiếu với sổ gốc vì không có cột ngày. Một lỗi gõ làm tổng vẫn nằm trong ngưỡng có thể lọt. Phép thử không đo tần suất lỗi thực tế.

## Kiểm tra lịch sử Production khi đã có gói bằng chứng

Phần sau dùng gói của lần chạy cũ. Bảng `fixed`, `scheduled` và phép thử Ridge bên dưới thuộc thiết kế trước.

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
.venv/bin/python tools/reproduce_run.py --bundle "$GOI" --model platelet-demand --version 1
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

### Khi nào coi là khớp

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
