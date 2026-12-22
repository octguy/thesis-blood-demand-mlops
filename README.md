# Khóa luận: Dự báo nhu cầu máu cho bệnh viện (MLOps)

> Đề tài: **Xây dựng hệ thống MLOps dự báo nhu cầu sử dụng chế phẩm máu tại bệnh viện**

## Phạm vi dự báo

Khóa luận tập trung vào hai chuỗi dự báo cho ngày kế tiếp. Tổng nhu cầu tiểu cầu trên Zenodo là chuỗi tham chiếu công khai. Nhu cầu khối hồng cầu là chuỗi duy nhất được dự báo tại bệnh viện.

[Phân tích khám phá](notebooks/eda.ipynb) vẫn mô tả tiểu cầu, huyết tương và tủa lạnh tại bệnh viện. [Sàng lọc biến dự báo](notebooks/predictor_screening.ipynb) đánh giá từng biến độc lập trước trên hai chuỗi mục tiêu bằng các cửa sổ huấn luyện mở rộng dần theo thời gian, sau đó kiểm thử các tổ hợp gồm biến nổi bật cùng biến yếu/chưa ổn định có triển vọng và so sánh các phương án cờ ngày lễ. [Lựa chọn biến dự báo](notebooks/predictor_selection.ipynb) thực hiện kiểm tra loại ngược để chốt danh sách biến chính, kiểm tra độ nhạy ngưỡng ngày lễ, đánh giá có điều kiện mở rộng trên toàn bộ biến để lập danh sách làm giàu và đối chiếu với các đường cơ sở.

## Cấu trúc thư mục

```
thesis-blood-demand-mlops/
├── README.md                 # Tổng quan dự án và hướng dẫn chạy
├── src/bloodcast/            # Mã nguồn chính: ingest, validate, features, models, ops, API, dashboard
├── configs/                  # Cấu hình YAML công khai & mẫu (hospital*.yaml bị gitignore)
├── tests/                    # Bộ unit & integration test (108+ tests, chỉ dùng dữ liệu giả)
├── docker/                   # Dockerfile, cấu hình Prometheus & Grafana
├── docker-compose.yml        # Stack 8 dịch vụ chạy 1 lệnh (MLflow, Prefect, API, Dashboard, Monitoring)
├── tools/check_privacy.py    # Chặn commit dữ liệu bệnh viện, model, secret
├── .dvc/                     # Cấu hình DVC trỏ tới private Cloudflare R2 (key lưu cục bộ trong config.local)
├── data/                     # Dữ liệu cục bộ (git bỏ qua, chỉ giữ con trỏ *.dvc)
│   ├── hospital_demand.dvc   # Con trỏ DVC cho bộ dữ liệu phát máu 22 tháng (ẩn danh, đối chiếu tổng 100%)
│   ├── external/             # Bài báo gốc (papers/) và bộ dữ liệu công khai (Zenodo, Malaysia, Ghana)
│   └── raw/ & demand/        # Dữ liệu bệnh viện gốc (chỉ lưu cục bộ, không đẩy lên cloud/Git)
├── docs/references/          # Sách & tài liệu tham khảo gốc (PDF bản quyền, lưu cục bộ)
└── report/                   # Báo cáo khóa luận cuối cùng
```

## Cài đặt & kéo dữ liệu riêng tư (DVC + Cloudflare R2)

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt && .venv/bin/pip install -e .
git config core.hooksPath .githooks              # bật hook chặn commit dữ liệu / secret
.venv/bin/python -m pytest -q                    # chạy toàn bộ bộ test
```

Để kéo bộ dữ liệu đã làm sạch (`data/hospital_demand/`, ẩn danh) từ private R2 bucket:

```bash
.venv/bin/pip install "dvc[s3]"
.venv/bin/dvc remote modify --local r2 endpointurl "<R2_ENDPOINT>"
.venv/bin/dvc remote modify --local r2 access_key_id "<AWS_ACCESS_KEY_ID>"
.venv/bin/dvc remote modify --local r2 secret_access_key "<AWS_SECRET_ACCESS_KEY>"
.venv/bin/dvc pull
```

## Chọn biến ngoại tuyến trước khi đăng ký mô hình

[Notebook sàng lọc](notebooks/predictor_screening.ipynb) thử từng biến và tổ hợp. [Notebook lựa chọn](notebooks/predictor_selection.ipynb) loại ngược, kiểm tra đóng góp có điều kiện và so sánh với các mốc đơn giản. Chạy từ thư mục gốc để lấy cùng bằng chứng mà không cần mở notebook. Hai lệnh đầu tạo đề xuất, hai lệnh sau kiểm tra hợp đồng trên dữ liệu giả lập.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
.venv/bin/python notebooks/freeze_predictors.py
.venv/bin/python notebooks/freeze_predictors.py --hospital
.venv/bin/python notebooks/freeze_predictors.py --validate
.venv/bin/python notebooks/freeze_predictors.py --hospital --validate
```

- Zenodo chỉ chấm các ngày năm 2018. Đọc [điểm phát triển](reports/zenodo_selection.csv), [danh sách đề xuất](reports/zenodo_shortlists.csv), [sổ kiểm tra từng biến](reports/zenodo_conditional.csv) và [kết quả thêm nhóm biến](reports/zenodo_enrichment.csv). Cột `Feature` là tên dùng trong YAML.
- Bệnh viện chỉ chấm tháng 1–8/2026. Giữ `configs/hospital_candidates.yaml`, các báo cáo `data/private_reports/hospital_*.csv`, cache và kết quả chạy notebook ở kho riêng cục bộ. Không đưa chúng vào Git công khai.

### Từ đề xuất đến vận hành

1. Xem [YAML đề xuất](configs/public/zenodo_candidates.yaml) và bằng chứng giai đoạn 3. Nhãn `Challenger` trong bảng chỉ đánh dấu biến vượt kiểm tra có điều kiện. `Watchlist` là giả thuyết còn bất định. Ví dụ, thêm `yesterday_Usage` (`lag_1`) vào Ridge giảm pinball 2,89% nhưng khoảng tin cậy 95% từ −0,34% đến +6,32% vẫn chứa 0. Với LightGBM và XGBoost, cân nhắc `holiday_x_weekday`.
2. Giữ phương án tối giản hoặc sao chép trọn mục dưới tên mới như `ridge_lag1`. Khai báo `kind`, `params`, danh sách `columns` có thứ tự và lý do trong `notes`. Đồng bộ khối `features` của pipeline với các biến cần dùng, kể cả cửa sổ trượt, lịch lễ và độ trễ thời tiết. Giữ các biến champion vẫn cần. Chạy `--validate --candidate-name ridge_lag1` để thử fit và dự báo qua `FeatureModel` mà không ghi vào registry.
3. Người phát triển đổi riêng mục đã duyệt từ `status: proposed` sang `status: approved`, review và commit hợp đồng công khai qua Git trước khi đề xuất. Hợp đồng bệnh viện phải được duyệt trong môi trường riêng. Khi tệp ứng viên đã được chỉnh sửa, CLI ghi đề xuất mới vào `*_proposals.yaml`. Chỉ chỉnh sửa `*_candidates.yaml`.
4. Khi đủ dữ liệu ngoài mẫu, truyền `--candidate-config configs/public/zenodo_candidates.yaml --candidate-name ridge_lag1` cho lệnh `challenger` của `bloodcast.flows`. Pipeline kiểm tra các cột trước khi chấm gate. Vượt gate mới được đăng ký chạy shadow với lịch sử hiệu chỉnh riêng. MLflow dùng `required_columns` để loại cột thừa và báo lỗi nếu thiếu cột. Chỉ thăng hạng khi có đủ `shadow_days` ngày có cả hai dự báo và số thực, với pinball trung bình của challenger không cao hơn champion. Vòng lặp hằng đêm không tự chọn lại biến.

### Diễn giải kết quả phát triển

Pinball trung bình Q10, Q50 và Q90 trước hiệu chỉnh là tiêu chí chính. Lasso, Ridge và ElasticNet chọn mức phạt bằng MSE trên các lần chia theo thời gian rồi ước lượng phân vị phần dư. Hồi quy phân vị tuyến tính và ba mô hình cây dự báo trực tiếp từng phân vị.

- Cả ba mô hình cây dùng tốc độ học 0,05, phạt L2 bằng 5 và tối đa 7 lá. HistGBDT và LightGBM dùng 100 vòng, tối thiểu 5 mẫu mỗi lá. [XGBoost 3.4.1](https://github.com/dmlc/xgboost/blob/v3.4.1/src/objective/quantile_obj.cu#L37-L69) làm trơn pinball bằng tích chập logistic và cập nhật một bước kiểu Newton trên hàm xấp xỉ bậc hai MM mỗi vòng. Nghiên cứu dùng 300 vòng để bù bước cập nhật nhỏ ở đuôi và [`min_child_weight=1`](https://xgboost.readthedocs.io/en/stable/parameter.html#parameters-for-tree-booster) vì ngưỡng này tính theo tổng trọng số Hessian, không đếm số quan sát.
- Trên Zenodo, độ chênh giữa ba mô hình cây chỉ 0,40% so với cây tốt nhất. Pinball trung bình của nhóm cây cao hơn nhóm tuyến tính 6,95%. Nhu cầu năm 2018 cao hơn 15,6% so với trung bình các dòng huấn luyện trước 2018 trong bảng 7 ngày. Lá cây dự báo hằng số ngoài miền đã chia, nên khó ngoại suy xu hướng tăng. Với các bộ biến đã chọn, nhóm ngày có `lastWeek_Usage` trên phân vị 75 đóng góp 36,6% chênh lệch ròng. Khi cả bảy mô hình chỉ dùng tổng tuần, tỷ lệ là 76,8%, và khi thêm tương tác ngày lễ là 82,6%. Các so sánh này chưa chứng minh nguyên nhân.
- Với hồng cầu, các mô hình cho kết quả gần nhau vì cả mô hình tuyến tính lẫn cây đều biểu diễn được từng nhóm ngày từ các cờ loại trừ nhau và nhóm tham chiếu. Thêm toàn bộ biến có thể khiến cây học nhiễu. Phần cuối notebook lựa chọn tính độ chênh và mức suy giảm trên dữ liệu riêng.

## Chạy pipeline & hệ thống Docker

### So sánh chính sách trên năm phát triển 2018

Từ thư mục gốc, dùng tệp Zenodo đã giải nén tại đường dẫn trong [cấu hình nguồn](configs/public/zenodo_daily.yaml). Chọn thư mục kết quả **chưa tồn tại**. Lệnh này tạo kho MLflow cục bộ và một cơ sở dữ liệu SQLite riêng cho từng chính sách. Không đặt biến môi trường ghi đè kho MLflow hoặc thư mục vận hành.

```bash
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
export RUN_DIR="$HOME/Documents/Bloodcast-$(date +%Y%m%d-%H%M%S)"
.venv/bin/python -m bloodcast.ops.compare --output "$RUN_DIR"
cat "$RUN_DIR/comparison.csv"
```

Mỗi lượt dùng cùng cấu hình khởi tạo, lấy năm 2017 làm tham chiếu và phát lại năm 2018 theo ngày. Mô hình cố định vẫn cập nhật đầu vào và hiệu chỉnh khoảng. Chính sách định kỳ xét ứng viên sau 90 ngày kể từ lần xét trước. Hai phương án thích ứng còn xét khi số lần nhu cầu vượt cận trên đã hiển thị trong 28 ngày có điểm lần đầu đạt ngưỡng 4 hoặc 6. Các lượt xét do cảnh báo cách lần xét trước ít nhất 14 ngày và chỉ chạy khi không có ứng viên đang so sánh. Cả ba phương án cập nhật dùng chung gate và 14 cặp dự báo trước quyết định. Các ngưỡng này phục vụ thí nghiệm phát triển.

Trong mỗi thư mục con, `forecasts.csv` lưu các dự báo đã phát hành và dự báo thử, `events.csv` ghi quyết định, `scores.csv` đối chiếu dự báo chính với số thực sau khi kết thúc. Báo cáo tính cả ngày cuối nếu có số thực. Giám sát trực tuyến chỉ biết số thực đến ngày trước đó. Gate và shadow dùng pinball gốc. Cột `served_pinball`, độ phủ, độ rộng và số lần vượt cận trên dùng khoảng sau hiệu chỉnh.

Để xem một lượt chạy, mở API rồi chạy dashboard ở cửa sổ khác.

```bash
BLOODCAST_DB="$RUN_DIR/adaptive_4.db" .venv/bin/python -m uvicorn bloodcast.api:app --host 127.0.0.1 --port 8000
.venv/bin/python -m streamlit run src/bloodcast/dashboard.py --server.address 127.0.0.1
```

Dashboard mặc định kiểm tra dữ liệu mới mỗi 10 giây (`DASHBOARD_REFRESH`). Biểu đồ giữ nguyên khi dữ liệu và ngày hiện tại không đổi. Nếu nguồn là một lượt mô phỏng đã hoàn tất, dashboard vẫn hiển thị ngày lịch sử của lượt đó.

Bảng vận hành mặc định chỉ đọc. Bản demo bật riêng bằng lớp phủ Compose, hoặc đặt `BLOODCAST_DEMO_OVERLAY=1` cho cả API và Streamlit. Trong **Nguồn và thời gian**, chọn **Prod** hoặc **Dev** và **Phát lại** để tua trên cùng bảng vận hành. **Mới nhất** quay lại dữ liệu hiện tại. Chỉ người trình bày đã xác thực ở **Dev → Mới nhất** có thể thay đổi kho Dev. Đổi môi trường hoặc phát lại sẽ khóa thao tác ghi.

Mở **Hướng dẫn sử dụng** trên bảng vận hành để xem cách đọc dự báo, đối chiếu tồn kho, xem diễn biến và kiểm tra cảnh báo. Trong lớp phủ demo, mục **Hướng dẫn phát lại** giải thích cách tua và quay về dữ liệu mới nhất.

### Kiểm tra trước khi bảo vệ

Mở **Dự báo ngày** để xem dự báo và số thực tế gần nhất, rồi mở **Cảnh báo vận hành** để xem sự cố đang mở và lịch sử cảnh báo. Trong bản demo, chọn **Nguồn và thời gian → Prod → Phát lại** để xem theo ngày. Mở MLflow để xem quyết định thay phiên bản ngày 14/05 và giữ champion ngày 10/11.

Đối chiếu các bảng trong [báo cáo tiến độ](docs/meetings/2026-12-20-bao-cao-tien-do.md) với MLflow và xác nhận mốc của các kho vận hành bằng lệnh chỉ đọc sau:

```bash
.venv/bin/python tools/check_demo.py --dashboard http://127.0.0.1:8501
```

Truyền `--api`, `--mlflow` và `--dashboard` khi kiểm tra qua máy chủ khác. Cấu hình Dev chỉ nạp 1.096 dòng Zenodo đến 31/12/2018.

### Theo dõi nghiên cứu Zenodo 2018

Dùng bản mã sạch và các thư viện trong `requirements.lock.txt`. Đặt `TRACKING` trỏ tới MLflow nội bộ có quyền ghi. Lệnh so sánh chính sách cần thư mục mới và không cho phép ghi đè kho vận hành. Chỉ lệnh xuất kết quả mới kết nối kho đích.

```bash
TRACKING=http://127.0.0.1:5000
STUDY=$(mktemp -d)
export OMP_NUM_THREADS=1 OPENBLAS_NUM_THREADS=1
.venv/bin/python tools/track_zenodo.py --tracking-uri "$TRACKING" --backtest
.venv/bin/python notebooks/freeze_predictors.py --tracking-uri "$TRACKING"
env -u MLFLOW_TRACKING_URI -u MLFLOW_REGISTRY_URI -u BLOODCAST_STORE_DIR \
  .venv/bin/python -m bloodcast.ops.compare --output "$STUDY/policies"
.venv/bin/python tools/track_zenodo.py --tracking-uri "$TRACKING" --policies "$STUDY/policies"
```

Trong MLflow, chọn **Model training** rồi mở **Experiments → zenodo-2018-policies → Runs → Views → Chính sách** hoặc **zenodo-2018-selection → Runs → Views → Chọn mô hình**. Chọn **Chart view** để so sánh điểm Pinball, độ phủ và độ rộng khoảng dự báo. Phần mô tả thí nghiệm có liên kết các thí nghiệm liên quan và số lần chạy hoàn tất, số lần có manifest. Dùng **Models** và **Model Registry** để xem bằng chứng huấn luyện, phiên bản và quyết định shadow theo từng môi trường.

Mục **Engineering workflows** trong mô tả thí nghiệm liên kết chọn mô hình, so sánh chính sách, vận hành Dev và vận hành Prod. Trong một lượt chạy, phần nhận xét liên kết phiên bản, quality gate và quyết định shadow khi có bằng chứng. **Chart view** hiển thị các chuỗi theo ngày. **Artifacts** có bảng ngày thực tế và sai số theo thứ trong tuần.

Mở MLflow tại `http://127.0.0.1:5000` để xem các đường theo ngày. Nếu truy cập từ máy khác, dùng cổng SSH chuyển tiếp ở trên.

Với kho đã có dữ liệu, xem trước cập nhật metadata bằng `.venv/bin/python tools/track_zenodo.py --tracking-uri "$TRACKING" --views`. Sau khi được duyệt, thêm `--apply-views` vào lệnh để cập nhật Views và mô tả thí nghiệm. Bước này giữ nguyên các lượt chạy, artifact và alias.

Lệnh tạo đề xuất Zenodo mặc định ghi các lần fit vào MLflow cục bộ tại `data/private_reports/.selection_tracking`. Chế độ `--validate` chỉ kiểm tra trên dữ liệu giả. Quy trình [thử nghiệm chín mô hình và tái lập từ MLflow](docs/mlflow-study-inventory.md) dùng kho riêng và giữ năm 2019 cho đánh giá cuối.

| Nhóm | Đơn vị so sánh |
|---|---|
| `backtest` | Một lần chạy tổng hợp chứa cấu hình, dự báo, bảng điểm và các lần đánh giá theo chuỗi, mô hình hoặc khoảng. |
| `screening`, `selection`, `enrichment` | Mỗi tổ hợp mô hình và đầu vào được tính một lần trong mỗi lượt nghiên cứu. Chạy với `--tracking-uri` bỏ qua bộ nhớ đệm, giữ nguyên báo cáo và danh sách ứng viên. Xem kiểm tra có điều kiện và khoảng bootstrap trong `evidence.json` của kết quả tương ứng. |
| `policies`, `versions` | So sánh chính sách và phiên bản theo ngày thực tế. Chấm ngoại tuyến cả ngày cuối cùng. Đối chiếu shadow trên cùng ngày với champion. Xuất lại cùng kết quả không tạo thêm lần chạy. |
| `gates` | Mỗi lần kiểm tra đã ghi nhận trong Prod hoặc Dev, kể cả lần bị loại trước khi đăng ký. Tỷ lệ chênh lệch dùng điểm đã làm tròn trong nhật ký. |

Trong **Artifacts**, mở `manifest.json` để kiểm tra SHA-256 của từng tệp. Mỗi lần đánh giá lưu cấu hình, dự báo theo ngày, số liệu, tham số và biểu đồ sai số nếu có dự báo điểm. `fold-models.zip` chứa mô hình đã fit và dữ liệu chấm điểm của từng mốc huấn luyện. `inputs.csv` lưu các biến và nhãn dùng để tạo các fold. Bản ghi khoảng dự báo dẫn tới hai lần chạy thành phần qua `component-runs.json`. Bản ghi huấn luyện vận hành dẫn tới gói mô hình MLflow qua `model.json`.

Mở `folds.json` trong gói ZIP để xác định mốc cắt, phạm vi dữ liệu và kiểu cột. Cài đúng phiên bản thư viện trước khi nạp mô hình. Chỉ giải tuần tự hóa các tệp pickle do lượt chạy tin cậy tạo ra. Kết quả chi tiết của nguồn riêng tư chỉ được ghi vào kho MLflow cục bộ hoặc tiếp tục theo luồng đã cấu hình riêng của bệnh viện.

Pinball càng thấp càng tốt. Coverage là tỷ lệ từ 0 đến 1. Điểm thô dùng các phân vị gốc, điểm phục vụ dùng cận đã hiệu chỉnh. Các lần chạy lại trên cùng dữ liệu chỉ kiểm tra khả năng tái lập. Không gộp chúng thành nhiều mẫu độc lập.

### Backtest và phát lại theo cấu hình chính

```bash
.venv/bin/python -m bloodcast.pipeline --config configs/public/zenodo_daily.yaml
.venv/bin/python -m bloodcast.ops.simulate --config configs/public/ops_zenodo_daily.yaml
```

Chạy trọn bộ 8 dịch vụ bằng Docker Compose:

```bash
cp .env.example .env            # đặt GRAFANA_ADMIN_PASSWORD (và tùy chọn R2 cho MLflow artifacts)
docker compose up -d --build
```

Cấu hình mẫu Zenodo chạy lại 2018. Khi triển khai với nguồn vận hành hiện hành, đặt `OPS_MODE=live` và cấu hình nguồn bằng `OPS_CONFIG`. Mọi cổng chỉ bind trên `127.0.0.1` (dùng SSH tunnel khi xem từ xa):

| Giao diện | Địa chỉ |
|---|---|
| Dashboard ngân hàng máu (Streamlit) | http://127.0.0.1:8501 |
| API (FastAPI / OpenAPI) | http://127.0.0.1:8000/docs |
| MLflow (Tracking & Model Registry) | http://127.0.0.1:5000 |
| Prefect (Lập lịch hằng đêm) | http://127.0.0.1:4200 |
| Grafana (Giám sát vận hành) | http://127.0.0.1:3300 |
| Prometheus (Metrics & Alerting) | http://127.0.0.1:9090 |

## Bảo mật dữ liệu y tế

- Dữ liệu bệnh viện và kết quả sinh từ dữ liệu thật (`data/private_reports/`, `configs/hospital*.yaml`) **không bao giờ** được commit lên Git (được chặn bởi `.gitignore`, `.githooks`, `tools/check_privacy.py` và CI `gitleaks`).
